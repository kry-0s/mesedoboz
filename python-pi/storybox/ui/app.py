from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import threading
from typing import TYPE_CHECKING, Callable, Optional

from kivy.app import App
from kivy.clock import Clock
from kivy.core.text import LabelBase
from kivy.core.window import Window
from kivy.graphics import (
    Color,
    Ellipse,
    Line,
    Rectangle,
    RoundedRectangle,
    StencilPop,
    StencilPush,
    StencilUnUse,
    StencilUse,
    Triangle,
)
from kivy.metrics import dp
from kivy.properties import NumericProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.screenmanager import FadeTransition, Screen, ScreenManager, SlideTransition
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from ..config import THEME, TILE_THEMES
from ..db import StoryBoxDB
from ..wifi import WifiStatus, get_wifi_status
from .wifi_modal import WifiModal

if TYPE_CHECKING:
    from ..audio import AudioEngine
    from ..library import Collection, LibraryManager


def _pick_font(*candidates: Path) -> str:
    for p in candidates:
        if p.exists() and p.stat().st_size > 1000:
            try:
                # Skip legacy variable TTFs whose weight axes SDL2_ttf ignores (renders as 400 Regular)
                with p.open("rb") as fh:
                    if b"fvar" in fh.read(512):
                        continue
            except OSError:
                continue
            return str(p)
    return ""


def _register_fonts() -> tuple[str, str, str, str]:
    fonts_dir = Path(__file__).resolve().parent / "fonts"
    sys_quicksand_bold = Path("/usr/share/fonts/truetype/quicksand/Quicksand-Bold.ttf")
    sys_quicksand_reg = Path("/usr/share/fonts/truetype/quicksand/Quicksand-Regular.ttf")

    display_semi = _pick_font(fonts_dir / "Fredoka-SemiBold.ttf", fonts_dir / "Fredoka-Bold.ttf", sys_quicksand_bold)
    display_bold = _pick_font(fonts_dir / "Fredoka-Bold.ttf", fonts_dir / "Fredoka-SemiBold.ttf", sys_quicksand_bold)
    body_semi = _pick_font(fonts_dir / "Nunito-SemiBold.ttf", fonts_dir / "Nunito-Bold.ttf", sys_quicksand_reg, sys_quicksand_bold)
    body_bold = _pick_font(fonts_dir / "Nunito-Bold.ttf", fonts_dir / "Nunito-ExtraBold.ttf", sys_quicksand_bold)
    body_heavy = _pick_font(fonts_dir / "Nunito-ExtraBold.ttf", fonts_dir / "Nunito-Bold.ttf", sys_quicksand_bold)
    mono_semi = _pick_font(fonts_dir / "JetBrainsMono-SemiBold.ttf", fonts_dir / "JetBrainsMono-Bold.ttf", body_semi)
    mono_bold = _pick_font(fonts_dir / "JetBrainsMono-Bold.ttf", fonts_dir / "JetBrainsMono-SemiBold.ttf", body_bold)

    display_name = "Roboto"
    body_name = "Roboto"
    body_heavy_name = "Roboto"
    mono_name = "Roboto"

    if display_semi:
        try:
            LabelBase.register(name="StoryDisplay", fn_regular=display_semi, fn_bold=display_bold or display_semi)
            display_name = "StoryDisplay"
        except Exception:
            pass
    if body_semi:
        try:
            LabelBase.register(name="StoryBody", fn_regular=body_semi, fn_bold=body_bold or body_semi)
            body_name = "StoryBody"
        except Exception:
            pass
    if body_heavy:
        try:
            LabelBase.register(name="StoryBodyHeavy", fn_regular=body_heavy, fn_bold=body_heavy)
            body_heavy_name = "StoryBodyHeavy"
        except Exception:
            body_heavy_name = body_name
    else:
        body_heavy_name = body_name
    if mono_semi:
        try:
            LabelBase.register(name="StoryMono", fn_regular=mono_semi, fn_bold=mono_bold or mono_semi)
            mono_name = "StoryMono"
        except Exception:
            mono_name = body_name
    else:
        mono_name = body_name

    return display_name, body_name, body_heavy_name, mono_name


FONT_DISPLAY, FONT_BODY, FONT_BODY_HEAVY, FONT_MONO = _register_fonts()


def fmt_clock(seconds: float) -> str:
    if seconds < 0:
        seconds = 0
    total = int(seconds)
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def fmt_summary(seconds: float) -> str:
    if seconds <= 0:
        return "0m"
    total_mins = max(1, round(seconds / 60))
    hrs, mins = divmod(total_mins, 60)
    if hrs > 0:
        return f"{hrs}h {mins}m" if mins > 0 else f"{hrs}h"
    return f"{total_mins}m"


def draw_starlight_bg(widget: Widget) -> None:
    """Paint deep night-indigo sky with soft ambient glows and subtle stars."""
    stars_spec = (
        (0.08, 0.82, 3.0, (1.0, 0.88, 0.51, 0.48)),
        (0.22, 0.91, 2.2, (1.0, 0.99, 0.97, 0.40)),
        (0.44, 0.78, 2.8, (0.65, 0.71, 0.99, 0.45)),
        (0.71, 0.88, 3.4, (1.0, 0.88, 0.51, 0.50)),
        (0.91, 0.76, 2.4, (1.0, 0.99, 0.97, 0.38)),
        (0.14, 0.44, 2.6, (0.65, 0.71, 0.99, 0.38)),
        (0.86, 0.38, 3.2, (1.0, 0.88, 0.51, 0.42)),
        (0.33, 0.16, 2.4, (1.0, 0.99, 0.97, 0.35)),
        (0.65, 0.11, 2.8, (0.65, 0.71, 0.99, 0.40)),
    )
    with widget.canvas.before:
        Color(*THEME["bg"])
        bg_rect = RoundedRectangle(pos=widget.pos, size=widget.size, radius=[0])
        Color(0.23, 0.26, 0.62, 0.16)
        glow_a = Ellipse(pos=(widget.x - dp(60), widget.top - dp(160)), size=(dp(260), dp(260)))
        Color(1.0, 0.55, 0.23, 0.09)
        glow_b = Ellipse(pos=(widget.right - dp(200), widget.y + dp(40)), size=(dp(260), dp(260)))
        star_items = []
        for fx, fy, rad, col in stars_spec:
            Color(*col)
            dot = Ellipse(pos=(0, 0), size=(dp(rad * 2), dp(rad * 2)))
            star_items.append((dot, fx, fy))

    def _sync_bg(inst, _val) -> None:
        bg_rect.pos = inst.pos
        bg_rect.size = inst.size
        glow_a.pos = (inst.x - dp(60), inst.top - dp(180))
        glow_b.pos = (inst.right - dp(200), inst.y + dp(40))
        for dot, fx, fy in star_items:
            dot.pos = (inst.x + inst.width * fx, inst.y + inst.height * fy)

    widget.bind(pos=_sync_bg, size=_sync_bg)


class SoundWaveBars(Widget):
    """3-bar animated golden soundwave equalizer shown only while visible and attached."""

    def __init__(self, bar_color=THEME["gold"], **kwargs) -> None:
        super().__init__(size_hint=(None, None), size=(dp(18), dp(14)), **kwargs)
        self._bar_color = bar_color
        self._phase = 0.0
        self._bars = []
        self._tick_ev = None
        with self.canvas:
            self._color = Color(*bar_color)
            for _ in range(3):
                self._bars.append(RoundedRectangle(pos=self.pos, size=(dp(4), dp(6)), radius=[dp(2)]))
        self.bind(pos=self._draw, size=self._draw, opacity=self._sync_timer, parent=self._sync_timer)
        self._sync_timer()

    def _sync_timer(self, *_args) -> None:
        should_run = self.parent is not None and self.opacity > 0
        if should_run and self._tick_ev is None:
            self._tick_ev = Clock.schedule_interval(self._tick, 1 / 6.0)
            self._draw()
        elif not should_run and self._tick_ev is not None:
            self._tick_ev.cancel()
            self._tick_ev = None

    def _tick(self, dt: float) -> None:
        if self.opacity <= 0 or self.parent is None:
            self._sync_timer()
            return
        self._phase += dt * 5.2
        self._draw()

    def _draw(self, *_args) -> None:
        import math

        w = dp(4)
        gap = dp(3)
        offsets = (0.0, 1.4, 2.7)
        for idx, bar in enumerate(self._bars):
            frac = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(self._phase + offsets[idx]))
            h = max(dp(4), self.height * frac)
            bar.pos = (self.x + idx * (w + gap), self.y)
            bar.size = (w, h)


class StorySlider(Widget):
    """Chunky storybook range slider with colored track fill and oversized circular thumb."""

    value = NumericProperty(0.0)
    min = NumericProperty(0.0)
    max = NumericProperty(100.0)

    def __init__(self, fill_color=THEME["accent"], on_drag_end=None, on_live_change=None, **kwargs) -> None:
        super().__init__(size_hint_y=None, height=dp(32), **kwargs)
        self.fill_color = fill_color
        self.on_drag_end = on_drag_end
        self.on_live_change = on_live_change
        self._dragging = False

        with self.canvas:
            Color(*THEME["track_bg"])
            self._track_bg = RoundedRectangle(pos=self.pos, size=(self.width, dp(12)), radius=[dp(6)])
            Color(*fill_color)
            self._track_fill = RoundedRectangle(pos=self.pos, size=(0, dp(12)), radius=[dp(6)])
            Color(*THEME["surface"])
            self._knob_ring = Ellipse(pos=(0, 0), size=(dp(26), dp(26)))
            Color(*THEME["gold"])
            self._knob = Ellipse(pos=(0, 0), size=(dp(20), dp(20)))

        self.bind(pos=self._redraw, size=self._redraw, value=self._redraw, min=self._redraw, max=self._redraw)

    def _ratio(self) -> float:
        span = max(1e-6, self.max - self.min)
        return max(0.0, min(1.0, (self.value - self.min) / span))

    def _redraw(self, *_args) -> None:
        pad = dp(13)
        track_w = max(1.0, self.width - pad * 2)
        track_h = dp(12)
        track_x = self.x + pad
        track_y = self.center_y - track_h / 2.0
        ratio = self._ratio()
        fill_w = max(track_h, track_w * ratio) if ratio > 0 else 0

        self._track_bg.pos = (track_x, track_y)
        self._track_bg.size = (track_w, track_h)
        self._track_fill.pos = (track_x, track_y)
        self._track_fill.size = (fill_w, track_h)

        cx = track_x + track_w * ratio
        cy = self.center_y
        self._knob_ring.pos = (cx - dp(13), cy - dp(13))
        self._knob.pos = (cx - dp(10), cy - dp(10))

    def _set_from_touch(self, x: float) -> None:
        pad = dp(13)
        track_w = max(1.0, self.width - pad * 2)
        ratio = max(0.0, min(1.0, (x - (self.x + pad)) / track_w))
        self.value = self.min + ratio * (self.max - self.min)
        if self.on_live_change:
            self.on_live_change(self.value)

    def on_touch_down(self, touch) -> bool:
        if self.collide_point(touch.x, touch.y):
            self._dragging = True
            touch.grab(self)
            self._set_from_touch(touch.x)
            return True
        return super().on_touch_down(touch)

    def on_touch_move(self, touch) -> bool:
        if touch.grab_current is self:
            self._set_from_touch(touch.x)
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch) -> bool:
        if touch.grab_current is self:
            touch.ungrab(self)
            self._dragging = False
            self._set_from_touch(touch.x)
            if self.on_drag_end:
                self.on_drag_end(self.value)
            return True
        return super().on_touch_up(touch)


class VectorIcon(Widget):
    """Crisp vector-drawn icon widget that never depends on font glyphs."""

    def __init__(self, kind: str = "play", color=THEME["text"], icon_size_dp: float = 24, **kwargs) -> None:
        super().__init__(size_hint=(None, None), size=(dp(icon_size_dp), dp(icon_size_dp)), **kwargs)
        self.kind = kind
        self.icon_color = color
        self.bind(pos=self._redraw, size=self._redraw)
        self._redraw()

    def set_kind(self, kind: str, color=None) -> None:
        changed = self.kind != kind or (color is not None and self.icon_color != color)
        self.kind = kind
        if color is not None:
            self.icon_color = color
        if changed:
            self._redraw()

    def _redraw(self, *_args) -> None:
        self.canvas.clear()
        cx, cy = self.center_x, self.center_y
        s = min(self.width, self.height)
        if s <= 1:
            return
        with self.canvas:
            Color(*self.icon_color)
            k = self.kind
            if k == "play":
                r = s * 0.36
                ox = cx + r * 0.14
                Triangle(points=[ox - r * 0.78, cy - r * 0.92, ox - r * 0.78, cy + r * 0.92, ox + r * 0.95, cy])
            elif k == "pause":
                bw = max(dp(3), s * 0.22)
                bh = s * 0.68
                gap = s * 0.14
                rad = [max(dp(1.5), bw * 0.35)]
                RoundedRectangle(pos=(cx - gap * 0.5 - bw, cy - bh * 0.5), size=(bw, bh), radius=rad)
                RoundedRectangle(pos=(cx + gap * 0.5, cy - bh * 0.5), size=(bw, bh), radius=rad)
            elif k == "prev":
                bw = max(dp(2.5), s * 0.14)
                bh = s * 0.62
                bar_x = cx - s * 0.30
                RoundedRectangle(pos=(bar_x, cy - bh * 0.5), size=(bw, bh), radius=[bw * 0.4])
                tx_right = cx + s * 0.32
                tx_left = bar_x + bw + s * 0.05
                ty = s * 0.32
                Triangle(points=[tx_right, cy - ty, tx_right, cy + ty, tx_left, cy])
            elif k == "next":
                bw = max(dp(2.5), s * 0.14)
                bh = s * 0.62
                bar_x = cx + s * 0.30 - bw
                RoundedRectangle(pos=(bar_x, cy - bh * 0.5), size=(bw, bh), radius=[bw * 0.4])
                tx_left = cx - s * 0.32
                tx_right = bar_x - s * 0.05
                ty = s * 0.32
                Triangle(points=[tx_left, cy - ty, tx_left, cy + ty, tx_right, cy])
            elif k == "back":
                d = s * 0.24
                Line(points=[cx + d * 0.55, cy + d, cx - d * 0.55, cy, cx + d * 0.55, cy - d], width=max(dp(1.8), s * 0.11), cap="round", joint="round")
            elif k == "chapters":
                bh = max(dp(2.2), s * 0.11)
                dot_s = bh * 1.25
                x_dot = cx - s * 0.34
                x_bar = x_dot + dot_s + s * 0.10
                bar_w = s * 0.48
                for offset in (s * 0.24, 0.0, -s * 0.24):
                    RoundedRectangle(pos=(x_dot, cy + offset - dot_s * 0.5), size=(dot_s, dot_s), radius=[dot_s * 0.45])
                    RoundedRectangle(pos=(x_bar, cy + offset - bh * 0.5), size=(bar_w, bh), radius=[bh * 0.45])
            elif k in ("volume", "volume_low", "mute"):
                # Speaker cone on left
                body_w = s * 0.16
                body_h = s * 0.28
                bx = cx - s * 0.34
                RoundedRectangle(pos=(bx, cy - body_h * 0.5), size=(body_w, body_h), radius=[dp(1.5)])
                cone_x1 = bx + body_w * 0.65
                cone_x2 = cx - s * 0.02
                Triangle(points=[cone_x1, cy - body_h * 0.5, cone_x1, cy + body_h * 0.5, cone_x2, cy + s * 0.34])
                Triangle(points=[cone_x1, cy - body_h * 0.5, cone_x2, cy + s * 0.34, cone_x2, cy - s * 0.34])
                lw = max(dp(1.6), s * 0.085)
                if k == "mute":
                    ax1, ax2 = cx + s * 0.08, cx + s * 0.34
                    ay = s * 0.14
                    Line(points=[ax1, cy - ay, ax2, cy + ay], width=lw, cap="round")
                    Line(points=[ax1, cy + ay, ax2, cy - ay], width=lw, cap="round")
                else:
                    Line(ellipse=(cx - s * 0.04, cy - s * 0.18, s * 0.26, s * 0.36, 35, 145), width=lw, cap="round")
                    if k == "volume":
                        Line(ellipse=(cx + s * 0.01, cy - s * 0.30, s * 0.38, s * 0.60, 35, 145), width=lw, cap="round")
            elif k == "close":
                d = s * 0.24
                lw = max(dp(1.8), s * 0.11)
                Line(points=[cx - d, cy - d, cx + d, cy + d], width=lw, cap="round")
                Line(points=[cx - d, cy + d, cx + d, cy - d], width=lw, cap="round")
            elif k == "minus":
                bw = s * 0.60
                bh = max(dp(2.6), s * 0.14)
                RoundedRectangle(pos=(cx - bw * 0.5, cy - bh * 0.5), size=(bw, bh), radius=[bh * 0.45])
            elif k == "plus":
                bw = s * 0.60
                bh = max(dp(2.6), s * 0.14)
                RoundedRectangle(pos=(cx - bw * 0.5, cy - bh * 0.5), size=(bw, bh), radius=[bh * 0.45])
                RoundedRectangle(pos=(cx - bh * 0.5, cy - bw * 0.5), size=(bh, bw), radius=[bh * 0.45])
            elif k == "power":
                r = s * 0.34
                lw = max(dp(1.5), s * 0.08)
                Line(circle=(cx, cy, r, 38, 322), width=lw, cap="round")
                Line(points=[cx, cy + r * 0.12, cx, cy + r * 1.05], width=lw, cap="round")
            elif k in ("wifi", "wifi_off"):
                dot_r = max(dp(1.8), s * 0.085)
                base_y = cy - s * 0.24
                Ellipse(pos=(cx - dot_r, base_y - dot_r), size=(dot_r * 2, dot_r * 2))
                lw = max(dp(1.6), s * 0.082)
                for frac in (0.24, 0.42, 0.60):
                    Line(circle=(cx, base_y, s * frac, -44, 44), width=lw, cap="round")
                if k == "wifi_off":
                    Line(
                        points=[cx - s * 0.34, cy - s * 0.28, cx + s * 0.34, cy + s * 0.34],
                        width=max(dp(1.8), s * 0.092),
                        cap="round",
                    )


def _ensure_backlight_awake() -> None:
    """Ensure the Raspberry Pi Touch Display 2 backlight is powered on."""
    base = Path("/sys/class/backlight")
    if not base.exists():
        return
    for dev in sorted(base.iterdir()):
        bright_file = dev / "brightness"
        max_file = dev / "max_brightness"
        bl_power = dev / "bl_power"
        if bl_power.exists():
            try:
                bl_power.write_text("0")
            except Exception:
                pass
        if bright_file.exists():
            try:
                cur = int(bright_file.read_text().strip())
                if cur <= 0:
                    max_val = int(max_file.read_text().strip()) if max_file.exists() else 255
                    bright_file.write_text(str(max(1, max_val)))
            except Exception:
                pass


class RoundedImage(Widget):
    """Square cover artwork clipped cleanly to rounded corners via explicit stencil."""

    def __init__(self, source: str = "", radius_dp: float = 16, **kwargs) -> None:
        super().__init__(**kwargs)
        self.radius_dp = radius_dp
        self.img = Image(source=source)
        if hasattr(self.img, "fit_mode"):
            self.img.fit_mode = "cover"
        else:
            self.img.allow_stretch = True
            self.img.keep_ratio = False

        with self.canvas.before:
            StencilPush()
            self._stencil_rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(radius_dp)])
            StencilUse()

        self.add_widget(self.img)

        with self.canvas.after:
            StencilUnUse()
            self._unstencil_rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(radius_dp)])
            StencilPop()

        self.bind(pos=self._sync, size=self._sync)

    def _sync(self, *_args) -> None:
        rad = [dp(self.radius_dp)]
        self._stencil_rect.pos = self.pos
        self._stencil_rect.size = self.size
        self._stencil_rect.radius = rad
        self._unstencil_rect.pos = self.pos
        self._unstencil_rect.size = self.size
        self._unstencil_rect.radius = rad
        self.img.pos = self.pos
        self.img.size = self.size

    def set_source(self, source: str) -> None:
        if self.img.source != source:
            self.img.source = source
            self.img.reload()


class RoundedButton(ButtonBehavior, BoxLayout):
    """Tactile 3D push-button supporting a vector icon, optional label, or both."""

    def __init__(
        self,
        text: str = "",
        icon: Optional[str] = None,
        icon_size_dp: float = 24,
        icon_color=None,
        bg_color=THEME["surface_alt"],
        text_color=THEME["text"],
        border_color=THEME["border"],
        lip_color=THEME["lip"],
        radius_dp: float = 16,
        font_name: Optional[str] = None,
        font_size: str = "15sp",
        bold: bool = True,
        halign: str = "center",
        padding=None,
        spacing_dp: float = 6,
        **kwargs,
    ) -> None:
        if padding is None:
            padding = [dp(10), 0] if text else 0
        super().__init__(orientation="horizontal", padding=padding, spacing=dp(spacing_dp), **kwargs)
        self._bg_color = bg_color
        self._border_color = border_color
        self._lip_color = lip_color
        self._radius_dp = radius_dp
        self._text_color = text_color

        with self.canvas.before:
            self._lip_instr = Color(*lip_color)
            self._lip_rect = RoundedRectangle(pos=(self.x, self.y - dp(4)), size=self.size, radius=[dp(radius_dp)])
            self._color_instr = Color(*bg_color)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(radius_dp)])
            self._border_instr = Color(*(border_color if border_color else (0, 0, 0, 0)))
            self._border_line = Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(radius_dp)), width=1.4)

        self.icon_widget: Optional[VectorIcon] = None
        self.label_widget: Optional[Label] = None

        if icon and not text:
            self.add_widget(Widget())
        if icon:
            self.icon_widget = VectorIcon(
                kind=icon,
                color=icon_color if icon_color is not None else text_color,
                icon_size_dp=icon_size_dp,
                pos_hint={"center_y": 0.5},
            )
            self.add_widget(self.icon_widget)
        if text:
            self.label_widget = Label(
                text=text,
                font_name=font_name or FONT_DISPLAY,
                color=text_color,
                font_size=font_size,
                bold=bold,
                halign=halign,
                valign="middle",
                shorten=True,
                shorten_from="right",
            )
            self.label_widget.bind(size=lambda inst, val: setattr(inst, "text_size", val))
            self.add_widget(self.label_widget)
        if icon and not text:
            self.add_widget(Widget())

        self.bind(pos=self._redraw, size=self._redraw, state=self._on_state, disabled=self._on_state)

    @property
    def text(self) -> str:
        return self.label_widget.text if self.label_widget else ""

    @text.setter
    def text(self, val: str) -> None:
        if self.label_widget:
            self.label_widget.text = val

    def set_icon(self, kind: str, color=None) -> None:
        if self.icon_widget:
            self.icon_widget.set_kind(kind, color=color)

    def _on_state(self, *_args) -> None:
        r, g, b, a = self._bg_color
        if self.disabled:
            self._color_instr.rgba = (r, g, b, a * 0.45)
            self.opacity = 0.48
        else:
            self.opacity = 1.0
            if self.state == "down":
                self._color_instr.rgba = (max(0, r - 0.06), max(0, g - 0.06), max(0, b - 0.06), a)
            else:
                self._color_instr.rgba = (r, g, b, a)
        self._redraw()

    def _redraw(self, *_args) -> None:
        offset_y = -dp(2) if (self.state == "down" and not self.disabled) else 0
        self._lip_rect.pos = (self.x, self.y - dp(4))
        self._lip_rect.size = self.size
        self._rect.pos = (self.x, self.y + offset_y)
        self._rect.size = self.size
        self._border_line.rounded_rectangle = (self.x, self.y + offset_y, self.width, self.height, dp(self._radius_dp))


class HoldPowerButton(Widget):
    """Subtle red power button requiring a continuous 3-second hold to trigger shutdown."""

    HOLD_SECONDS = 3.0

    def __init__(self, on_trigger: Callable[[], None], **kwargs) -> None:
        kwargs.setdefault("size_hint", (None, None))
        kwargs.setdefault("size", (dp(48), dp(48)))
        super().__init__(**kwargs)
        self.on_trigger = on_trigger
        self._holding = False
        self._hold_elapsed = 0.0
        self._progress = 0.0
        self._hold_ev = None
        self._hint_ev = None
        self._triggered = False

        with self.canvas.before:
            self._bg_color = Color(239 / 255, 68 / 255, 68 / 255, 0.13)
            self._bg_rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(15)])
            self._border_color = Color(248 / 255, 113 / 255, 113 / 255, 0.40)
            self._border_line = Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(15)), width=1.1)

        self.icon_widget = VectorIcon(
            kind="power",
            color=(248 / 255, 113 / 255, 113 / 255, 1.0),
            icon_size_dp=20,
        )
        self.add_widget(self.icon_widget)

        with self.canvas.after:
            self._ring_track_color = Color(248 / 255, 113 / 255, 113 / 255, 0.0)
            self._ring_track = Line(circle=(self.center_x, self.center_y, dp(18)), width=dp(2.2))
            self._ring_fill_color = Color(239 / 255, 68 / 255, 68 / 255, 0.0)
            self._ring_fill = Line(circle=(self.center_x, self.center_y, dp(18), 0, 0), width=dp(2.5), cap="round")

        self.hint_lbl = Label(
            text="",
            font_name=FONT_BODY,
            font_size="11sp",
            bold=True,
            color=(252 / 255, 165 / 255, 165 / 255, 1.0),
            halign="center",
            valign="middle",
            size_hint=(None, None),
            size=(dp(116), dp(24)),
            opacity=0.0,
        )
        with self.hint_lbl.canvas.before:
            Color(30 / 255, 36 / 255, 66 / 255, 0.96)
            self._hint_bg = RoundedRectangle(pos=self.hint_lbl.pos, size=self.hint_lbl.size, radius=[dp(8)])
            Color(239 / 255, 68 / 255, 68 / 255, 0.45)
            self._hint_bd = Line(
                rounded_rectangle=(self.hint_lbl.x, self.hint_lbl.y, self.hint_lbl.width, self.hint_lbl.height, dp(8)),
                width=1.0,
            )
        self.hint_lbl.bind(pos=self._sync_hint_bg, size=self._sync_hint_bg)
        self.add_widget(self.hint_lbl)

        self.bind(pos=self._redraw, size=self._redraw)
        self._redraw()

    def _sync_hint_bg(self, inst, _val) -> None:
        inst.text_size = inst.size
        self._hint_bg.pos = inst.pos
        self._hint_bg.size = inst.size
        self._hint_bd.rounded_rectangle = (inst.x, inst.y, inst.width, inst.height, dp(8))

    def _redraw(self, *_args) -> None:
        self._bg_rect.pos = self.pos
        self._bg_rect.size = self.size
        self._border_line.rounded_rectangle = (self.x, self.y, self.width, self.height, dp(15))
        icon_s = dp(20)
        self.icon_widget.pos = (self.center_x - icon_s / 2.0, self.center_y - icon_s / 2.0)

        ring_r = min(self.width, self.height) * 0.40
        self._ring_track.circle = (self.center_x, self.center_y, ring_r)
        if self._holding and self._progress > 0:
            self._ring_track_color.a = 0.24
            self._ring_fill_color.a = 0.98
            self._ring_fill.circle = (self.center_x, self.center_y, ring_r, 0, max(1.0, 360.0 * self._progress))
            self._bg_color.a = 0.18 + 0.16 * self._progress
            self._border_color.a = 0.85
            self.icon_widget.set_kind("power", color=(252 / 255, 165 / 255, 165 / 255, 1.0))
        else:
            self._ring_track_color.a = 0.0
            self._ring_fill_color.a = 0.0
            self._bg_color.a = 0.13
            self._border_color.a = 0.40
            self.icon_widget.set_kind("power", color=(248 / 255, 113 / 255, 113 / 255, 1.0))

        self.hint_lbl.pos = (self.right - self.hint_lbl.width, self.y - self.hint_lbl.height - dp(6))

    def _clear_hint(self, *_args) -> None:
        if self._hint_ev is not None:
            self._hint_ev.cancel()
            self._hint_ev = None
        if not self._holding:
            self.hint_lbl.opacity = 0.0

    def _show_tap_hint(self) -> None:
        self._clear_hint()
        self.hint_lbl.text = "Hold 3s to turn off"
        self.hint_lbl.opacity = 1.0
        self._hint_ev = Clock.schedule_once(self._clear_hint, 1.6)

    def _stop_hold(self, show_hint: bool = False) -> None:
        was_holding = self._holding
        if self._hold_ev is not None:
            self._hold_ev.cancel()
            self._hold_ev = None
        self._holding = False
        self._hold_elapsed = 0.0
        self._progress = 0.0
        self._redraw()
        if show_hint and was_holding and not self._triggered:
            self._show_tap_hint()
        elif not self._hint_ev:
            self.hint_lbl.opacity = 0.0

    def _tick_hold(self, dt: float) -> None:
        if not self._holding or self.disabled:
            return
        self._hold_elapsed += dt
        self._progress = min(1.0, self._hold_elapsed / self.HOLD_SECONDS)
        remaining = max(1, int((self.HOLD_SECONDS - self._hold_elapsed) + 0.999))
        self.hint_lbl.text = f"Hold {remaining}s..."
        self.hint_lbl.opacity = 1.0
        self._redraw()
        if self._progress >= 1.0:
            self._triggered = True
            self._stop_hold(show_hint=False)
            self.hint_lbl.opacity = 0.0
            self.on_trigger()

    def _collide_with_slop(self, x: float, y: float, slop_dp: float = 14) -> bool:
        slop = dp(slop_dp)
        return (
            (self.x - slop) <= x <= (self.right + slop)
            and (self.y - slop) <= y <= (self.top + slop)
        )

    def on_touch_down(self, touch) -> bool:
        if self.disabled or not self.collide_point(touch.x, touch.y):
            return super().on_touch_down(touch)
        self._clear_hint()
        self._triggered = False
        self._holding = True
        self._hold_elapsed = 0.0
        self._progress = 0.0
        touch.grab(self)
        self.hint_lbl.text = "Hold 3s..."
        self.hint_lbl.opacity = 1.0
        self._redraw()
        self._hold_ev = Clock.schedule_interval(self._tick_hold, 1.0 / 30.0)
        return True

    def on_touch_move(self, touch) -> bool:
        if touch.grab_current is self:
            if not self._collide_with_slop(touch.x, touch.y):
                touch.ungrab(self)
                self._stop_hold(show_hint=False)
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch) -> bool:
        if touch.grab_current is self:
            touch.ungrab(self)
            self._stop_hold(show_hint=not self._triggered)
            return True
        return super().on_touch_up(touch)


class WifiStatusButton(ButtonBehavior, Widget):
    """Subtle top-left Wi-Fi indicator button that opens the Wi-Fi selector modal."""

    def __init__(self, on_tap: Callable[[], None], **kwargs) -> None:
        kwargs.setdefault("size_hint", (None, None))
        kwargs.setdefault("size", (dp(48), dp(48)))
        super().__init__(**kwargs)
        self.on_tap = on_tap
        self._connected = False

        with self.canvas.before:
            self._bg_color = Color(245 / 255, 158 / 255, 11 / 255, 0.16)
            self._bg_rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(15)])
            self._border_color = Color(251 / 255, 191 / 255, 36 / 255, 0.50)
            self._border_line = Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(15)), width=1.1)

        self.icon_widget = VectorIcon(
            kind="wifi_off",
            color=(251 / 255, 191 / 255, 36 / 255, 1.0),
            icon_size_dp=20,
        )
        self.add_widget(self.icon_widget)
        self.bind(pos=self._redraw, size=self._redraw, state=self._redraw)
        self._redraw()

    def set_connected(self, connected: bool) -> None:
        if self._connected == connected:
            return
        self._connected = connected
        self._redraw()

    def _redraw(self, *_args) -> None:
        self._bg_rect.pos = self.pos
        self._bg_rect.size = self.size
        self._border_line.rounded_rectangle = (self.x, self.y, self.width, self.height, dp(15))
        icon_s = dp(20)
        self.icon_widget.pos = (self.center_x - icon_s / 2.0, self.center_y - icon_s / 2.0)

        pressed = self.state == "down"
        if self._connected:
            self._bg_color.rgba = (16 / 255, 185 / 255, 129 / 255, 0.24 if pressed else 0.14)
            self._border_color.rgba = (52 / 255, 211 / 255, 153 / 255, 0.72 if pressed else 0.44)
            self.icon_widget.set_kind("wifi", color=(52 / 255, 211 / 255, 153 / 255, 1.0))
        else:
            self._bg_color.rgba = (245 / 255, 158 / 255, 11 / 255, 0.26 if pressed else 0.16)
            self._border_color.rgba = (251 / 255, 191 / 255, 36 / 255, 0.78 if pressed else 0.50)
            self.icon_widget.set_kind("wifi_off", color=(251 / 255, 191 / 255, 36 / 255, 1.0))

    def on_release(self) -> None:
        self.on_tap()


class CollectionTile(ButtonBehavior, BoxLayout):
    def __init__(
        self,
        collection: Collection,
        tile_index: int,
        is_current: bool,
        is_playing: bool,
        progress_pct: float,
        tile_width: float,
        tile_height: float,
        on_tap,
    ) -> None:
        super().__init__(
            orientation="vertical",
            padding=dp(8),
            spacing=dp(5),
            size_hint=(None, None),
            size=(tile_width, tile_height),
            pos_hint={"center_y": 0.5},
        )
        self.collection = collection
        self.on_tap = on_tap
        self._tile_index = tile_index
        self._tile_bg, self._tile_border, self._tile_accent = TILE_THEMES[tile_index % len(TILE_THEMES)]
        self._progress_pct = progress_pct

        border = THEME["gold"] if is_current else self._tile_border
        with self.canvas.before:
            Color(*THEME["lip"])
            self._lip = RoundedRectangle(pos=(self.x, self.y - dp(5)), size=self.size, radius=[dp(22)])
            Color(*self._tile_bg)
            self._bg = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(22)])
            self._border_color = Color(*border)
            self._border = Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(22)), width=1.8 if is_current else 1.4)
        self.bind(pos=self._update_bg, size=self._update_bg, state=self._update_bg)

        cover_src = str(collection.cover_path) if collection.cover_path else ""
        self.cover = RoundedImage(source=cover_src, radius_dp=14, size_hint=(1, 1))
        self.add_widget(self.cover)

        self.title_lbl = Label(
            text=collection.title,
            font_name=FONT_DISPLAY,
            color=THEME["text"],
            font_size="15sp",
            bold=True,
            halign="left",
            valign="top",
            size_hint_y=None,
            height=dp(36),
            shorten=True,
            shorten_from="right",
        )
        self.title_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", (val[0], None)))
        self.add_widget(self.title_lbl)

        sub_row = BoxLayout(orientation="horizontal", spacing=dp(5), size_hint_y=None, height=dp(16))
        self.wave = SoundWaveBars(bar_color=self._tile_accent)
        self.sub_lbl = Label(
            text="",
            font_name=FONT_BODY,
            color=THEME["muted"],
            font_size="11.5sp",
            bold=True,
            halign="left",
            valign="middle",
        )
        self.sub_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        sub_row.add_widget(self.wave)
        sub_row.add_widget(self.sub_lbl)
        self.add_widget(sub_row)

        self.bar = Widget(size_hint_y=None, height=dp(4))
        with self.bar.canvas:
            Color(*THEME["track_bg"])
            self._bar_bg = RoundedRectangle(pos=self.bar.pos, size=self.bar.size, radius=[dp(2)])
            Color(*self._tile_accent)
            self._bar_fill = RoundedRectangle(pos=self.bar.pos, size=(0, dp(4)), radius=[dp(2)])
        self.bar.bind(pos=self._sync_bar, size=self._sync_bar)
        self.add_widget(self.bar)

        self.update_state(collection, is_current, is_playing, progress_pct)

    def _sync_bar(self, *_args) -> None:
        self._bar_bg.pos = self.bar.pos
        self._bar_bg.size = self.bar.size
        self._bar_fill.pos = self.bar.pos
        self._bar_fill.size = (self.bar.width * (self._progress_pct / 100.0), self.bar.height)

    def update_state(self, collection: Collection, is_current: bool, is_playing: bool, progress_pct: float) -> None:
        self.collection = collection
        self.title_lbl.text = collection.title
        cover_src = str(collection.cover_path) if collection.cover_path else ""
        self.cover.set_source(cover_src)

        self._border_color.rgba = THEME["gold"] if is_current else self._tile_border
        self._border.width = 1.8 if is_current else 1.4

        is_live = is_current and is_playing
        self.wave.opacity = 1 if is_live else 0
        self.wave.size = (dp(18), dp(14)) if is_live else (0, 0)

        unit = "chapter" if collection.kind == "audiobook" else "song"
        count = len(collection.tracks)
        subtitle_text = "Playing now" if is_live else f"{count} {unit}{'' if count == 1 else 's'}"
        self.sub_lbl.text = f"{subtitle_text} · {fmt_summary(collection.total_duration_sec)}"
        self.sub_lbl.color = self._tile_accent if is_live else THEME["muted"]
        self.sub_lbl.bold = is_live

        show_bar = 0 < progress_pct < 100
        self._progress_pct = progress_pct if show_bar else 0.0
        self.bar.opacity = 1 if show_bar else 0
        self.bar.height = dp(4) if show_bar else 0
        self._sync_bar()

    def _update_bg(self, *_args) -> None:
        offset_y = -dp(3) if self.state == "down" else 0
        self._lip.pos = (self.x, self.y - dp(5))
        self._lip.size = self.size
        self._bg.pos = (self.x, self.y + offset_y)
        self._bg.size = self.size
        self._border.rounded_rectangle = (self.x, self.y + offset_y, self.width, self.height, dp(22))

    def on_release(self) -> None:
        self.on_tap(self.collection)


class ButtonBehaviorBox(ButtonBehavior, BoxLayout):
    pass


class ShelfScreen(Screen):
    def __init__(self, app_ref: "StoryBoxApp", **kwargs) -> None:
        super().__init__(**kwargs)
        self.app_ref = app_ref

        root = BoxLayout(orientation="vertical")
        draw_starlight_bg(root)

        # Sticky Playback / Continue Listening Header
        self.header_wrap = BoxLayout(orientation="vertical", padding=[dp(14), dp(10), dp(14), dp(8)], size_hint_y=None, height=dp(106))
        self.header_card = BoxLayout(orientation="horizontal", padding=dp(9), spacing=dp(12))
        with self.header_card.canvas.before:
            Color(*THEME["lip"])
            self._hlip = RoundedRectangle(pos=(self.header_card.x, self.header_card.y - dp(5)), size=self.header_card.size, radius=[dp(22)])
            Color(*THEME["surface"])
            self._hbg = RoundedRectangle(pos=self.header_card.pos, size=self.header_card.size, radius=[dp(22)])
            Color(*THEME["border"])
            self._hborder = Line(rounded_rectangle=(self.header_card.x, self.header_card.y, self.header_card.width, self.header_card.height, dp(22)), width=1.4)
        self.header_card.bind(
            pos=lambda inst, _v: (
                setattr(self._hlip, "pos", (inst.x, inst.y - dp(5))),
                setattr(self._hbg, "pos", inst.pos),
                setattr(self._hborder, "rounded_rectangle", (inst.x, inst.y, inst.width, inst.height, dp(22))),
            ),
            size=lambda inst, _v: (
                setattr(self._hlip, "size", inst.size),
                setattr(self._hbg, "size", inst.size),
                setattr(self._hborder, "rounded_rectangle", (inst.x, inst.y, inst.width, inst.height, dp(22))),
            ),
        )

        self.wifi_btn = WifiStatusButton(
            on_tap=self.app_ref.open_wifi_modal,
            size=(dp(48), dp(48)),
            pos_hint={"center_y": 0.5},
        )
        self.header_card.add_widget(self.wifi_btn)

        self.header_info_btn = ButtonBehaviorBox(orientation="horizontal", spacing=dp(12))
        self.resume_cover = RoundedImage(radius_dp=14, size_hint=(None, None), size=(dp(64), dp(64)), pos_hint={"center_y": 0.5})
        self.header_info_btn.add_widget(self.resume_cover)

        text_col = BoxLayout(orientation="vertical", spacing=dp(2))
        kicker_row = BoxLayout(orientation="horizontal", spacing=dp(6), size_hint_y=None, height=dp(16))
        self.header_wave = SoundWaveBars(bar_color=THEME["gold"])
        self.header_wave.opacity = 0
        self.resume_kicker = Label(text="Continue Listening", font_name=FONT_BODY_HEAVY, color=THEME["gold"], font_size="12sp", bold=True, halign="left")
        self.resume_kicker.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        kicker_row.add_widget(self.header_wave)
        kicker_row.add_widget(self.resume_kicker)

        self.resume_title = Label(text="", font_name=FONT_DISPLAY, color=THEME["text"], font_size="18.5sp", bold=True, halign="left", shorten=True, size_hint_y=None, height=dp(24))
        self.resume_title.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.resume_sub = Label(text="", font_name=FONT_MONO, color=THEME["muted"], font_size="11.5sp", bold=False, halign="left", size_hint_y=None, height=dp(16))
        self.resume_sub.bind(size=lambda inst, val: setattr(inst, "text_size", val))

        self.header_bar = Widget(size_hint_y=None, height=dp(6))
        self._header_pct = 0.0
        with self.header_bar.canvas:
            Color(*THEME["track_bg"])
            self._hbar_bg = RoundedRectangle(pos=self.header_bar.pos, size=self.header_bar.size, radius=[dp(3)])
            Color(*THEME["accent"])
            self._hbar_fill = RoundedRectangle(pos=self.header_bar.pos, size=(0, dp(6)), radius=[dp(3)])
        self.header_bar.bind(pos=self._sync_header_bar, size=self._sync_header_bar)

        text_col.add_widget(kicker_row)
        text_col.add_widget(self.resume_title)
        text_col.add_widget(self.resume_sub)
        text_col.add_widget(self.header_bar)
        self.header_info_btn.add_widget(text_col)
        self.header_info_btn.bind(on_release=lambda *_a: self._open_resume())
        self.header_card.add_widget(self.header_info_btn)

        self.resume_btn = RoundedButton(
            icon="play",
            icon_size_dp=28,
            bg_color=THEME["accent"],
            text_color=THEME["accent_text"],
            border_color=None,
            lip_color=THEME["accent_lip"],
            radius_dp=16,
            size_hint=(None, None),
            size=(dp(180), dp(60)),
            pos_hint={"center_y": 0.5},
        )
        self.resume_btn.bind(on_release=lambda *_a: self._toggle_resume_action())
        self.header_card.add_widget(self.resume_btn)

        self.power_btn = HoldPowerButton(
            on_trigger=self.app_ref.trigger_poweroff,
            size=(dp(48), dp(48)),
            pos_hint={"center_y": 0.5},
        )
        self.header_card.add_widget(self.power_btn)

        self.header_wrap.add_widget(self.header_card)
        root.add_widget(self.header_wrap)

        # Horizontal Scrollable Cover-Art Shelf
        self.scroll = ScrollView(
            do_scroll_x=True,
            do_scroll_y=False,
            bar_width=0,
            scroll_type=["content"],
            scroll_timeout=220,
            scroll_distance=dp(14),
            smooth_scroll_end=10,
        )
        self.grid = BoxLayout(
            orientation="horizontal",
            spacing=dp(14),
            padding=[dp(14), dp(8), dp(14), dp(18)],
            size_hint=(None, 1),
        )
        self.grid.bind(minimum_width=self.grid.setter("width"))
        self.scroll.add_widget(self.grid)
        root.add_widget(self.scroll)

        self.add_widget(root)
        self._resume_collection: Optional[Collection] = None
        self._tiles: dict[str, CollectionTile] = {}
        self._rendered_sig = None
        Window.bind(size=lambda *_a: self._update_cols())
        self.scroll.bind(width=lambda *_a: self._update_cols(), height=lambda *_a: self._update_cols())

    def _sync_header_bar(self, *_args) -> None:
        self._hbar_bg.pos = self.header_bar.pos
        self._hbar_bg.size = self.header_bar.size
        self._hbar_fill.pos = self.header_bar.pos
        self._hbar_fill.size = (self.header_bar.width * (self._header_pct / 100.0), self.header_bar.height)

    def _tile_size(self) -> tuple[float, float]:
        orient = self.app_ref.db.get_settings().get("orientation", "auto")
        is_landscape = orient == "landscape" or (orient == "auto" and Window.width > Window.height)
        header_h = self.header_wrap.height if self.header_wrap.opacity > 0 else 0
        shelf_w = self.scroll.width if self.scroll.width > dp(100) else Window.width
        avail_h = self.scroll.height - dp(26) if self.scroll.height > dp(100) else (Window.height - header_h - dp(26))
        avail_h = max(dp(180), avail_h)

        count = len(self.app_ref.library.collections) if self.app_ref.library else 0
        if is_landscape:
            divisor = 3.0 if 1 <= count <= 3 else 3.15
            tile_w = max(dp(190), min(dp(300), (shelf_w - dp(28) - 2 * dp(14)) / divisor))
            tile_h = min(avail_h, max(dp(180), tile_w + dp(96)))
        else:
            divisor = 1.0 if count <= 1 else 1.55
            tile_w = max(dp(200), min(dp(340), (shelf_w - dp(28) - dp(14)) / divisor))
            tile_h = min(avail_h, max(dp(220), tile_w + dp(110)))
        return tile_w, tile_h

    def _resume_btn_width(self) -> float:
        return dp(168) if Window.width > Window.height else dp(88)

    def _update_cols(self) -> None:
        is_wide = Window.width > Window.height
        self.header_card.spacing = dp(12) if is_wide else dp(8)
        icon_btn_size = (dp(48), dp(48)) if is_wide else (dp(44), dp(44))
        self.wifi_btn.size = icon_btn_size
        self.power_btn.size = icon_btn_size
        if not self.resume_btn.disabled:
            self.resume_btn.size = (self._resume_btn_width(), dp(60))
        tile_w, tile_h = self._tile_size()
        for child in self.grid.children:
            child.size = (tile_w, tile_h)

    def _open_resume(self) -> None:
        if self._resume_collection:
            self.app_ref.open_collection(self._resume_collection)

    def _toggle_resume_action(self) -> None:
        col = self._resume_collection
        if not col:
            return
        active_col = self.app_ref.audio.active_collection
        if active_col is not None and active_col.id == col.id:
            self.app_ref.audio.toggle_play()
        else:
            self.app_ref.audio.play_collection(col)

    def _collection_pct(self, col: Collection, bookmarks: dict) -> float:
        active_col = self.app_ref.audio.active_collection
        if active_col is not None and active_col.id == col.id and col.tracks:
            total = col.total_duration_sec or sum(max(1.0, t.duration_sec) for t in col.tracks)
            elapsed = self.app_ref.audio.position_sec + sum(
                t.duration_sec for t in col.tracks[: self.app_ref.audio.active_track_index]
            )
            return min(98.0, max(4.0, (elapsed / max(1.0, total)) * 100.0))
        bm = bookmarks.get(col.id)
        if not bm or not col.tracks:
            return 0.0
        if bm["completed"]:
            return 100.0
        total = col.total_duration_sec or sum(max(1.0, t.duration_sec) for t in col.tracks)
        elapsed = bm["position_sec"] + sum(t.duration_sec for t in col.tracks[: bm["track_index"]])
        return min(98.0, max(4.0, (elapsed / max(1.0, total)) * 100.0))

    def refresh(self) -> None:
        collections = self.app_ref.library.collections
        bookmarks = self.app_ref.db.get_bookmarks()
        settings = self.app_ref.db.get_settings()
        active_col = self.app_ref.audio.active_collection

        # Pick Now Playing / Continue Listening candidate
        resume_col = active_col
        if resume_col is None:
            last_id = settings.get("last_played_collection_id")
            if last_id:
                col = self.app_ref.library.get_by_id(last_id)
                bm = bookmarks.get(last_id)
                if col and bm and not bm["completed"]:
                    resume_col = col
        if resume_col is None and collections:
            resume_col = collections[0]

        self._resume_collection = resume_col
        if resume_col:
            self.header_wrap.height = dp(106)
            self.header_wrap.opacity = 1
            self.resume_btn.size = (self._resume_btn_width(), dp(60))
            self.resume_btn.opacity = 1
            self.resume_btn.disabled = False
            self.resume_cover.set_source(str(resume_col.cover_path) if resume_col.cover_path else "")
            bm = bookmarks.get(resume_col.id)
            is_active = active_col is not None and active_col.id == resume_col.id
            is_playing = is_active and self.app_ref.audio.is_playing
            unit = "Chapter" if resume_col.kind == "audiobook" else "Track"

            self.header_wave.opacity = 1 if is_playing else 0
            self.header_wave.size = (dp(18), dp(14)) if is_playing else (0, 0)

            if is_playing:
                self.resume_kicker.text = "Now Playing"
                self.resume_sub.text = f"{unit} {self.app_ref.audio.active_track_index + 1} · {fmt_clock(self.app_ref.audio.position_sec)}"
                self.resume_btn.set_icon("pause")
                self._header_pct = self._collection_pct(resume_col, bookmarks)
            elif is_active:
                self.resume_kicker.text = "Continue Listening"
                self.resume_sub.text = f"{unit} {self.app_ref.audio.active_track_index + 1} · {fmt_clock(self.app_ref.audio.position_sec)} paused"
                self.resume_btn.set_icon("play")
                self._header_pct = self._collection_pct(resume_col, bookmarks)
            elif bm and not bm["completed"]:
                self.resume_kicker.text = "Continue Listening"
                self.resume_sub.text = f"{unit} {bm['track_index'] + 1} · {fmt_clock(bm['position_sec'])} saved"
                self.resume_btn.set_icon("play")
                self._header_pct = self._collection_pct(resume_col, bookmarks)
            else:
                self.resume_kicker.text = "Up Next"
                self.resume_sub.text = f"{resume_col.author} · {fmt_summary(resume_col.total_duration_sec)}"
                self.resume_btn.set_icon("play")
                self._header_pct = 0.0

            self.header_bar.opacity = 1 if self._header_pct > 0 else 0
            self._sync_header_bar()
            self.resume_title.text = resume_col.title
        else:
            self.header_wrap.height = dp(106)
            self.header_wrap.opacity = 1
            self.header_wave.opacity = 0
            self.header_wave.size = (0, 0)
            self.resume_cover.set_source("")
            self.resume_kicker.text = "StoryBox"
            self.resume_title.text = "No stories yet"
            self.resume_sub.text = "Open /parent on Wi-Fi to add audio"
            self.header_bar.opacity = 0
            self.resume_btn.size = (0, 0)
            self.resume_btn.opacity = 0
            self.resume_btn.disabled = True

        self._update_cols()
        sig = tuple(col.id for col in collections)
        if sig != self._rendered_sig:
            self._rendered_sig = sig
            self._tiles.clear()
            self.grid.clear_widgets()
            tile_w, tile_h = self._tile_size()
            for idx, col in enumerate(collections):
                pct = self._collection_pct(col, bookmarks)
                is_cur = active_col is not None and active_col.id == col.id
                tile = CollectionTile(
                    col,
                    tile_index=idx,
                    is_current=is_cur,
                    is_playing=self.app_ref.audio.is_playing,
                    progress_pct=pct,
                    tile_width=tile_w,
                    tile_height=tile_h,
                    on_tap=self.app_ref.open_collection,
                )
                self._tiles[col.id] = tile
                self.grid.add_widget(tile)
        else:
            for col in collections:
                tile = self._tiles.get(col.id)
                if tile is not None:
                    pct = self._collection_pct(col, bookmarks)
                    is_cur = active_col is not None and active_col.id == col.id
                    tile.update_state(col, is_cur, self.app_ref.audio.is_playing, pct)


class NowPlayingScreen(Screen):
    def __init__(self, app_ref: "StoryBoxApp", **kwargs) -> None:
        super().__init__(**kwargs)
        self.app_ref = app_ref
        self._scrubbing = False

        root = BoxLayout(orientation="vertical")
        draw_starlight_bg(root)

        # Sticky Tactile Top Header
        header = BoxLayout(orientation="horizontal", padding=[dp(14), dp(8)], spacing=dp(12), size_hint_y=None, height=dp(76))
        self.back_btn = RoundedButton(
            icon="back",
            icon_size_dp=28,
            bg_color=THEME["surface"],
            text_color=THEME["text"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=16,
            size_hint=(None, None),
            size=(dp(58), dp(58)),
            pos_hint={"center_y": 0.5},
        )
        self.back_btn.bind(on_release=lambda *_a: self.app_ref.go_home())
        header.add_widget(self.back_btn)

        title_box = BoxLayout(orientation="vertical")
        self.col_title_lbl = Label(text="", font_name=FONT_DISPLAY, color=THEME["text"], font_size="17.5sp", bold=True, halign="center", shorten=True)
        self.col_title_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.chapter_counter_lbl = Label(text="", font_name=FONT_MONO, color=THEME["muted"], font_size="11.5sp", bold=False, halign="center")
        self.chapter_counter_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        title_box.add_widget(self.col_title_lbl)
        title_box.add_widget(self.chapter_counter_lbl)
        header.add_widget(title_box)

        self.chapters_btn = RoundedButton(
            icon="chapters",
            icon_size_dp=26,
            icon_color=THEME["accent"],
            bg_color=THEME["surface"],
            text_color=THEME["text"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=16,
            size_hint=(None, None),
            size=(dp(58), dp(58)),
            pos_hint={"center_y": 0.5},
        )
        self.chapters_btn.bind(on_release=lambda *_a: self._open_chapters_modal())
        header.add_widget(self.chapters_btn)
        root.add_widget(header)

        # Stage (side-by-side in landscape, stacked in portrait)
        self.stage = BoxLayout(orientation="horizontal", padding=[dp(20), dp(4), dp(20), dp(12)], spacing=dp(20))

        # Framed Cover Art with Playing Halo (centered and sized to fill vertical stage space)
        self.cover_wrap = AnchorLayout(anchor_x="center", anchor_y="center", size_hint=(0.48, 1))
        self.cover_frame = BoxLayout(padding=dp(8), size_hint=(None, None))
        with self.cover_frame.canvas.before:
            self._halo_color = Color(1.0, 0.55, 0.23, 0.0)
            self._halo_rect = RoundedRectangle(pos=self.cover_frame.pos, size=self.cover_frame.size, radius=[dp(30)])
            Color(*THEME["lip"])
            self._frame_lip = RoundedRectangle(pos=self.cover_frame.pos, size=self.cover_frame.size, radius=[dp(24)])
            Color(*THEME["surface"])
            self._frame_bg = RoundedRectangle(pos=self.cover_frame.pos, size=self.cover_frame.size, radius=[dp(24)])
            Color(*THEME["border"])
            self._frame_bd = Line(rounded_rectangle=(self.cover_frame.x, self.cover_frame.y, self.cover_frame.width, self.cover_frame.height, dp(24)), width=1.6)
        self.cover_frame.bind(pos=self._sync_cover_frame, size=self._sync_cover_frame)

        self.cover = RoundedImage(radius_dp=18)
        self.cover_frame.add_widget(self.cover)
        self.cover_wrap.bind(size=self._resize_cover)
        self.cover_wrap.add_widget(self.cover_frame)
        self.stage.add_widget(self.cover_wrap)

        self.controls_col = BoxLayout(orientation="vertical", spacing=dp(10), size_hint=(0.52, 1))
        self.controls_col.add_widget(Widget(size_hint_y=0.15))

        # Track Info
        self.track_title_lbl = Label(text="", font_name=FONT_DISPLAY, color=THEME["text"], font_size="21sp", bold=True, halign="center", shorten=True, size_hint_y=None, height=dp(30))
        self.track_title_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.author_lbl = Label(text="", font_name=FONT_BODY, color=THEME["muted"], font_size="13.5sp", bold=True, halign="center", size_hint_y=None, height=dp(20))
        self.author_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.controls_col.add_widget(self.track_title_lbl)
        self.controls_col.add_widget(self.author_lbl)

        # Chunky Scrubber
        scrub_box = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(52))
        self.scrub_slider = StorySlider(
            fill_color=THEME["accent"],
            on_live_change=self._on_scrub_live,
            on_drag_end=self._on_scrub_end,
        )
        scrub_box.add_widget(self.scrub_slider)

        time_row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(18))
        self.elapsed_lbl = Label(text="0:00", font_name=FONT_MONO, color=THEME["muted"], font_size="12sp", bold=True, halign="left")
        self.elapsed_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.remain_lbl = Label(text="-0:00", font_name=FONT_MONO, color=THEME["muted"], font_size="12sp", bold=True, halign="right")
        self.remain_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        time_row.add_widget(self.elapsed_lbl)
        time_row.add_widget(self.remain_lbl)
        scrub_box.add_widget(time_row)
        self.controls_col.add_widget(scrub_box)

        # 3-Button Toy-Box Transport Cluster (Icon-only Prev / Play-Pause / Next)
        transport = BoxLayout(orientation="horizontal", spacing=dp(18), size_hint=(None, None), size=(dp(248), dp(78)), pos_hint={"center_x": 0.5})
        self.prev_btn = RoundedButton(
            icon="prev",
            icon_size_dp=24,
            bg_color=THEME["surface_alt"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=16,
            size_hint=(None, None),
            size=(dp(64), dp(60)),
            pos_hint={"center_y": 0.5},
        )
        self.prev_btn.bind(on_release=lambda *_a: self.app_ref.audio.prev_track())

        self.play_btn = RoundedButton(
            icon="pause",
            icon_size_dp=34,
            bg_color=THEME["accent"],
            text_color=THEME["accent_text"],
            border_color=None,
            lip_color=THEME["accent_lip"],
            radius_dp=22,
            size_hint=(None, None),
            size=(dp(84), dp(78)),
        )
        self.play_btn.bind(on_release=lambda *_a: self.app_ref.audio.toggle_play())

        self.next_btn = RoundedButton(
            icon="next",
            icon_size_dp=24,
            bg_color=THEME["surface_alt"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=16,
            size_hint=(None, None),
            size=(dp(64), dp(60)),
            pos_hint={"center_y": 0.5},
        )
        self.next_btn.bind(on_release=lambda *_a: self.app_ref.audio.next_track())

        transport.add_widget(self.prev_btn)
        transport.add_widget(self.play_btn)
        transport.add_widget(self.next_btn)
        self.controls_col.add_widget(transport)

        # Cozy Safe Volume Card
        vol_card = BoxLayout(orientation="vertical", padding=[dp(12), dp(8)], spacing=dp(4), size_hint_y=None, height=dp(74))
        with vol_card.canvas.before:
            Color(*THEME["lip"])
            vol_card._lip = RoundedRectangle(pos=(vol_card.x, vol_card.y - dp(4)), size=vol_card.size, radius=[dp(18)])
            Color(*THEME["surface"])
            vol_card._bg = RoundedRectangle(pos=vol_card.pos, size=vol_card.size, radius=[dp(18)])
            Color(*THEME["border"])
            vol_card._bd = Line(rounded_rectangle=(vol_card.x, vol_card.y, vol_card.width, vol_card.height, dp(18)), width=1.4)
        vol_card.bind(
            pos=lambda inst, _v: (
                setattr(inst._lip, "pos", (inst.x, inst.y - dp(4))),
                setattr(inst._bg, "pos", inst.pos),
                setattr(inst._bd, "rounded_rectangle", (inst.x, inst.y, inst.width, inst.height, dp(18))),
            ),
            size=lambda inst, _v: (
                setattr(inst._lip, "size", inst.size),
                setattr(inst._bg, "size", inst.size),
                setattr(inst._bd, "rounded_rectangle", (inst.x, inst.y, inst.width, inst.height, dp(18))),
            ),
        )

        vol_row = BoxLayout(orientation="horizontal", spacing=dp(12), size_hint_y=None, height=dp(52))
        self.vol_down_btn = RoundedButton(
            icon="minus",
            icon_size_dp=22,
            bg_color=THEME["surface_alt"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=14,
            size_hint=(None, None),
            size=(dp(56), dp(48)),
            pos_hint={"center_y": 0.5},
        )
        self.vol_down_btn.bind(on_release=lambda *_a: self._step_volume(-5))

        vol_mid = BoxLayout(orientation="vertical", spacing=dp(6), pos_hint={"center_y": 0.5})
        vol_info = BoxLayout(orientation="horizontal", spacing=dp(6), size_hint_y=None, height=dp(24))
        self.vol_mute_btn = ButtonBehaviorBox(orientation="horizontal", spacing=dp(6), size_hint_x=1)
        self.vol_icon = VectorIcon(kind="volume", color=(45 / 255, 212 / 255, 191 / 255, 1), icon_size_dp=20, pos_hint={"center_y": 0.5})
        self.vol_cap_lbl = Label(text="Safe cap: 100%", font_name=FONT_BODY, color=THEME["muted"], font_size="12sp", bold=True, halign="left", valign="middle")
        self.vol_cap_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.vol_mute_btn.add_widget(self.vol_icon)
        self.vol_mute_btn.add_widget(self.vol_cap_lbl)
        self.vol_mute_btn.bind(on_release=lambda *_a: self._toggle_mute())

        self.vol_val_lbl = Label(text="100%", font_name=FONT_MONO, color=THEME["text"], font_size="15.5sp", bold=True, halign="right", valign="middle", size_hint_x=None, width=dp(54))
        self.vol_val_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        vol_info.add_widget(self.vol_mute_btn)
        vol_info.add_widget(self.vol_val_lbl)
        vol_mid.add_widget(vol_info)

        self._vol_pct = 100.0
        self.vol_bar = Widget(size_hint_y=None, height=dp(10))
        with self.vol_bar.canvas:
            Color(*THEME["track_bg"])
            self._vbar_bg = RoundedRectangle(pos=self.vol_bar.pos, size=self.vol_bar.size, radius=[dp(5)])
            Color(45 / 255, 212 / 255, 191 / 255, 1)
            self._vbar_fill = RoundedRectangle(pos=self.vol_bar.pos, size=self.vol_bar.size, radius=[dp(5)])
        self.vol_bar.bind(pos=self._sync_vol_bar, size=self._sync_vol_bar)
        vol_mid.add_widget(self.vol_bar)

        self.vol_up_btn = RoundedButton(
            icon="plus",
            icon_size_dp=22,
            bg_color=THEME["surface_alt"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=14,
            size_hint=(None, None),
            size=(dp(56), dp(48)),
            pos_hint={"center_y": 0.5},
        )
        self.vol_up_btn.bind(on_release=lambda *_a: self._step_volume(5))

        vol_row.add_widget(self.vol_down_btn)
        vol_row.add_widget(vol_mid)
        vol_row.add_widget(self.vol_up_btn)
        vol_card.add_widget(vol_row)

        self.controls_col.add_widget(vol_card)
        self.controls_col.add_widget(Widget(size_hint_y=0.15))

        self.stage.add_widget(self.controls_col)
        root.add_widget(self.stage)
        self.add_widget(root)
        Window.bind(size=lambda *_a: self._update_layout())
        self._update_layout()

    def _sync_cover_frame(self, inst, _val) -> None:
        self._halo_rect.pos = (inst.x - dp(10), inst.y - dp(10))
        self._halo_rect.size = (inst.width + dp(20), inst.height + dp(20))
        self._frame_lip.pos = (inst.x, inst.y - dp(6))
        self._frame_lip.size = inst.size
        self._frame_bg.pos = inst.pos
        self._frame_bg.size = inst.size
        self._frame_bd.rounded_rectangle = (inst.x, inst.y, inst.width, inst.height, dp(24))

    def _update_layout(self) -> None:
        orient = self.app_ref.db.get_settings().get("orientation", "auto")
        is_landscape = orient == "landscape" or (orient == "auto" and Window.width > Window.height)
        if is_landscape:
            self.stage.orientation = "horizontal"
            self.stage.padding = [dp(20), dp(4), dp(20), dp(12)]
            self.stage.spacing = dp(20)
            self.cover_wrap.size_hint = (0.48, 1)
            self.controls_col.size_hint = (0.52, 1)
        else:
            self.stage.orientation = "vertical"
            self.stage.padding = [dp(18), dp(8), dp(18), dp(18)]
            self.stage.spacing = dp(10)
            self.cover_wrap.size_hint = (1, 0.44)
            self.controls_col.size_hint = (1, 0.56)

    def _resize_cover(self, inst, _val) -> None:
        avail_w = max(dp(120), inst.width - dp(8))
        avail_h = max(dp(120), inst.height - dp(10))
        side = min(avail_w, avail_h)
        self.cover_frame.size = (side, side)

    def _on_scrub_live(self, value: float) -> None:
        self._scrubbing = True
        dur = max(1.0, self.scrub_slider.max)
        self.elapsed_lbl.text = fmt_clock(value)
        self.remain_lbl.text = f"-{fmt_clock(max(0.0, dur - value))}"

    def _on_scrub_end(self, value: float) -> None:
        self._scrubbing = False
        self.app_ref.audio.seek_to(value)

    def _sync_vol_bar(self, *_args) -> None:
        self._vbar_bg.pos = self.vol_bar.pos
        self._vbar_bg.size = self.vol_bar.size
        self._vbar_fill.pos = self.vol_bar.pos
        self._vbar_fill.size = (self.vol_bar.width * (self._vol_pct / 100.0), self.vol_bar.height)

    def _toggle_mute(self) -> None:
        settings = self.app_ref.db.get_settings()
        max_vol = settings["max_volume_percent"]
        cur_vol = min(settings["current_volume_percent"], max_vol)
        next_vol = min(60, max_vol) if cur_vol == 0 else 0
        self.app_ref.audio.set_volume(next_vol)

    def _step_volume(self, delta: int) -> None:
        settings = self.app_ref.db.get_settings()
        max_vol = settings["max_volume_percent"]
        cur_vol = min(settings["current_volume_percent"], max_vol)
        next_vol = max(0, min(max_vol, cur_vol + delta))
        self.app_ref.audio.set_volume(next_vol)

    def _sync_vol_icon(self, vol: int) -> None:
        if vol <= 0:
            self.vol_icon.set_kind("mute", color=THEME["accent"])
        elif vol < 35:
            self.vol_icon.set_kind("volume_low", color=THEME["gold"])
        else:
            self.vol_icon.set_kind("volume", color=(45 / 255, 212 / 255, 191 / 255, 1))

    def _open_chapters_modal(self) -> None:
        col = self.app_ref.audio.active_collection
        if not col:
            return
        modal = ModalView(size_hint=(0.88, 0.78), background_color=(0, 0, 0, 0.75))
        box = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(10))
        with box.canvas.before:
            Color(*THEME["surface"])
            box._bg = RoundedRectangle(pos=box.pos, size=box.size, radius=[dp(22)])
            Color(*THEME["border"])
            box._bd = Line(rounded_rectangle=(box.x, box.y, box.width, box.height, dp(22)), width=1.4)
        box.bind(
            pos=lambda i, v: (setattr(box._bg, "pos", v), setattr(box._bd, "rounded_rectangle", (i.x, i.y, i.width, i.height, dp(22)))),
            size=lambda i, v: (setattr(box._bg, "size", v), setattr(box._bd, "rounded_rectangle", (i.x, i.y, i.width, i.height, dp(22)))),
        )

        top = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(46))
        lbl = Label(text="Chapters" if col.kind == "audiobook" else "Tracks", font_name=FONT_DISPLAY, color=THEME["text"], font_size="18sp", bold=True, halign="left")
        lbl.bind(size=lambda i, v: setattr(i, "text_size", v))
        close_btn = RoundedButton(icon="close", icon_size_dp=18, bg_color=THEME["bg"], border_color=THEME["border"], lip_color=THEME["lip"], radius_dp=12, size_hint=(None, None), size=(dp(44), dp(42)))
        close_btn.bind(on_release=lambda *_a: modal.dismiss())
        top.add_widget(lbl)
        top.add_widget(close_btn)
        box.add_widget(top)

        sv = ScrollView()
        lst = GridLayout(cols=1, spacing=dp(8), size_hint_y=None)
        lst.bind(minimum_height=lst.setter("height"))
        for idx, trk in enumerate(col.tracks):
            is_cur = idx == self.app_ref.audio.active_track_index
            row_btn = RoundedButton(
                text=f"{idx + 1}. {trk.title}   ({fmt_clock(trk.duration_sec)})",
                bg_color=THEME["accent_dim"] if is_cur else THEME["bg"],
                text_color=THEME["gold"] if is_cur else THEME["text"],
                border_color=THEME["accent"] if is_cur else THEME["border"],
                lip_color=THEME["lip"],
                radius_dp=14,
                size_hint_y=None,
                height=dp(52),
                halign="left",
            )
            row_btn.bind(
                on_release=lambda *_a, i=idx: (self.app_ref.audio.select_track(i, autoplay=True), modal.dismiss())
            )
            lst.add_widget(row_btn)
        sv.add_widget(lst)
        box.add_widget(sv)
        modal.add_widget(box)
        modal.open()

    def refresh(self) -> None:
        audio = self.app_ref.audio
        col = audio.active_collection
        trk = audio.active_track
        if not col or not trk:
            return

        settings = self.app_ref.db.get_settings()
        self.col_title_lbl.text = col.title
        unit = "Chapter" if col.kind == "audiobook" else "Track"
        self.chapter_counter_lbl.text = f"{unit} {audio.active_track_index + 1} of {len(col.tracks)}"
        self.chapters_btn.opacity = 1 if len(col.tracks) > 1 else 0
        self.chapters_btn.disabled = len(col.tracks) <= 1

        self.cover.set_source(str(col.cover_path) if col.cover_path else "")
        self._halo_color.a = 0.24 if audio.is_playing else 0.0
        self.track_title_lbl.text = trk.title
        self.author_lbl.text = col.author

        dur = max(1.0, audio.duration_sec or trk.duration_sec or 1.0)
        self.scrub_slider.max = dur
        if not self._scrubbing:
            self.scrub_slider.value = min(audio.position_sec, dur)
            self.elapsed_lbl.text = fmt_clock(audio.position_sec)
            self.remain_lbl.text = f"-{fmt_clock(max(0.0, dur - audio.position_sec))}"

        self.play_btn.set_icon("pause" if audio.is_playing else "play")
        self.prev_btn.disabled = audio.active_track_index == 0 and audio.position_sec <= 4.0
        self.next_btn.disabled = audio.active_track_index + 1 >= len(col.tracks)

        max_vol = settings["max_volume_percent"]
        cur_vol = min(settings["current_volume_percent"], max_vol)
        self.vol_cap_lbl.text = f"Safe cap: {max_vol}%"
        self.vol_val_lbl.text = f"{cur_vol}%"
        self._sync_vol_icon(cur_vol)
        self._vol_pct = (cur_vol / max(1, max_vol)) * 100.0
        self._sync_vol_bar()
        self.vol_down_btn.disabled = cur_vol <= 0
        self.vol_up_btn.disabled = cur_vol >= max_vol


class SplashScreen(Screen):
    """Lightweight Starlight splash shown immediately while audio & library finish loading."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        root = BoxLayout(orientation="vertical", padding=dp(24), spacing=dp(12))
        draw_starlight_bg(root)

        root.add_widget(Widget(size_hint_y=1))

        crest = Widget(size_hint=(None, None), size=(dp(88), dp(88)), pos_hint={"center_x": 0.5})
        with crest.canvas:
            Color(1.0, 0.55, 0.23, 0.22)
            crest._glow = Ellipse(pos=crest.pos, size=(dp(116), dp(116)))
            Color(*THEME["surface"])
            crest._ring = Ellipse(pos=crest.pos, size=(dp(88), dp(88)))
            Color(*THEME["accent"])
            crest._core = Ellipse(pos=crest.pos, size=(dp(62), dp(62)))
            Color(*THEME["gold"])
            crest._star = Ellipse(pos=crest.pos, size=(dp(26), dp(26)))

        def _sync_crest(inst, _val) -> None:
            crest._glow.pos = (inst.center_x - dp(58), inst.center_y - dp(58))
            crest._ring.pos = (inst.center_x - dp(44), inst.center_y - dp(44))
            crest._core.pos = (inst.center_x - dp(31), inst.center_y - dp(31))
            crest._star.pos = (inst.center_x - dp(13), inst.center_y - dp(13))

        crest.bind(pos=_sync_crest, size=_sync_crest)
        root.add_widget(crest)

        title = Label(
            text="StoryBox",
            font_name=FONT_DISPLAY,
            color=THEME["text"],
            font_size="32sp",
            bold=True,
            halign="center",
            size_hint_y=None,
            height=dp(42),
        )
        title.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        root.add_widget(title)

        sub_row = BoxLayout(orientation="horizontal", spacing=dp(8), size_hint=(None, None), size=(dp(220), dp(24)), pos_hint={"center_x": 0.5})
        wave = SoundWaveBars(bar_color=THEME["gold"], pos_hint={"center_y": 0.5})
        sub = Label(
            text="Waking up your stories...",
            font_name=FONT_BODY,
            color=THEME["muted"],
            font_size="14sp",
            halign="center",
        )
        sub.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        sub_row.add_widget(wave)
        sub_row.add_widget(sub)
        root.add_widget(sub_row)

        root.add_widget(Widget(size_hint_y=1))
        self.add_widget(root)


class StoryBoxApp(App):
    def __init__(
        self,
        db: StoryBoxDB,
        library: Optional[LibraryManager] = None,
        audio: Optional[AudioEngine] = None,
        on_ui_ready: Optional[Callable[[], None]] = None,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self.db = db
        self.library = library
        self.audio = audio
        self._on_ui_ready = on_ui_ready
        self.sm: Optional[ScreenManager] = None
        self.splash_screen: Optional[SplashScreen] = None
        self.shelf_screen: Optional[ShelfScreen] = None
        self.player_screen: Optional[NowPlayingScreen] = None
        self._powering_off = False
        self._wifi_status: Optional[WifiStatus] = None
        self._wifi_poll_lock = False
        self._wifi_modal: Optional[WifiModal] = None

    def build(self):
        self.title = "StoryBox"
        self.sm = ScreenManager(transition=FadeTransition(duration=0.14))
        _ensure_backlight_awake()

        if self.library is not None and self.audio is not None:
            self._mount_main_screens()
            self.sm.current = "shelf"
        else:
            self.splash_screen = SplashScreen(name="splash")
            self.sm.add_widget(self.splash_screen)
            self.sm.current = "splash"
            if self._on_ui_ready:
                Clock.schedule_once(lambda _dt: self._on_ui_ready(), 0.02)
        return self.sm

    def _apply_wifi_status(self, status: WifiStatus) -> None:
        self._wifi_status = status
        if self.shelf_screen is not None:
            self.shelf_screen.wifi_btn.set_connected(status.connected)

    def poll_wifi_status(self, *_args) -> None:
        if self._wifi_poll_lock:
            return
        self._wifi_poll_lock = True

        def _worker() -> None:
            try:
                st = get_wifi_status()
            except Exception:
                st = None

            def _apply(_dt: float) -> None:
                self._wifi_poll_lock = False
                if st is not None:
                    self._apply_wifi_status(st)

            Clock.schedule_once(_apply, 0)

        threading.Thread(target=_worker, daemon=True).start()

    def open_wifi_modal(self) -> None:
        if self._wifi_modal is not None:
            try:
                self._wifi_modal.dismiss()
            except Exception:
                pass
            self._wifi_modal = None

        modal = WifiModal(
            initial_status=self._wifi_status,
            vector_icon_cls=VectorIcon,
            rounded_btn_cls=RoundedButton,
            font_display=FONT_DISPLAY,
            font_body=FONT_BODY,
            font_body_heavy=FONT_BODY_HEAVY,
            font_mono=FONT_MONO,
            on_status_updated=self._apply_wifi_status,
        )
        self._wifi_modal = modal
        modal.open()

    def trigger_poweroff(self) -> None:
        Clock.schedule_once(lambda _dt: self._execute_poweroff(), 0)

    def _execute_poweroff(self) -> None:
        if self._powering_off:
            return
        self._powering_off = True

        notice = ModalView(size_hint=(0.72, None), height=dp(160), auto_dismiss=False, background_color=(0, 0, 0, 0.86))
        box = BoxLayout(orientation="vertical", padding=dp(18), spacing=dp(8))
        with box.canvas.before:
            Color(*THEME["surface"])
            box._bg = RoundedRectangle(pos=box.pos, size=box.size, radius=[dp(22)])
            Color(*THEME["border"])
            box._bd = Line(rounded_rectangle=(box.x, box.y, box.width, box.height, dp(22)), width=1.4)
        box.bind(
            pos=lambda i, v: (setattr(box._bg, "pos", v), setattr(box._bd, "rounded_rectangle", (i.x, i.y, i.width, i.height, dp(22)))),
            size=lambda i, v: (setattr(box._bg, "size", v), setattr(box._bd, "rounded_rectangle", (i.x, i.y, i.width, i.height, dp(22)))),
        )
        t_lbl = Label(text="Turning off StoryBox...", font_name=FONT_DISPLAY, color=THEME["text"], font_size="20sp", bold=True, halign="center")
        t_lbl.bind(size=lambda i, v: setattr(i, "text_size", v))
        s_lbl = Label(text="Wait until the green light stops blinking before unplugging.", font_name=FONT_BODY, color=THEME["muted"], font_size="13sp", halign="center")
        s_lbl.bind(size=lambda i, v: setattr(i, "text_size", v))
        box.add_widget(t_lbl)
        box.add_widget(s_lbl)
        notice.add_widget(box)
        notice.open()

        if self.audio:
            self.audio.shutdown()

        def _show_halt_error(err_msg: str) -> None:
            self._powering_off = False
            t_lbl.text = "Could not turn off"
            s_lbl.text = err_msg
            close_btn = RoundedButton(
                text="Close",
                bg_color=THEME["surface_alt"],
                text_color=THEME["text"],
                border_color=THEME["border"],
                lip_color=THEME["lip"],
                radius_dp=14,
                size_hint_y=None,
                height=dp(44),
            )
            close_btn.bind(on_release=lambda *_a: notice.dismiss())
            notice.height = dp(200)
            box.add_widget(close_btn)

        def _halt_worker() -> None:
            cmds = [
                ["sudo", "-n", "/usr/sbin/poweroff"],
                ["sudo", "-n", "/sbin/poweroff"],
                ["sudo", "-n", "/usr/bin/systemctl", "poweroff", "-i"],
                ["sudo", "-n", "/bin/systemctl", "poweroff", "-i"],
                ["systemctl", "poweroff", "-i"],
            ]
            last_err = "Permission denied"
            for cmd in cmds:
                try:
                    res = subprocess.run(cmd, capture_output=True, text=True, timeout=6)
                    if res.returncode == 0:
                        return
                    err = (res.stderr or res.stdout or "").strip()
                    if err:
                        last_err = err
                except Exception as exc:
                    last_err = str(exc)
            print(f"StoryBox poweroff failed: {last_err}", file=sys.stderr, flush=True)
            Clock.schedule_once(
                lambda _dt: _show_halt_error("Run 'bash install-pi.sh' or reboot once so shutdown permission is applied."),
                0,
            )

        def _run_halt(_dt: float) -> None:
            if sys.platform.startswith("linux"):
                threading.Thread(target=_halt_worker, daemon=True).start()
                return
            notice.dismiss()
            self.stop()

        Clock.schedule_once(_run_halt, 0.4)

    def _mount_main_screens(self) -> None:
        if not self.sm or self.shelf_screen is not None:
            return
        self.shelf_screen = ShelfScreen(self, name="shelf")
        self.player_screen = NowPlayingScreen(self, name="player")
        self.sm.add_widget(self.shelf_screen)
        self.sm.add_widget(self.player_screen)
        if self.audio is not None:
            self.audio.set_listener(self.schedule_refresh)
        self.refresh_all()
        Clock.schedule_once(self.poll_wifi_status, 0.6)
        Clock.schedule_interval(self.poll_wifi_status, 8.0)

    def finish_boot(self, library: LibraryManager, audio: AudioEngine) -> None:
        def _apply(_dt: float) -> None:
            self.library = library
            self.audio = audio
            self._mount_main_screens()
            if self.sm:
                self.sm.current = "shelf"
                self.sm.transition = SlideTransition(duration=0.10)

        Clock.schedule_once(_apply, 0)

    def schedule_refresh(self) -> None:
        Clock.schedule_once(lambda _dt: self.refresh_all(), 0)

    def refresh_all(self) -> None:
        cur = self.sm.current if self.sm else "shelf"
        if cur == "player":
            if self.player_screen:
                self.player_screen.refresh()
        elif self.shelf_screen:
            self.shelf_screen.refresh()

    def open_collection(self, collection: Collection) -> None:
        if not self.audio:
            return
        self.audio.play_collection(collection)
        if self.sm and self.player_screen:
            self.player_screen.refresh()
            self.sm.transition.direction = "left"
            self.sm.current = "player"

    def go_home(self) -> None:
        if self.sm and self.shelf_screen:
            self.shelf_screen.refresh()
            self.sm.transition.direction = "right"
            self.sm.current = "shelf"

    def on_stop(self) -> None:
        if self.audio:
            self.audio.shutdown()
