from pathlib import Path
from typing import Optional

from kivy.app import App
from kivy.clock import Clock
from kivy.core.text import LabelBase
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, Line, RoundedRectangle
from kivy.metrics import dp
from kivy.properties import NumericProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.screenmanager import Screen, ScreenManager, SlideTransition
from kivy.uix.scrollview import ScrollView
from kivy.uix.stencilview import StencilView
from kivy.uix.widget import Widget

from ..audio import AudioEngine
from ..config import THEME, TILE_THEMES
from ..db import StoryBoxDB
from ..library import Collection, LibraryManager


def _pick_font(*candidates: Path) -> str:
    for p in candidates:
        if p.exists() and p.stat().st_size > 1000:
            return str(p)
    return ""


def _register_fonts() -> tuple[str, str]:
    fonts_dir = Path(__file__).resolve().parent / "fonts"
    sys_quicksand_bold = Path("/usr/share/fonts/truetype/quicksand/Quicksand-Bold.ttf")
    sys_quicksand_reg = Path("/usr/share/fonts/truetype/quicksand/Quicksand-Regular.ttf")

    display_ttf = _pick_font(fonts_dir / "Fredoka-Bold.ttf", sys_quicksand_bold)
    body_ttf = _pick_font(fonts_dir / "Nunito-Bold.ttf", sys_quicksand_reg, sys_quicksand_bold)

    display_name = "Roboto"
    body_name = "Roboto"
    if display_ttf:
        try:
            LabelBase.register(name="StoryDisplay", fn_regular=display_ttf, fn_bold=display_ttf)
            display_name = "StoryDisplay"
        except Exception:
            pass
    if body_ttf:
        try:
            LabelBase.register(name="StoryBody", fn_regular=body_ttf, fn_bold=body_ttf)
            body_name = "StoryBody"
        except Exception:
            pass
    return display_name, body_name


FONT_DISPLAY, FONT_BODY = _register_fonts()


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
    """3-bar animated golden soundwave equalizer shown during playback."""

    def __init__(self, bar_color=THEME["gold"], **kwargs) -> None:
        super().__init__(size_hint=(None, None), size=(dp(18), dp(14)), **kwargs)
        self._bar_color = bar_color
        self._phase = 0.0
        self._bars = []
        with self.canvas:
            self._color = Color(*bar_color)
            for _ in range(3):
                self._bars.append(RoundedRectangle(pos=self.pos, size=(dp(4), dp(6)), radius=[dp(2)]))
        self.bind(pos=self._draw, size=self._draw, opacity=self._draw)
        Clock.schedule_interval(self._tick, 1 / 12.0)

    def _tick(self, dt: float) -> None:
        if self.opacity <= 0:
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


class RoundedImage(StencilView):
    """Square cover artwork clipped to rounded corners."""

    def __init__(self, source: str = "", radius_dp: float = 16, **kwargs) -> None:
        super().__init__(**kwargs)
        self.radius_dp = radius_dp
        self.img = Image(source=source)
        if hasattr(self.img, "fit_mode"):
            self.img.fit_mode = "cover"
        else:
            self.img.allow_stretch = True
            self.img.keep_ratio = False
        self.add_widget(self.img)

        with self.canvas.before:
            self._stencil_color = Color(1, 1, 1, 1)
            self._stencil_rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(radius_dp)])

        self.bind(pos=self._sync, size=self._sync)

    def _sync(self, *_args) -> None:
        self._stencil_rect.pos = self.pos
        self._stencil_rect.size = self.size
        self._stencil_rect.radius = [dp(self.radius_dp)]
        self.img.pos = self.pos
        self.img.size = self.size

    def set_source(self, source: str) -> None:
        if self.img.source != source:
            self.img.source = source
            self.img.reload()


class RoundedButton(Button):
    def __init__(
        self,
        bg_color=THEME["surface_alt"],
        text_color=THEME["text"],
        border_color=THEME["border"],
        lip_color=THEME["lip"],
        radius_dp: float = 16,
        **kwargs,
    ) -> None:
        kwargs.setdefault("font_name", FONT_DISPLAY)
        super().__init__(**kwargs)
        self.background_normal = ""
        self.background_down = ""
        self.background_color = (0, 0, 0, 0)
        self.color = text_color
        self._bg_color = bg_color
        self._border_color = border_color
        self._lip_color = lip_color
        self._radius_dp = radius_dp

        with self.canvas.before:
            self._lip_instr = Color(*lip_color)
            self._lip_rect = RoundedRectangle(pos=(self.x, self.y - dp(4)), size=self.size, radius=[dp(radius_dp)])
            self._color_instr = Color(*bg_color)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(radius_dp)])
            self._border_instr = Color(*(border_color if border_color else (0, 0, 0, 0)))
            self._border_line = Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(radius_dp)), width=1.4)

        self.bind(pos=self._redraw, size=self._redraw, state=self._on_state)

    def _on_state(self, *_args) -> None:
        r, g, b, a = self._bg_color
        if self.state == "down":
            self._color_instr.rgba = (max(0, r - 0.06), max(0, g - 0.06), max(0, b - 0.06), a)
        else:
            self._color_instr.rgba = (r, g, b, a)
        self._redraw()

    def _redraw(self, *_args) -> None:
        offset_y = -dp(2) if self.state == "down" else 0
        self._lip_rect.pos = (self.x, self.y - dp(4))
        self._lip_rect.size = self.size
        self._rect.pos = (self.x, self.y + offset_y)
        self._rect.size = self.size
        self._border_line.rounded_rectangle = (self.x, self.y + offset_y, self.width, self.height, dp(self._radius_dp))


class CollectionTile(ButtonBehavior, BoxLayout):
    def __init__(
        self,
        collection: Collection,
        tile_index: int,
        is_current: bool,
        is_playing: bool,
        progress_pct: float,
        on_tap,
    ) -> None:
        super().__init__(orientation="vertical", padding=dp(9), spacing=dp(7), size_hint_y=None)
        self.collection = collection
        self.on_tap = on_tap

        tile_bg, tile_border, tile_accent = TILE_THEMES[tile_index % len(TILE_THEMES)]
        border = THEME["gold"] if is_current else tile_border
        with self.canvas.before:
            Color(*THEME["lip"])
            self._lip = RoundedRectangle(pos=(self.x, self.y - dp(5)), size=self.size, radius=[dp(22)])
            Color(*tile_bg)
            self._bg = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(22)])
            Color(*border)
            self._border = Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(22)), width=1.8 if is_current else 1.4)
        self.bind(pos=self._update_bg, size=self._update_bg, state=self._update_bg)

        cover_src = str(collection.cover_path) if collection.cover_path else ""
        self.cover = RoundedImage(source=cover_src, radius_dp=14, size_hint=(1, None))
        self.add_widget(self.cover)

        unit = "chapter" if collection.kind == "audiobook" else "song"
        count = len(collection.tracks)
        is_live = is_current and is_playing
        subtitle_text = "Playing now" if is_live else f"{count} {unit}{'' if count == 1 else 's'}"
        subtitle_text = f"{subtitle_text} · {fmt_summary(collection.total_duration_sec)}"

        self.title_lbl = Label(
            text=collection.title,
            font_name=FONT_DISPLAY,
            color=THEME["text"],
            font_size="16sp",
            bold=True,
            halign="left",
            valign="top",
            size_hint_y=None,
            height=dp(40),
            shorten=True,
            shorten_from="right",
        )
        self.title_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", (val[0], None)))
        self.add_widget(self.title_lbl)

        sub_row = BoxLayout(orientation="horizontal", spacing=dp(5), size_hint_y=None, height=dp(18))
        if is_live:
            sub_row.add_widget(SoundWaveBars(bar_color=tile_accent))
        self.sub_lbl = Label(
            text=subtitle_text,
            font_name=FONT_BODY,
            color=tile_accent if is_live else THEME["muted"],
            font_size="11.5sp",
            bold=is_live,
            halign="left",
            valign="middle",
        )
        self.sub_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        sub_row.add_widget(self.sub_lbl)
        self.add_widget(sub_row)

        if 0 < progress_pct < 100:
            bar = Widget(size_hint_y=None, height=dp(5))
            with bar.canvas:
                Color(*THEME["track_bg"])
                bar._bg = RoundedRectangle(pos=bar.pos, size=bar.size, radius=[dp(2.5)])
                Color(*tile_accent)
                bar._fill = RoundedRectangle(pos=bar.pos, size=(bar.width * (progress_pct / 100.0), bar.height), radius=[dp(2.5)])
            bar.bind(
                pos=lambda inst, _v, p=progress_pct: (
                    setattr(inst._bg, "pos", inst.pos),
                    setattr(inst._fill, "pos", inst.pos),
                    setattr(inst._fill, "size", (inst.width * (p / 100.0), inst.height)),
                ),
                size=lambda inst, _v, p=progress_pct: (
                    setattr(inst._bg, "size", inst.size),
                    setattr(inst._fill, "size", (inst.width * (p / 100.0), inst.height)),
                ),
            )
            self.add_widget(bar)

        self.bind(width=self._recalc_height)

    def _recalc_height(self, *_args) -> None:
        inner_w = max(dp(90), self.width - dp(18))
        self.cover.height = inner_w
        self.height = inner_w + dp(88)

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

        self.header_info_btn = ButtonBehaviorBox(orientation="horizontal", spacing=dp(12))
        self.resume_cover = RoundedImage(radius_dp=14, size_hint=(None, None), size=(dp(64), dp(64)), pos_hint={"center_y": 0.5})
        self.header_info_btn.add_widget(self.resume_cover)

        text_col = BoxLayout(orientation="vertical", spacing=dp(2))
        kicker_row = BoxLayout(orientation="horizontal", spacing=dp(6), size_hint_y=None, height=dp(16))
        self.header_wave = SoundWaveBars(bar_color=THEME["gold"])
        self.header_wave.opacity = 0
        self.resume_kicker = Label(text="Continue Listening", font_name=FONT_BODY, color=THEME["gold"], font_size="12sp", bold=True, halign="left")
        self.resume_kicker.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        kicker_row.add_widget(self.header_wave)
        kicker_row.add_widget(self.resume_kicker)

        self.resume_title = Label(text="", font_name=FONT_DISPLAY, color=THEME["text"], font_size="18sp", bold=True, halign="left", shorten=True, size_hint_y=None, height=dp(24))
        self.resume_title.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.resume_sub = Label(text="", font_name=FONT_BODY, color=THEME["muted"], font_size="12sp", halign="left", size_hint_y=None, height=dp(16))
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
            text="Resume",
            bg_color=THEME["accent"],
            text_color=THEME["accent_text"],
            border_color=None,
            lip_color=THEME["accent_lip"],
            radius_dp=16,
            bold=True,
            font_size="15sp",
            size_hint=(None, None),
            size=(dp(106), dp(52)),
            pos_hint={"center_y": 0.5},
        )
        self.resume_btn.bind(on_release=lambda *_a: self._toggle_resume_action())
        self.header_card.add_widget(self.resume_btn)

        self.header_wrap.add_widget(self.header_card)
        root.add_widget(self.header_wrap)

        # Scrollable Cover-Art Grid
        self.scroll = ScrollView(do_scroll_x=False, bar_width=dp(4))
        self.grid = GridLayout(cols=3, spacing=dp(14), padding=[dp(14), dp(8), dp(14), dp(22)], size_hint_y=None)
        self.grid.bind(minimum_height=self.grid.setter("height"))
        self.scroll.add_widget(self.grid)
        root.add_widget(self.scroll)

        self.add_widget(root)
        self._resume_collection: Optional[Collection] = None
        Window.bind(size=lambda *_a: self._update_cols())

    def _sync_header_bar(self, *_args) -> None:
        self._hbar_bg.pos = self.header_bar.pos
        self._hbar_bg.size = self.header_bar.size
        self._hbar_fill.pos = self.header_bar.pos
        self._hbar_fill.size = (self.header_bar.width * (self._header_pct / 100.0), self.header_bar.height)

    def _update_cols(self) -> None:
        orient = self.app_ref.db.get_settings().get("orientation", "auto")
        if orient == "portrait":
            cols = 2
        elif orient == "landscape":
            cols = 3
        else:
            cols = 3 if Window.width > Window.height else 2
        if self.grid.cols != cols:
            self.grid.cols = cols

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
        self._update_cols()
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
                self.resume_btn.text = "Pause"
                self._header_pct = self._collection_pct(resume_col, bookmarks)
            elif is_active:
                self.resume_kicker.text = "Continue Listening"
                self.resume_sub.text = f"{unit} {self.app_ref.audio.active_track_index + 1} · {fmt_clock(self.app_ref.audio.position_sec)} paused"
                self.resume_btn.text = "Resume"
                self._header_pct = self._collection_pct(resume_col, bookmarks)
            elif bm and not bm["completed"]:
                self.resume_kicker.text = "Continue Listening"
                self.resume_sub.text = f"{unit} {bm['track_index'] + 1} · {fmt_clock(bm['position_sec'])} saved"
                self.resume_btn.text = "Resume"
                self._header_pct = self._collection_pct(resume_col, bookmarks)
            else:
                self.resume_kicker.text = "Up Next"
                self.resume_sub.text = f"{resume_col.author} · {fmt_summary(resume_col.total_duration_sec)}"
                self.resume_btn.text = "Play"
                self._header_pct = 0.0

            self.header_bar.opacity = 1 if self._header_pct > 0 else 0
            self._sync_header_bar()
            self.resume_title.text = resume_col.title
        else:
            self.header_wrap.height = 0
            self.header_wrap.opacity = 0

        self.grid.clear_widgets()
        for idx, col in enumerate(collections):
            pct = self._collection_pct(col, bookmarks)
            is_cur = active_col is not None and active_col.id == col.id
            tile = CollectionTile(
                col,
                tile_index=idx,
                is_current=is_cur,
                is_playing=self.app_ref.audio.is_playing,
                progress_pct=pct,
                on_tap=self.app_ref.open_collection,
            )
            self.grid.add_widget(tile)


class NowPlayingScreen(Screen):
    def __init__(self, app_ref: "StoryBoxApp", **kwargs) -> None:
        super().__init__(**kwargs)
        self.app_ref = app_ref
        self._scrubbing = False

        root = BoxLayout(orientation="vertical")
        draw_starlight_bg(root)

        # Sticky Tactile Top Header
        header = BoxLayout(orientation="horizontal", padding=[dp(14), dp(10)], spacing=dp(10), size_hint_y=None, height=dp(64))
        self.back_btn = RoundedButton(
            text="Back",
            bg_color=THEME["surface"],
            text_color=THEME["text"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=14,
            bold=True,
            font_size="14sp",
            size_hint=(None, None),
            size=(dp(88), dp(44)),
        )
        self.back_btn.bind(on_release=lambda *_a: self.app_ref.go_home())
        header.add_widget(self.back_btn)

        title_box = BoxLayout(orientation="vertical")
        self.col_title_lbl = Label(text="", font_name=FONT_DISPLAY, color=THEME["text"], font_size="16sp", bold=True, halign="center", shorten=True)
        self.col_title_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.chapter_counter_lbl = Label(text="", font_name=FONT_BODY, color=THEME["muted"], font_size="12sp", halign="center")
        self.chapter_counter_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        title_box.add_widget(self.col_title_lbl)
        title_box.add_widget(self.chapter_counter_lbl)
        header.add_widget(title_box)

        self.chapters_btn = RoundedButton(
            text="Chapters",
            bg_color=THEME["surface"],
            text_color=THEME["text"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=14,
            bold=True,
            font_size="14sp",
            size_hint=(None, None),
            size=(dp(102), dp(44)),
        )
        self.chapters_btn.bind(on_release=lambda *_a: self._open_chapters_modal())
        header.add_widget(self.chapters_btn)
        root.add_widget(header)

        # Stage (side-by-side in landscape, stacked in portrait)
        self.stage = BoxLayout(orientation="horizontal", padding=[dp(22), dp(8), dp(22), dp(16)], spacing=dp(22))

        # Framed Cover Art with Playing Halo
        self.cover_wrap = BoxLayout(orientation="vertical", size_hint=(0.44, 1))
        self.cover_frame = BoxLayout(padding=dp(8), size_hint=(None, None), pos_hint={"center_x": 0.5, "center_y": 0.5})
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

        self.controls_col = BoxLayout(orientation="vertical", spacing=dp(10), size_hint=(0.56, 1))
        self.controls_col.add_widget(Widget(size_hint_y=0.15))

        # Track Info
        self.track_title_lbl = Label(text="", font_name=FONT_DISPLAY, color=THEME["text"], font_size="20sp", bold=True, halign="center", shorten=True, size_hint_y=None, height=dp(30))
        self.track_title_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.author_lbl = Label(text="", font_name=FONT_BODY, color=THEME["muted"], font_size="13sp", halign="center", size_hint_y=None, height=dp(20))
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
        self.elapsed_lbl = Label(text="0:00", font_name=FONT_BODY, color=THEME["muted"], font_size="12sp", halign="left")
        self.elapsed_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.remain_lbl = Label(text="-0:00", font_name=FONT_BODY, color=THEME["muted"], font_size="12sp", halign="right")
        self.remain_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        time_row.add_widget(self.elapsed_lbl)
        time_row.add_widget(self.remain_lbl)
        scrub_box.add_widget(time_row)
        self.controls_col.add_widget(scrub_box)

        # 3-Button Toy-Box Transport Cluster (Prev / Play-Pause / Next)
        transport = BoxLayout(orientation="horizontal", spacing=dp(16), size_hint=(None, None), size=(dp(248), dp(76)), pos_hint={"center_x": 0.5})
        self.prev_btn = RoundedButton(text="Prev", bg_color=THEME["surface_alt"], border_color=THEME["border"], lip_color=THEME["lip"], radius_dp=16, bold=True, font_size="15sp", size_hint=(None, None), size=(dp(66), dp(58)), pos_hint={"center_y": 0.5})
        self.prev_btn.bind(on_release=lambda *_a: self.app_ref.audio.prev_track())

        self.play_btn = RoundedButton(text="Pause", bg_color=THEME["accent"], text_color=THEME["accent_text"], border_color=None, lip_color=THEME["accent_lip"], radius_dp=22, bold=True, font_size="18sp", size_hint=(None, None), size=(dp(84), dp(76)))
        self.play_btn.bind(on_release=lambda *_a: self.app_ref.audio.toggle_play())

        self.next_btn = RoundedButton(text="Next", bg_color=THEME["surface_alt"], border_color=THEME["border"], lip_color=THEME["lip"], radius_dp=16, bold=True, font_size="15sp", size_hint=(None, None), size=(dp(66), dp(58)), pos_hint={"center_y": 0.5})
        self.next_btn.bind(on_release=lambda *_a: self.app_ref.audio.next_track())

        transport.add_widget(self.prev_btn)
        transport.add_widget(self.play_btn)
        transport.add_widget(self.next_btn)
        self.controls_col.add_widget(transport)

        # Cozy Safe Volume Card
        vol_card = BoxLayout(orientation="vertical", padding=[dp(14), dp(8)], size_hint_y=None, height=dp(68))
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

        vol_top = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(18))
        self.vol_cap_lbl = Label(text="Safe volume cap: 100%", font_name=FONT_BODY, color=THEME["muted"], font_size="12sp", halign="left")
        self.vol_cap_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.vol_val_lbl = Label(text="100%", font_name=FONT_DISPLAY, color=THEME["text"], font_size="13sp", bold=True, halign="right")
        self.vol_val_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        vol_top.add_widget(self.vol_cap_lbl)
        vol_top.add_widget(self.vol_val_lbl)
        vol_card.add_widget(vol_top)

        self.vol_slider = StorySlider(
            fill_color=(45 / 255, 212 / 255, 191 / 255, 1),
            on_live_change=self._on_volume_change,
            on_drag_end=self._on_volume_change,
        )
        vol_card.add_widget(self.vol_slider)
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
            self.stage.padding = [dp(22), dp(8), dp(22), dp(16)]
            self.stage.spacing = dp(22)
            self.cover_wrap.size_hint = (0.44, 1)
            self.controls_col.size_hint = (0.56, 1)
        else:
            self.stage.orientation = "vertical"
            self.stage.padding = [dp(18), dp(8), dp(18), dp(18)]
            self.stage.spacing = dp(10)
            self.cover_wrap.size_hint = (1, 0.42)
            self.controls_col.size_hint = (1, 0.58)

    def _resize_cover(self, inst, _val) -> None:
        side = max(dp(120), min(inst.width * 0.88, inst.height * 0.90, dp(340)))
        self.cover_frame.size = (side, side)

    def _on_scrub_live(self, value: float) -> None:
        self._scrubbing = True
        dur = max(1.0, self.scrub_slider.max)
        self.elapsed_lbl.text = fmt_clock(value)
        self.remain_lbl.text = f"-{fmt_clock(max(0.0, dur - value))}"

    def _on_scrub_end(self, value: float) -> None:
        self._scrubbing = False
        self.app_ref.audio.seek_to(value)

    def _on_volume_change(self, value: float) -> None:
        val = int(round(value))
        self.vol_val_lbl.text = f"{val}%"
        self.app_ref.audio.set_volume(val)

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
        close_btn = RoundedButton(text="Close", bg_color=THEME["bg"], border_color=THEME["border"], lip_color=THEME["lip"], radius_dp=12, size_hint=(None, None), size=(dp(84), dp(40)))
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

        self.play_btn.text = "Pause" if audio.is_playing else "Play"
        self.prev_btn.disabled = audio.active_track_index == 0 and audio.position_sec <= 4.0
        self.next_btn.disabled = audio.active_track_index + 1 >= len(col.tracks)

        max_vol = settings["max_volume_percent"]
        cur_vol = min(settings["current_volume_percent"], max_vol)
        self.vol_cap_lbl.text = f"Safe volume cap: {max_vol}%"
        self.vol_val_lbl.text = f"{cur_vol}%"
        self.vol_slider.max = max_vol
        if not self.vol_slider._dragging and int(round(self.vol_slider.value)) != cur_vol:
            self.vol_slider.value = cur_vol


class StoryBoxApp(App):
    def __init__(self, db: StoryBoxDB, library: LibraryManager, audio: AudioEngine, **kwargs) -> None:
        super().__init__(**kwargs)
        self.db = db
        self.library = library
        self.audio = audio
        self.sm: Optional[ScreenManager] = None
        self.shelf_screen: Optional[ShelfScreen] = None
        self.player_screen: Optional[NowPlayingScreen] = None

    def build(self):
        self.title = "StoryBox"
        self.sm = ScreenManager(transition=SlideTransition(duration=0.18))
        self.shelf_screen = ShelfScreen(self, name="shelf")
        self.player_screen = NowPlayingScreen(self, name="player")
        self.sm.add_widget(self.shelf_screen)
        self.sm.add_widget(self.player_screen)

        self.audio.set_listener(self.schedule_refresh)
        self.refresh_all()
        return self.sm

    def schedule_refresh(self) -> None:
        Clock.schedule_once(lambda _dt: self.refresh_all(), 0)

    def refresh_all(self) -> None:
        if self.shelf_screen:
            self.shelf_screen.refresh()
        if self.player_screen and self.sm and self.sm.current == "player":
            self.player_screen.refresh()

    def open_collection(self, collection: Collection) -> None:
        self.audio.play_collection(collection)
        if self.sm and self.player_screen:
            self.sm.transition.direction = "left"
            self.sm.current = "player"
            self.player_screen.refresh()

    def go_home(self) -> None:
        if self.sm and self.shelf_screen:
            self.sm.transition.direction = "right"
            self.sm.current = "shelf"
            self.shelf_screen.refresh()

    def on_stop(self) -> None:
        self.audio.shutdown()
