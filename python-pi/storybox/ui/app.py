from typing import Optional

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Line, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.screenmanager import Screen, ScreenManager, SlideTransition
from kivy.uix.scrollview import ScrollView
from kivy.uix.slider import Slider
from kivy.uix.stencilview import StencilView
from kivy.uix.widget import Widget

from ..audio import AudioEngine
from ..config import THEME, TILE_THEMES
from ..db import StoryBoxDB
from ..library import Collection, LibraryManager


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
        super().__init__(orientation="vertical", padding=dp(10), spacing=dp(8), size_hint_y=None)
        self.collection = collection
        self.on_tap = on_tap

        tile_bg, tile_border, tile_accent = TILE_THEMES[tile_index % len(TILE_THEMES)]
        border = THEME["gold"] if is_current else tile_border
        with self.canvas.before:
            Color(*THEME["lip"])
            self._lip = RoundedRectangle(pos=(self.x, self.y - dp(5)), size=self.size, radius=[dp(24)])
            Color(*tile_bg)
            self._bg = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(24)])
            Color(*border)
            self._border = Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(24)), width=1.8 if is_current else 1.4)
        self.bind(pos=self._update_bg, size=self._update_bg, state=self._update_bg)

        cover_src = str(collection.cover_path) if collection.cover_path else ""
        self.cover = RoundedImage(source=cover_src, radius_dp=16, size_hint=(1, None))
        self.add_widget(self.cover)

        unit = "chapter" if collection.kind == "audiobook" else "song"
        count = len(collection.tracks)
        is_live = is_current and is_playing
        subtitle_text = "Playing now" if is_live else f"{count} {unit}{'' if count == 1 else 's'}"
        subtitle_text = f"{subtitle_text} · {fmt_summary(collection.total_duration_sec)}"

        self.title_lbl = Label(
            text=collection.title,
            color=THEME["text"],
            font_size="17sp",
            bold=True,
            halign="left",
            valign="top",
            size_hint_y=None,
            height=dp(44),
            shorten=True,
            shorten_from="right",
        )
        self.title_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", (val[0], None)))
        self.add_widget(self.title_lbl)

        self.sub_lbl = Label(
            text=subtitle_text,
            color=tile_accent if is_live else THEME["muted"],
            font_size="12sp",
            bold=is_live,
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(18),
        )
        self.sub_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.add_widget(self.sub_lbl)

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
        inner_w = max(dp(100), self.width - dp(20))
        self.cover.height = inner_w
        self.height = inner_w + dp(98)

    def _update_bg(self, *_args) -> None:
        offset_y = -dp(3) if self.state == "down" else 0
        self._lip.pos = (self.x, self.y - dp(5))
        self._lip.size = self.size
        self._bg.pos = (self.x, self.y + offset_y)
        self._bg.size = self.size
        self._border.rounded_rectangle = (self.x, self.y + offset_y, self.width, self.height, dp(24))

    def on_release(self) -> None:
        self.on_tap(self.collection)


class ShelfScreen(Screen):
    def __init__(self, app_ref: "StoryBoxApp", **kwargs) -> None:
        super().__init__(**kwargs)
        self.app_ref = app_ref

        root = BoxLayout(orientation="vertical")
        with root.canvas.before:
            Color(*THEME["bg"])
            self._bg = RoundedRectangle(pos=root.pos, size=root.size, radius=[0])
        root.bind(pos=lambda inst, v: setattr(self._bg, "pos", v), size=lambda inst, v: setattr(self._bg, "size", v))

        # Sticky Playback / Continue Listening Header
        self.header_wrap = BoxLayout(orientation="vertical", padding=[dp(14), dp(12), dp(14), dp(10)], size_hint_y=None, height=dp(116))
        self.header_card = BoxLayout(orientation="horizontal", padding=dp(10), spacing=dp(12))
        with self.header_card.canvas.before:
            Color(*THEME["lip"])
            self._hlip = RoundedRectangle(pos=(self.header_card.x, self.header_card.y - dp(5)), size=self.header_card.size, radius=[dp(24)])
            Color(*THEME["surface"])
            self._hbg = RoundedRectangle(pos=self.header_card.pos, size=self.header_card.size, radius=[dp(24)])
            Color(*THEME["border"])
            self._hborder = Line(rounded_rectangle=(self.header_card.x, self.header_card.y, self.header_card.width, self.header_card.height, dp(24)), width=1.4)
        self.header_card.bind(
            pos=lambda inst, _v: (
                setattr(self._hlip, "pos", (inst.x, inst.y - dp(5))),
                setattr(self._hbg, "pos", inst.pos),
                setattr(self._hborder, "rounded_rectangle", (inst.x, inst.y, inst.width, inst.height, dp(24))),
            ),
            size=lambda inst, _v: (
                setattr(self._hlip, "size", inst.size),
                setattr(self._hbg, "size", inst.size),
                setattr(self._hborder, "rounded_rectangle", (inst.x, inst.y, inst.width, inst.height, dp(24))),
            ),
        )

        self.header_info_btn = ButtonBehaviorBox(orientation="horizontal", spacing=dp(12))
        self.resume_cover = RoundedImage(radius_dp=16, size_hint=(None, None), size=(dp(68), dp(68)))
        self.header_info_btn.add_widget(self.resume_cover)

        text_col = BoxLayout(orientation="vertical", spacing=dp(2))
        self.resume_kicker = Label(text="Continue Listening", color=THEME["gold"], font_size="12sp", bold=True, halign="left", size_hint_y=None, height=dp(18))
        self.resume_kicker.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.resume_title = Label(text="", color=THEME["text"], font_size="18sp", bold=True, halign="left", shorten=True, size_hint_y=None, height=dp(26))
        self.resume_title.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.resume_sub = Label(text="", color=THEME["muted"], font_size="12sp", halign="left", size_hint_y=None, height=dp(18))
        self.resume_sub.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        text_col.add_widget(self.resume_kicker)
        text_col.add_widget(self.resume_title)
        text_col.add_widget(self.resume_sub)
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
            size=(dp(100), dp(52)),
            pos_hint={"center_y": 0.5},
        )
        self.resume_btn.bind(on_release=lambda *_a: self._toggle_resume_action())
        self.header_card.add_widget(self.resume_btn)

        self.header_wrap.add_widget(self.header_card)
        root.add_widget(self.header_wrap)

        # Scrollable Cover-Art Grid
        self.scroll = ScrollView(do_scroll_x=False, bar_width=dp(4))
        self.grid = GridLayout(cols=2, spacing=dp(14), padding=[dp(14), dp(8), dp(14), dp(24)], size_hint_y=None)
        self.grid.bind(minimum_height=self.grid.setter("height"))
        self.scroll.add_widget(self.grid)
        root.add_widget(self.scroll)

        self.add_widget(root)
        self._resume_collection: Optional[Collection] = None
        Window.bind(size=lambda *_a: self._update_cols())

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
            self.header_wrap.height = dp(112)
            self.header_wrap.opacity = 1
            self.resume_cover.set_source(str(resume_col.cover_path) if resume_col.cover_path else "")
            bm = bookmarks.get(resume_col.id)
            is_active = active_col is not None and active_col.id == resume_col.id
            is_playing = is_active and self.app_ref.audio.is_playing
            unit = "Chapter" if resume_col.kind == "audiobook" else "Track"

            if is_playing:
                self.resume_kicker.text = "Now Playing"
                self.resume_sub.text = f"{unit} {self.app_ref.audio.active_track_index + 1} · {fmt_clock(self.app_ref.audio.position_sec)}"
                self.resume_btn.text = "Pause"
            elif is_active:
                self.resume_kicker.text = "Continue Listening"
                self.resume_sub.text = f"{unit} {self.app_ref.audio.active_track_index + 1} · {fmt_clock(self.app_ref.audio.position_sec)} paused"
                self.resume_btn.text = "Resume"
            elif bm and not bm["completed"]:
                self.resume_kicker.text = "Continue Listening"
                self.resume_sub.text = f"{unit} {bm['track_index'] + 1} · {fmt_clock(bm['position_sec'])} saved"
                self.resume_btn.text = "Resume"
            else:
                self.resume_kicker.text = "Up Next"
                self.resume_sub.text = f"{resume_col.author} · {fmt_summary(resume_col.total_duration_sec)}"
                self.resume_btn.text = "Play"
            self.resume_title.text = resume_col.title
        else:
            self.header_wrap.height = 0
            self.header_wrap.opacity = 0

        self.grid.clear_widgets()
        for idx, col in enumerate(collections):
            bm = bookmarks.get(col.id)
            pct = 0.0
            if bm and col.tracks:
                if bm["completed"]:
                    pct = 100.0
                else:
                    total = col.total_duration_sec or sum(max(1.0, t.duration_sec) for t in col.tracks)
                    elapsed = bm["position_sec"] + sum(t.duration_sec for t in col.tracks[: bm["track_index"]])
                    pct = min(98.0, max(4.0, (elapsed / max(1.0, total)) * 100.0))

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


class ButtonBehaviorBox(ButtonBehavior, BoxLayout):
    pass


class NowPlayingScreen(Screen):
    def __init__(self, app_ref: "StoryBoxApp", **kwargs) -> None:
        super().__init__(**kwargs)
        self.app_ref = app_ref
        self._scrubbing = False

        root = BoxLayout(orientation="vertical")
        with root.canvas.before:
            Color(*THEME["bg"])
            self._bg = RoundedRectangle(pos=root.pos, size=root.size, radius=[0])
        root.bind(pos=lambda inst, v: setattr(self._bg, "pos", v), size=lambda inst, v: setattr(self._bg, "size", v))

        # Sticky Top Header with Back & Chapters
        header = BoxLayout(orientation="horizontal", padding=[dp(14), dp(12)], spacing=dp(10), size_hint_y=None, height=dp(74))
        self.back_btn = RoundedButton(
            text="Back",
            bg_color=THEME["surface"],
            text_color=THEME["text"],
            border_color=THEME["border"],
            radius_dp=14,
            bold=True,
            size_hint=(None, None),
            size=(dp(88), dp(50)),
        )
        self.back_btn.bind(on_release=lambda *_a: self.app_ref.go_home())
        header.add_widget(self.back_btn)

        title_box = BoxLayout(orientation="vertical")
        self.col_title_lbl = Label(text="", color=THEME["text"], font_size="15sp", bold=True, halign="center", shorten=True)
        self.col_title_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.chapter_counter_lbl = Label(text="", color=THEME["muted"], font_size="12sp", halign="center")
        self.chapter_counter_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        title_box.add_widget(self.col_title_lbl)
        title_box.add_widget(self.chapter_counter_lbl)
        header.add_widget(title_box)

        self.chapters_btn = RoundedButton(
            text="Chapters",
            bg_color=THEME["surface"],
            text_color=THEME["text"],
            border_color=THEME["border"],
            radius_dp=14,
            bold=True,
            size_hint=(None, None),
            size=(dp(96), dp(50)),
        )
        self.chapters_btn.bind(on_release=lambda *_a: self._open_chapters_modal())
        header.add_widget(self.chapters_btn)
        root.add_widget(header)

        # Stage (side-by-side in landscape, stacked in portrait)
        self.stage = BoxLayout(orientation="horizontal", padding=[dp(24), dp(12), dp(24), dp(20)], spacing=dp(24))

        self.cover_wrap = BoxLayout(orientation="vertical", size_hint=(0.44, 1))
        self.cover = RoundedImage(radius_dp=22, size_hint=(None, None), pos_hint={"center_x": 0.5, "center_y": 0.5})
        self.cover_wrap.bind(size=self._resize_cover)
        self.cover_wrap.add_widget(self.cover)
        self.stage.add_widget(self.cover_wrap)

        self.controls_col = BoxLayout(orientation="vertical", spacing=dp(12), size_hint=(0.56, 1))
        self.controls_col.add_widget(Widget(size_hint_y=0.2))

        # Track Info
        self.track_title_lbl = Label(text="", color=THEME["text"], font_size="22sp", bold=True, halign="center", shorten=True, size_hint_y=None, height=dp(32))
        self.track_title_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.author_lbl = Label(text="", color=THEME["muted"], font_size="14sp", halign="center", size_hint_y=None, height=dp(22))
        self.author_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.controls_col.add_widget(self.track_title_lbl)
        self.controls_col.add_widget(self.author_lbl)

        # Scrubber
        scrub_box = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(62))
        self.scrub_slider = Slider(min=0, max=100, value=0, cursor_size=(dp(24), dp(24)))
        self.scrub_slider.bind(
            on_touch_down=self._on_scrub_down,
            on_touch_up=self._on_scrub_up,
        )
        scrub_box.add_widget(self.scrub_slider)

        time_row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(20))
        self.elapsed_lbl = Label(text="0:00", color=THEME["muted"], font_size="12sp", halign="left")
        self.elapsed_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.remain_lbl = Label(text="-0:00", color=THEME["muted"], font_size="12sp", halign="right")
        self.remain_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        time_row.add_widget(self.elapsed_lbl)
        time_row.add_widget(self.remain_lbl)
        scrub_box.add_widget(time_row)
        self.controls_col.add_widget(scrub_box)

        # 3-Button Toy-Box Transport Cluster (Prev / Play-Pause / Next)
        transport = BoxLayout(orientation="horizontal", spacing=dp(18), size_hint=(None, None), size=(dp(268), dp(84)), pos_hint={"center_x": 0.5})
        self.prev_btn = RoundedButton(text="Prev", bg_color=THEME["surface_alt"], border_color=THEME["border"], lip_color=THEME["lip"], radius_dp=18, bold=True, size_hint=(None, None), size=(dp(70), dp(64)), pos_hint={"center_y": 0.5})
        self.prev_btn.bind(on_release=lambda *_a: self.app_ref.audio.prev_track())

        self.play_btn = RoundedButton(text="Pause", bg_color=THEME["accent"], text_color=THEME["accent_text"], border_color=None, lip_color=THEME["accent_lip"], radius_dp=24, bold=True, font_size="18sp", size_hint=(None, None), size=(dp(92), dp(84)))
        self.play_btn.bind(on_release=lambda *_a: self.app_ref.audio.toggle_play())

        self.next_btn = RoundedButton(text="Next", bg_color=THEME["surface_alt"], border_color=THEME["border"], lip_color=THEME["lip"], radius_dp=18, bold=True, size_hint=(None, None), size=(dp(70), dp(64)), pos_hint={"center_y": 0.5})
        self.next_btn.bind(on_release=lambda *_a: self.app_ref.audio.next_track())

        transport.add_widget(self.prev_btn)
        transport.add_widget(self.play_btn)
        transport.add_widget(self.next_btn)
        self.controls_col.add_widget(transport)

        # Safe Volume Control
        vol_card = BoxLayout(orientation="vertical", padding=[dp(14), dp(10)], size_hint_y=None, height=dp(74))
        with vol_card.canvas.before:
            Color(*THEME["surface"])
            vol_card._bg = RoundedRectangle(pos=vol_card.pos, size=vol_card.size, radius=[dp(16)])
            Color(*THEME["border"])
            vol_card._bd = Line(rounded_rectangle=(vol_card.x, vol_card.y, vol_card.width, vol_card.height, dp(16)), width=1.0)
        vol_card.bind(
            pos=lambda inst, _v: (
                setattr(inst._bg, "pos", inst.pos),
                setattr(inst._bd, "rounded_rectangle", (inst.x, inst.y, inst.width, inst.height, dp(16))),
            ),
            size=lambda inst, _v: (
                setattr(inst._bg, "size", inst.size),
                setattr(inst._bd, "rounded_rectangle", (inst.x, inst.y, inst.width, inst.height, dp(16))),
            ),
        )

        vol_top = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(20))
        self.vol_cap_lbl = Label(text="Safe volume cap: 65%", color=THEME["muted"], font_size="12sp", halign="left")
        self.vol_cap_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.vol_val_lbl = Label(text="50%", color=THEME["text"], font_size="12sp", bold=True, halign="right")
        self.vol_val_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        vol_top.add_widget(self.vol_cap_lbl)
        vol_top.add_widget(self.vol_val_lbl)
        vol_card.add_widget(vol_top)

        self.vol_slider = Slider(min=0, max=65, value=50, step=1, cursor_size=(dp(24), dp(24)))
        self.vol_slider.bind(value=self._on_volume_change)
        vol_card.add_widget(self.vol_slider)
        self.controls_col.add_widget(vol_card)
        self.controls_col.add_widget(Widget(size_hint_y=0.2))

        self.stage.add_widget(self.controls_col)
        root.add_widget(self.stage)
        self.add_widget(root)
        Window.bind(size=lambda *_a: self._update_layout())
        self._update_layout()

    def _update_layout(self) -> None:
        orient = self.app_ref.db.get_settings().get("orientation", "auto")
        is_landscape = orient == "landscape" or (orient == "auto" and Window.width > Window.height)
        if is_landscape:
            self.stage.orientation = "horizontal"
            self.stage.padding = [dp(24), dp(10), dp(24), dp(18)]
            self.stage.spacing = dp(24)
            self.cover_wrap.size_hint = (0.44, 1)
            self.controls_col.size_hint = (0.56, 1)
        else:
            self.stage.orientation = "vertical"
            self.stage.padding = [dp(20), dp(8), dp(20), dp(20)]
            self.stage.spacing = dp(12)
            self.cover_wrap.size_hint = (1, 0.44)
            self.controls_col.size_hint = (1, 0.56)

    def _resize_cover(self, inst, _val) -> None:
        side = max(dp(120), min(inst.width * 0.86, inst.height * 0.88, dp(360)))
        self.cover.size = (side, side)

    def _on_scrub_down(self, slider, touch) -> bool:
        if slider.collide_point(*touch.pos):
            self._scrubbing = True
        return False

    def _on_scrub_up(self, slider, _touch) -> bool:
        if self._scrubbing:
            self._scrubbing = False
            self.app_ref.audio.seek_to(slider.value)
        return False

    def _on_volume_change(self, _slider, value: float) -> None:
        val = int(round(value))
        self.vol_val_lbl.text = f"{val}%"
        self.app_ref.audio.set_volume(val)

    def _open_chapters_modal(self) -> None:
        col = self.app_ref.audio.active_collection
        if not col:
            return
        modal = ModalView(size_hint=(0.92, 0.72), background_color=(0, 0, 0, 0.75))
        box = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(10))
        with box.canvas.before:
            Color(*THEME["surface"])
            box._bg = RoundedRectangle(pos=box.pos, size=box.size, radius=[dp(20)])
        box.bind(pos=lambda i, v: setattr(box._bg, "pos", v), size=lambda i, v: setattr(box._bg, "size", v))

        top = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(48))
        lbl = Label(text="Chapters" if col.kind == "audiobook" else "Tracks", color=THEME["text"], font_size="18sp", bold=True, halign="left")
        lbl.bind(size=lambda i, v: setattr(i, "text_size", v))
        close_btn = RoundedButton(text="Close", bg_color=THEME["bg"], border_color=THEME["border"], radius_dp=12, size_hint=(None, None), size=(dp(84), dp(42)))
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
                text_color=THEME["accent"] if is_cur else THEME["text"],
                border_color=THEME["border"],
                radius_dp=14,
                size_hint_y=None,
                height=dp(56),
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
        if int(round(self.vol_slider.value)) != cur_vol:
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
