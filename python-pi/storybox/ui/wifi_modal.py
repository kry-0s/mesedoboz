from __future__ import annotations

import threading
from typing import Callable, List, Optional

from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Line, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from ..config import THEME
from ..wifi import WifiNetwork, WifiStatus, connect_wifi, get_wifi_status, scan_wifi_networks


class KeyButton(ButtonBehavior, BoxLayout):
    """Compact Starlight-styled touch key for the Wi-Fi password keyboard."""

    def __init__(
        self,
        label_text: str,
        font_name: str,
        on_press_key: Callable[[str], None],
        key_id: Optional[str] = None,
        bg_color=THEME["surface_alt"],
        text_color=THEME["text"],
        border_color=THEME["border"],
        font_size: str = "14sp",
        bold: bool = True,
        **kwargs,
    ) -> None:
        super().__init__(orientation="horizontal", **kwargs)
        self.key_id = key_id if key_id is not None else label_text
        self._on_press_key = on_press_key
        self._bg_color = bg_color
        self._border_color = border_color

        with self.canvas.before:
            self._bg_instr = Color(*bg_color)
            self._bg_rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(9)])
            self._bd_instr = Color(*border_color)
            self._bd_line = Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(9)), width=1.0)

        self.lbl = Label(
            text=label_text,
            font_name=font_name,
            color=text_color,
            font_size=font_size,
            bold=bold,
            halign="center",
            valign="middle",
        )
        self.lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.add_widget(self.lbl)

        self.bind(pos=self._redraw, size=self._redraw, state=self._on_state)

    def _on_state(self, *_args) -> None:
        r, g, b, a = self._bg_color
        if self.state == "down":
            self._bg_instr.rgba = (min(1.0, r + 0.14), min(1.0, g + 0.14), min(1.0, b + 0.16), a)
        else:
            self._bg_instr.rgba = (r, g, b, a)

    def _redraw(self, *_args) -> None:
        self._bg_rect.pos = self.pos
        self._bg_rect.size = self.size
        self._bd_line.rounded_rectangle = (self.x, self.y, self.width, self.height, dp(9))

    def on_release(self) -> None:
        self._on_press_key(self.key_id)


class WifiNetworkRow(ButtonBehavior, BoxLayout):
    """Tap row representing a single discovered Wi-Fi network."""

    def __init__(
        self,
        network: WifiNetwork,
        vector_icon_cls,
        font_display: str,
        font_body: str,
        font_body_heavy: str,
        on_select: Callable[[WifiNetwork], None],
    ) -> None:
        super().__init__(
            orientation="horizontal",
            padding=[dp(12), dp(8)],
            spacing=dp(12),
            size_hint_y=None,
            height=dp(58),
        )
        self.network = network
        self._on_select = on_select
        is_active = network.in_use

        self._bg_rgba = (16 / 255, 185 / 255, 129 / 255, 0.14) if is_active else THEME["surface_alt"]
        border_rgba = (52 / 255, 211 / 255, 153 / 255, 0.55) if is_active else THEME["border"]
        icon_rgba = (52 / 255, 211 / 255, 153 / 255, 1.0) if is_active else THEME["gold"]

        with self.canvas.before:
            self._bg_color = Color(*self._bg_rgba)
            self._bg_rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
            self._bd_color = Color(*border_rgba)
            self._bd_line = Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(14)), width=1.2)
        self.bind(pos=self._redraw, size=self._redraw, state=self._on_state)

        icon_w = vector_icon_cls(kind="wifi", color=icon_rgba, icon_size_dp=22, pos_hint={"center_y": 0.5})
        self.add_widget(icon_w)

        info_col = BoxLayout(orientation="vertical", spacing=dp(2))
        ssid_lbl = Label(
            text=network.ssid,
            font_name=font_display,
            color=THEME["text"],
            font_size="15.5sp",
            bold=True,
            halign="left",
            valign="middle",
            shorten=True,
            shorten_from="right",
        )
        ssid_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))

        meta_parts: List[str] = []
        if is_active:
            meta_parts.append("Connected")
        if network.saved and not is_active:
            meta_parts.append("Saved")
        meta_parts.append("Secured" if network.security else "Open")
        meta_parts.append(f"{network.signal}%")
        meta_lbl = Label(
            text=" · ".join(meta_parts),
            font_name=font_body,
            color=(52 / 255, 211 / 255, 153 / 255, 1.0) if is_active else THEME["muted"],
            font_size="11.5sp",
            bold=is_active,
            halign="left",
            valign="middle",
            shorten=True,
            shorten_from="right",
        )
        meta_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))

        info_col.add_widget(ssid_lbl)
        info_col.add_widget(meta_lbl)
        self.add_widget(info_col)

        action_text = "Connected" if is_active else ("Reconnect" if network.saved else "Connect")
        action_color = (52 / 255, 211 / 255, 153 / 255, 1.0) if is_active else THEME["accent"]
        act_lbl = Label(
            text=action_text,
            font_name=font_body_heavy,
            color=action_color,
            font_size="12.5sp",
            bold=True,
            halign="right",
            valign="middle",
            size_hint_x=None,
            width=dp(82),
        )
        act_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.add_widget(act_lbl)

    def _on_state(self, *_args) -> None:
        r, g, b, a = self._bg_rgba
        if self.state == "down":
            self._bg_color.rgba = (min(1.0, r + 0.08), min(1.0, g + 0.08), min(1.0, b + 0.10), a)
        else:
            self._bg_color.rgba = (r, g, b, a)

    def _redraw(self, *_args) -> None:
        self._bg_rect.pos = self.pos
        self._bg_rect.size = self.size
        self._bd_line.rounded_rectangle = (self.x, self.y, self.width, self.height, dp(14))

    def on_release(self) -> None:
        self._on_select(self.network)


class WifiModal(ModalView):
    """Touch-friendly Wi-Fi network selector + built-in Starlight touch keyboard."""

    def __init__(
        self,
        initial_status: Optional[WifiStatus],
        vector_icon_cls,
        rounded_btn_cls,
        font_display: str,
        font_body: str,
        font_body_heavy: str,
        font_mono: str,
        on_status_updated: Callable[[WifiStatus], None],
        **kwargs,
    ) -> None:
        super().__init__(
            size_hint=(0.92, 0.92) if Window.width >= Window.height else (0.94, 0.78),
            auto_dismiss=True,
            background_color=(0, 0, 0, 0.80),
            **kwargs,
        )
        self.VectorIcon = vector_icon_cls
        self.RoundedButton = rounded_btn_cls
        self.font_display = font_display
        self.font_body = font_body
        self.font_body_heavy = font_body_heavy
        self.font_mono = font_mono
        self.on_status_updated = on_status_updated

        self._status: Optional[WifiStatus] = initial_status
        self._networks: List[WifiNetwork] = []
        self._scanning = False
        self._connecting = False
        self._closed = False

        # Password entry state
        self._selected_network: Optional[WifiNetwork] = None
        self._password_buf = ""
        self._show_password = False
        self._kb_layer = "alpha"  # alpha | shift | symbols | symbols2

        self.root_card = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(8))
        with self.root_card.canvas.before:
            Color(*THEME["surface"])
            self._card_bg = RoundedRectangle(pos=self.root_card.pos, size=self.root_card.size, radius=[dp(22)])
            Color(*THEME["border"])
            self._card_bd = Line(
                rounded_rectangle=(self.root_card.x, self.root_card.y, self.root_card.width, self.root_card.height, dp(22)),
                width=1.4,
            )
        self.root_card.bind(pos=self._sync_card, size=self._sync_card)
        self.add_widget(self.root_card)

        self.bind(on_dismiss=self._handle_dismiss)
        Window.bind(size=self._sync_modal_size)
        self._build_list_view()
        self._refresh_all(rescan=True)

    def _sync_modal_size(self, *_args) -> None:
        if not self._closed:
            self.size_hint = (0.92, 0.92) if Window.width >= Window.height else (0.94, 0.78)

    def _handle_dismiss(self, *_args) -> None:
        self._closed = True
        Window.unbind(size=self._sync_modal_size)

    def _sync_card(self, inst, _val) -> None:
        self._card_bg.pos = inst.pos
        self._card_bg.size = inst.size
        self._card_bd.rounded_rectangle = (inst.x, inst.y, inst.width, inst.height, dp(22))

    def _status_summary_text(self) -> str:
        st = self._status
        if st and st.connected and st.ssid:
            return f"Connected to {st.ssid} · Parent Portal: {st.parent_url}"
        if st and not st.available:
            return "No Wi-Fi adapter detected on this host"
        return "Not connected · Choose an available Wi-Fi network below"

    # ── View 1: Network List ──────────────────────────────────────────────
    def _build_list_view(self, status_msg: Optional[str] = None, is_error: bool = False) -> None:
        self.root_card.clear_widgets()

        header = BoxLayout(orientation="horizontal", spacing=dp(8), size_hint_y=None, height=dp(44))
        title_box = BoxLayout(orientation="vertical", spacing=dp(1))
        title_lbl = Label(
            text="Wi-Fi Networks",
            font_name=self.font_display,
            color=THEME["text"],
            font_size="19sp",
            bold=True,
            halign="left",
            valign="middle",
        )
        title_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))

        self.status_lbl = Label(
            text=status_msg or self._status_summary_text(),
            font_name=self.font_body,
            color=(248 / 255, 113 / 255, 113 / 255, 1.0)
            if is_error
            else ((52 / 255, 211 / 255, 153 / 255, 1.0) if (self._status and self._status.connected) else THEME["muted"]),
            font_size="11.5sp",
            bold=is_error or bool(self._status and self._status.connected),
            halign="left",
            valign="middle",
            shorten=True,
            shorten_from="right",
        )
        self.status_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        title_box.add_widget(title_lbl)
        title_box.add_widget(self.status_lbl)
        header.add_widget(title_box)

        self.refresh_btn = self.RoundedButton(
            text="Scan" if not self._scanning else "Scanning...",
            bg_color=THEME["surface_alt"],
            text_color=THEME["text"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=12,
            font_name=self.font_body_heavy,
            font_size="13sp",
            size_hint=(None, None),
            size=(dp(88), dp(42)),
            pos_hint={"center_y": 0.5},
        )
        self.refresh_btn.disabled = self._scanning or self._connecting
        self.refresh_btn.bind(on_release=lambda *_a: self._refresh_all(rescan=True))
        header.add_widget(self.refresh_btn)

        close_btn = self.RoundedButton(
            icon="close",
            icon_size_dp=18,
            bg_color=THEME["surface_alt"],
            text_color=THEME["text"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=12,
            size_hint=(None, None),
            size=(dp(42), dp(42)),
            pos_hint={"center_y": 0.5},
        )
        close_btn.bind(on_release=lambda *_a: self.dismiss())
        header.add_widget(close_btn)
        self.root_card.add_widget(header)

        scroll = ScrollView(do_scroll_x=False, do_scroll_y=True, bar_width=dp(4))
        self.list_box = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None, padding=[0, dp(2), 0, dp(4)])
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        scroll.add_widget(self.list_box)
        self.root_card.add_widget(scroll)

        self._populate_list()

    def _populate_list(self, error_text: Optional[str] = None) -> None:
        if not hasattr(self, "list_box"):
            return
        self.list_box.clear_widgets()

        if self._scanning and not self._networks:
            lbl = Label(
                text="Scanning nearby Wi-Fi networks...",
                font_name=self.font_body,
                color=THEME["muted"],
                font_size="14sp",
                halign="center",
                size_hint_y=None,
                height=dp(72),
            )
            lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
            self.list_box.add_widget(lbl)
            return

        if error_text and not self._networks:
            lbl = Label(
                text=error_text,
                font_name=self.font_body,
                color=THEME["muted"],
                font_size="13.5sp",
                halign="center",
                size_hint_y=None,
                height=dp(80),
            )
            lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
            self.list_box.add_widget(lbl)
            return

        if not self._networks:
            lbl = Label(
                text="No Wi-Fi networks found. Tap Scan to try again.",
                font_name=self.font_body,
                color=THEME["muted"],
                font_size="13.5sp",
                halign="center",
                size_hint_y=None,
                height=dp(72),
            )
            lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
            self.list_box.add_widget(lbl)
            return

        for net in self._networks:
            row = WifiNetworkRow(
                network=net,
                vector_icon_cls=self.VectorIcon,
                font_display=self.font_display,
                font_body=self.font_body,
                font_body_heavy=self.font_body_heavy,
                on_select=self._handle_select_network,
            )
            self.list_box.add_widget(row)

    def _refresh_all(self, rescan: bool = True) -> None:
        if self._scanning:
            return
        self._scanning = True
        if hasattr(self, "refresh_btn"):
            self.refresh_btn.text = "Scanning..."
            self.refresh_btn.disabled = True
        if not self._networks:
            self._populate_list()

        def _worker() -> None:
            st = get_wifi_status()
            avail, nets, err = scan_wifi_networks(rescan=rescan)

            def _apply(_dt: float) -> None:
                if self._closed:
                    return
                self._scanning = False
                self._status = st
                self._networks = nets
                self.on_status_updated(st)
                if self._selected_network is None:
                    self._build_list_view(status_msg=err if (err and not nets) else None, is_error=bool(err and not nets))

            Clock.schedule_once(_apply, 0)

        threading.Thread(target=_worker, daemon=True).start()

    def _handle_select_network(self, network: WifiNetwork) -> None:
        if self._connecting:
            return
        # If open network or saved profile, connect directly first; if auth fails, prompt password
        if not network.security or network.saved:
            self._connect_to(network, password="")
        else:
            self._open_password_view(network)

    def _connect_to(self, network: WifiNetwork, password: str) -> None:
        if self._connecting:
            return
        self._connecting = True
        if self._selected_network is not None:
            self._set_pw_feedback(f"Connecting to {network.ssid}...", is_error=False)
        else:
            self._build_list_view(status_msg=f"Connecting to {network.ssid}...", is_error=False)

        def _worker() -> None:
            ok, msg, new_status = connect_wifi(network.ssid, password)
            _, nets, _ = scan_wifi_networks(rescan=False)

            def _apply(_dt: float) -> None:
                if self._closed:
                    return
                self._connecting = False
                self._status = new_status
                if nets:
                    self._networks = nets
                self.on_status_updated(new_status)

                if ok:
                    self._selected_network = None
                    self._password_buf = ""
                    self._build_list_view(
                        status_msg=f"Connected to {new_status.ssid or network.ssid} · {new_status.parent_url}",
                        is_error=False,
                    )
                elif msg == "PASSWORD_REQUIRED":
                    self._open_password_view(network, error_msg="Enter Wi-Fi password to connect.")
                elif self._selected_network is not None:
                    self._set_pw_feedback(msg, is_error=True)
                else:
                    self._build_list_view(status_msg=msg, is_error=True)

            Clock.schedule_once(_apply, 0)

        threading.Thread(target=_worker, daemon=True).start()

    # ── View 2: Password Entry + Starlight Touch Keyboard ─────────────────
    def _open_password_view(self, network: WifiNetwork, error_msg: str = "") -> None:
        self._selected_network = network
        self._password_buf = ""
        self._show_password = False
        self._kb_layer = "alpha"
        self._render_password_view(error_msg=error_msg)

    def _render_password_view(self, error_msg: str = "") -> None:
        self.root_card.clear_widgets()
        net = self._selected_network
        if net is None:
            self._build_list_view()
            return

        top = BoxLayout(orientation="horizontal", spacing=dp(8), size_hint_y=None, height=dp(40))
        back_btn = self.RoundedButton(
            icon="back",
            icon_size_dp=16,
            text="Back",
            bg_color=THEME["surface_alt"],
            text_color=THEME["text"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=12,
            font_name=self.font_body_heavy,
            font_size="13sp",
            size_hint=(None, None),
            size=(dp(82), dp(38)),
            pos_hint={"center_y": 0.5},
        )
        back_btn.bind(on_release=lambda *_a: self._exit_password_view())
        top.add_widget(back_btn)

        title_lbl = Label(
            text=f"Join {net.ssid}",
            font_name=self.font_display,
            color=THEME["text"],
            font_size="17sp",
            bold=True,
            halign="left",
            valign="middle",
            shorten=True,
            shorten_from="right",
        )
        title_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        top.add_widget(title_lbl)

        close_btn = self.RoundedButton(
            icon="close",
            icon_size_dp=18,
            bg_color=THEME["surface_alt"],
            text_color=THEME["text"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=12,
            size_hint=(None, None),
            size=(dp(38), dp(38)),
            pos_hint={"center_y": 0.5},
        )
        close_btn.bind(on_release=lambda *_a: self.dismiss())
        top.add_widget(close_btn)
        self.root_card.add_widget(top)

        # Password display row
        pw_row = BoxLayout(orientation="horizontal", spacing=dp(8), size_hint_y=None, height=dp(42))
        pw_box = BoxLayout(orientation="horizontal", padding=[dp(12), 0])
        with pw_box.canvas.before:
            Color(*THEME["bg"])
            pw_bg = RoundedRectangle(pos=pw_box.pos, size=pw_box.size, radius=[dp(12)])
            Color(*THEME["border"])
            pw_bd = Line(rounded_rectangle=(pw_box.x, pw_box.y, pw_box.width, pw_box.height, dp(12)), width=1.2)
        pw_box.bind(
            pos=lambda i, v: (setattr(pw_bg, "pos", v), setattr(pw_bd, "rounded_rectangle", (i.x, i.y, i.width, i.height, dp(12)))),
            size=lambda i, v: (setattr(pw_bg, "size", v), setattr(pw_bd, "rounded_rectangle", (i.x, i.y, i.width, i.height, dp(12)))),
        )

        self.pw_display_lbl = Label(
            text="",
            font_name=self.font_mono,
            color=THEME["text"],
            font_size="14.5sp",
            halign="left",
            valign="middle",
            shorten=True,
            shorten_from="left",
        )
        self.pw_display_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        pw_box.add_widget(self.pw_display_lbl)
        pw_row.add_widget(pw_box)

        self.show_btn = self.RoundedButton(
            text="Show" if not self._show_password else "Hide",
            bg_color=THEME["surface_alt"],
            text_color=THEME["text"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=12,
            font_name=self.font_body_heavy,
            font_size="12.5sp",
            size_hint=(None, None),
            size=(dp(66), dp(42)),
        )
        self.show_btn.bind(on_release=lambda *_a: self._toggle_show_password())
        pw_row.add_widget(self.show_btn)

        clear_btn = self.RoundedButton(
            text="Clear",
            bg_color=THEME["surface_alt"],
            text_color=THEME["muted"],
            border_color=THEME["border"],
            lip_color=THEME["lip"],
            radius_dp=12,
            font_name=self.font_body_heavy,
            font_size="12.5sp",
            size_hint=(None, None),
            size=(dp(64), dp(42)),
        )
        clear_btn.bind(on_release=lambda *_a: self._clear_password())
        pw_row.add_widget(clear_btn)
        self.root_card.add_widget(pw_row)

        self.pw_feedback_lbl = Label(
            text=error_msg or "Tap keys below to enter password",
            font_name=self.font_body,
            color=(248 / 255, 113 / 255, 113 / 255, 1.0) if error_msg else THEME["muted"],
            font_size="11.5sp",
            bold=bool(error_msg),
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(18),
        )
        self.pw_feedback_lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.root_card.add_widget(self.pw_feedback_lbl)

        self.kb_container = BoxLayout(orientation="vertical", spacing=dp(4))
        self.root_card.add_widget(self.kb_container)

        self._sync_password_display()
        self._render_keyboard()

    def _exit_password_view(self) -> None:
        if self._connecting:
            return
        self._selected_network = None
        self._password_buf = ""
        self._build_list_view()

    def _toggle_show_password(self) -> None:
        self._show_password = not self._show_password
        if hasattr(self, "show_btn"):
            self.show_btn.text = "Hide" if self._show_password else "Show"
        self._sync_password_display()

    def _clear_password(self) -> None:
        self._password_buf = ""
        self._sync_password_display()

    def _sync_password_display(self) -> None:
        if not hasattr(self, "pw_display_lbl"):
            return
        if not self._password_buf:
            self.pw_display_lbl.text = "Password..."
            self.pw_display_lbl.color = THEME["muted"]
        elif self._show_password:
            self.pw_display_lbl.text = self._password_buf
            self.pw_display_lbl.color = THEME["text"]
        else:
            self.pw_display_lbl.text = "*" * len(self._password_buf)
            self.pw_display_lbl.color = THEME["text"]

    def _set_pw_feedback(self, msg: str, is_error: bool) -> None:
        if hasattr(self, "pw_feedback_lbl"):
            self.pw_feedback_lbl.text = msg
            self.pw_feedback_lbl.color = (248 / 255, 113 / 255, 113 / 255, 1.0) if is_error else THEME["gold"]
            self.pw_feedback_lbl.bold = True

    def _on_key(self, key_id: str) -> None:
        if self._connecting:
            return
        if key_id == "BACKSPACE":
            self._password_buf = self._password_buf[:-1]
            self._sync_password_display()
            return
        if key_id == "SHIFT":
            self._kb_layer = "alpha" if self._kb_layer == "shift" else "shift"
            self._render_keyboard()
            return
        if key_id == "NUM":
            self._kb_layer = "symbols" if self._kb_layer in ("alpha", "shift") else "alpha"
            self._render_keyboard()
            return
        if key_id == "SYM2":
            self._kb_layer = "symbols2" if self._kb_layer == "symbols" else "symbols"
            self._render_keyboard()
            return
        if key_id == "CONNECT":
            if self._selected_network is not None:
                self._connect_to(self._selected_network, self._password_buf)
            return
        if key_id == "SPACE":
            self._password_buf += " "
        else:
            self._password_buf += key_id
            if self._kb_layer == "shift":
                self._kb_layer = "alpha"
                self._render_keyboard()
        self._sync_password_display()

    def _render_keyboard(self) -> None:
        if not hasattr(self, "kb_container"):
            return
        self.kb_container.clear_widgets()

        if self._kb_layer in ("alpha", "shift"):
            upper = self._kb_layer == "shift"
            r1 = list("QWERTYUIOP" if upper else "qwertyuiop")
            r2 = list("ASDFGHJKL" if upper else "asdfghjkl")
            r3 = list("ZXCVBNM" if upper else "zxcvbnm")

            row1 = BoxLayout(orientation="horizontal", spacing=dp(4))
            for ch in r1:
                row1.add_widget(KeyButton(ch, self.font_body_heavy, self._on_key))

            row2 = BoxLayout(orientation="horizontal", spacing=dp(4), padding=[dp(14), 0])
            for ch in r2:
                row2.add_widget(KeyButton(ch, self.font_body_heavy, self._on_key))

            row3 = BoxLayout(orientation="horizontal", spacing=dp(4))
            row3.add_widget(
                KeyButton(
                    "abc" if upper else "ABC",
                    self.font_body_heavy,
                    self._on_key,
                    key_id="SHIFT",
                    bg_color=THEME["accent_dim"] if upper else THEME["surface_alt"],
                    text_color=THEME["gold"] if upper else THEME["text"],
                    font_size="12sp",
                    size_hint_x=1.45,
                )
            )
            for ch in r3:
                row3.add_widget(KeyButton(ch, self.font_body_heavy, self._on_key))
            row3.add_widget(
                KeyButton(
                    "Del",
                    self.font_body_heavy,
                    self._on_key,
                    key_id="BACKSPACE",
                    font_size="12.5sp",
                    size_hint_x=1.45,
                )
            )

            row4 = BoxLayout(orientation="horizontal", spacing=dp(4))
            row4.add_widget(KeyButton("123", self.font_body_heavy, self._on_key, key_id="NUM", font_size="12.5sp", size_hint_x=1.4))
            row4.add_widget(KeyButton("@", self.font_body_heavy, self._on_key, size_hint_x=1.0))
            row4.add_widget(KeyButton(".", self.font_body_heavy, self._on_key, size_hint_x=1.0))
            row4.add_widget(KeyButton("Space", self.font_body_heavy, self._on_key, key_id="SPACE", font_size="12.5sp", size_hint_x=3.2))
            row4.add_widget(KeyButton("-", self.font_body_heavy, self._on_key, size_hint_x=1.0))
            row4.add_widget(KeyButton("_", self.font_body_heavy, self._on_key, size_hint_x=1.0))
            row4.add_widget(
                KeyButton(
                    "Connect",
                    self.font_display,
                    self._on_key,
                    key_id="CONNECT",
                    bg_color=THEME["accent"],
                    text_color=THEME["accent_text"],
                    border_color=THEME["accent_lip"],
                    font_size="13.5sp",
                    size_hint_x=2.2,
                )
            )
            for row in (row1, row2, row3, row4):
                self.kb_container.add_widget(row)
        else:
            sym2 = self._kb_layer == "symbols2"
            r1 = list("1234567890")
            r2 = list("~`|\\{}[]<>" if sym2 else "!@#$%^&*()")
            r3 = list("+=:;'\"/?" if sym2 else "-_=+/:;'\"")

            row1 = BoxLayout(orientation="horizontal", spacing=dp(4))
            for ch in r1:
                row1.add_widget(KeyButton(ch, self.font_mono, self._on_key))

            row2 = BoxLayout(orientation="horizontal", spacing=dp(4))
            for ch in r2:
                row2.add_widget(KeyButton(ch, self.font_mono, self._on_key))

            row3 = BoxLayout(orientation="horizontal", spacing=dp(4))
            row3.add_widget(
                KeyButton(
                    "1/2" if not sym2 else "2/2",
                    self.font_body_heavy,
                    self._on_key,
                    key_id="SYM2",
                    font_size="12sp",
                    size_hint_x=1.3,
                )
            )
            for ch in r3:
                row3.add_widget(KeyButton(ch, self.font_mono, self._on_key))
            row3.add_widget(
                KeyButton(
                    "Del",
                    self.font_body_heavy,
                    self._on_key,
                    key_id="BACKSPACE",
                    font_size="12.5sp",
                    size_hint_x=1.4,
                )
            )

            row4 = BoxLayout(orientation="horizontal", spacing=dp(4))
            row4.add_widget(KeyButton("ABC", self.font_body_heavy, self._on_key, key_id="NUM", font_size="12.5sp", size_hint_x=1.4))
            for ch in (",", ".", "?", "!"):
                row4.add_widget(KeyButton(ch, self.font_mono, self._on_key, size_hint_x=0.95))
            row4.add_widget(KeyButton("Space", self.font_body_heavy, self._on_key, key_id="SPACE", font_size="12.5sp", size_hint_x=2.6))
            row4.add_widget(
                KeyButton(
                    "Connect",
                    self.font_display,
                    self._on_key,
                    key_id="CONNECT",
                    bg_color=THEME["accent"],
                    text_color=THEME["accent_text"],
                    border_color=THEME["accent_lip"],
                    font_size="13.5sp",
                    size_hint_x=2.2,
                )
            )
            for row in (row1, row2, row3, row4):
                self.kb_container.add_widget(row)
