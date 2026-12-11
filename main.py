#!/usr/bin/env python3
"""
NoteComplete Companion — KivyMD Android Control Panel.

Implements all 7 screens from the Companion GUI plan:
  1. Dashboard    — Service status, active sessions, connected devices, quick addresses
  2. Providers    — Claude Code, Codex CLI, OpenCode, Gemini CLI, R, Euro-Office
  3. History      — Filterable execution history, logs, delete
  4. Environment  — Linux userspace, tool versions, storage, bootstrap
  5. Terminal     — Interactive Linux shell inside Companion workspace
  6. Devices      — 6-digit pairing code, paired devices, Bluetooth discovery descriptor
  7. Settings     — Host/port, Bluetooth, Euro-Office URL, Check for updates + APK download
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

from backend.server import CompanionRuntime, CompanionServer, default_home
from updater import check_for_updates
from version import APP_NAME, APP_VERSION, DEFAULT_BIND, DEFAULT_PORT, GITHUB_REPO

KIVYMD_ERROR = ""
try:
    from kivy.base import ExceptionHandler, ExceptionManager
    from kivy.clock import Clock
    from kivy.lang import Builder
    from kivy.metrics import dp
    from kivymd.app import MDApp
    from kivymd.uix.boxlayout import MDBoxLayout
    from kivymd.uix.button import MDButton, MDButtonIcon, MDButtonText
    from kivymd.uix.card import MDCard
    from kivymd.uix.label import MDLabel
    from kivymd.uix.list import (
        MDListItem,
        MDListItemHeadlineText,
        MDListItemLeadingIcon,
        MDListItemSupportingText,
    )

    HAS_KIVYMD = True
except Exception:
    HAS_KIVYMD = False
    KIVYMD_ERROR = traceback.format_exc()


KV = """
MDBoxLayout:
    orientation: "vertical"
    md_bg_color: (0.075, 0.082, 0.102, 1) if app.dark_mode else (0.965, 0.973, 0.988, 1)

    MDTopAppBar:
        type: "small"
        theme_bg_color: "Custom"
        md_bg_color: 0.031, 0.482, 1.0, 1

        MDTopAppBarTitle:
            text: app.title
            theme_text_color: "Custom"
            text_color: 1, 1, 1, 1

    MDScreenManager:
        id: sm

        MDScreen:
            name: "dashboard"
            MDScrollView:
                MDBoxLayout:
                    orientation: "vertical"
                    padding: dp(14)
                    spacing: dp(12)
                    adaptive_height: True

                    MDCard:
                        style: "elevated"
                        padding: dp(14)
                        radius: [dp(14)]
                        adaptive_height: True
                        MDBoxLayout:
                            orientation: "vertical"
                            spacing: dp(6)
                            adaptive_height: True
                            MDLabel:
                                text: "Companion Service"
                                bold: True
                                adaptive_height: True
                            MDLabel:
                                id: dash_status
                                text: "Starting service..."
                                adaptive_height: True
                            MDLabel:
                                id: dash_addresses
                                text: ""
                                theme_text_color: "Secondary"
                                adaptive_height: True
                            MDBoxLayout:
                                spacing: dp(8)
                                adaptive_height: True
                                MDButton:
                                    id: dash_toggle_btn
                                    style: "filled"
                                    on_release: app.toggle_service()
                                    MDButtonIcon:
                                        id: dash_toggle_ico
                                        icon: "stop-circle-outline"
                                    MDButtonText:
                                        id: dash_toggle_txt
                                        text: "Stop Service"
                                MDButton:
                                    id: dash_refresh_btn
                                    style: "tonal"
                                    on_release: app.refresh_all()
                                    MDButtonIcon:
                                        icon: "refresh"
                                    MDButtonText:
                                        text: "Refresh"
                            MDBoxLayout:
                                spacing: dp(8)
                                adaptive_height: True
                                MDButton:
                                    id: dash_autoplay_btn
                                    style: "tonal"
                                    on_release: app.toggle_autoplay()
                                    MDButtonIcon:
                                        icon: "play-speed"
                                    MDButtonText:
                                        id: dash_autoplay_txt
                                        text: "Autoplay: ON"

                    MDCard:
                        style: "elevated"
                        padding: dp(14)
                        radius: [dp(14)]
                        adaptive_height: True
                        MDBoxLayout:
                            orientation: "vertical"
                            spacing: dp(4)
                            adaptive_height: True
                            MDLabel:
                                text: "Capabilities & Bridge"
                                bold: True
                                adaptive_height: True
                            MDLabel:
                                id: dash_caps
                                text: "Loading capabilities..."
                                adaptive_height: True

        MDScreen:
            name: "providers"
            MDScrollView:
                MDBoxLayout:
                    orientation: "vertical"
                    padding: dp(14)
                    spacing: dp(10)
                    adaptive_height: True
                    MDLabel:
                        id: providers_status_lbl
                        text: "Tap Play on any harness to auto-install and sign in."
                        theme_text_color: "Secondary"
                        adaptive_height: True
                    MDBoxLayout:
                        id: providers_box
                        orientation: "vertical"
                        spacing: dp(10)
                        adaptive_height: True

        MDScreen:
            name: "history"
            MDScrollView:
                MDBoxLayout:
                    id: history_box
                    orientation: "vertical"
                    padding: dp(14)
                    spacing: dp(10)
                    adaptive_height: True

        MDScreen:
            name: "environment"
            MDScrollView:
                MDBoxLayout:
                    orientation: "vertical"
                    padding: dp(14)
                    spacing: dp(12)
                    adaptive_height: True
                    MDCard:
                        style: "elevated"
                        padding: dp(14)
                        radius: [dp(14)]
                        adaptive_height: True
                        MDBoxLayout:
                            orientation: "vertical"
                            spacing: dp(6)
                            adaptive_height: True
                            MDLabel:
                                text: "Linux Userspace"
                                bold: True
                                adaptive_height: True
                            MDLabel:
                                id: env_details
                                text: "Detecting..."
                                adaptive_height: True
                            MDButton:
                                style: "tonal"
                                on_release: app.run_bootstrap()
                                MDButtonText:
                                    text: "Run Linux Bootstrap"

        MDScreen:
            name: "terminal"
            MDBoxLayout:
                orientation: "vertical"
                padding: dp(12)
                spacing: dp(8)
                MDScrollView:
                    MDLabel:
                        id: term_output
                        text: "NoteComplete Companion Shell ready.\\n"
                        adaptive_height: True
                        size_hint_y: None
                MDBoxLayout:
                    spacing: dp(8)
                    adaptive_height: True
                    MDTextField:
                        id: term_input
                        multiline: False
                        on_text_validate: app.exec_terminal()
                        MDTextFieldHintText:
                            text: "Enter shell command (e.g. uname -a)"
                    MDButton:
                        style: "filled"
                        on_release: app.exec_terminal()
                        MDButtonText:
                            text: "Run"

        MDScreen:
            name: "devices"
            MDScrollView:
                MDBoxLayout:
                    orientation: "vertical"
                    padding: dp(14)
                    spacing: dp(12)
                    adaptive_height: True
                    MDCard:
                        style: "elevated"
                        padding: dp(14)
                        radius: [dp(14)]
                        adaptive_height: True
                        MDBoxLayout:
                            orientation: "vertical"
                            spacing: dp(8)
                            adaptive_height: True
                            MDLabel:
                                text: "Pair iPad, Android or Desktop"
                                bold: True
                                adaptive_height: True
                            MDLabel:
                                id: pair_code_lbl
                                text: "Tap Generate Code to pair a device."
                                adaptive_height: True
                            MDBoxLayout:
                                spacing: dp(8)
                                adaptive_height: True
                                MDButton:
                                    style: "filled"
                                    on_release: app.generate_pair_code()
                                    MDButtonText:
                                        text: "Generate 6-Digit Code"
                                MDButton:
                                    style: "tonal"
                                    on_release: app.show_bt_descriptor()
                                    MDButtonText:
                                        text: "Bluetooth Payload"
                    MDBoxLayout:
                        id: devices_box
                        orientation: "vertical"
                        spacing: dp(8)
                        adaptive_height: True

        MDScreen:
            name: "settings"
            MDScrollView:
                MDBoxLayout:
                    orientation: "vertical"
                    padding: dp(14)
                    spacing: dp(12)
                    adaptive_height: True
                    MDCard:
                        style: "elevated"
                        padding: dp(14)
                        radius: [dp(14)]
                        adaptive_height: True
                        MDBoxLayout:
                            orientation: "vertical"
                            spacing: dp(8)
                            adaptive_height: True
                            MDLabel:
                                text: "Updates & Version"
                                bold: True
                                adaptive_height: True
                            MDLabel:
                                id: update_status_lbl
                                text: f"Installed version: v{app.app_version}"
                                adaptive_height: True
                            MDBoxLayout:
                                spacing: dp(8)
                                adaptive_height: True
                                MDButton:
                                    style: "filled"
                                    on_release: app.check_updates()
                                    MDButtonIcon:
                                        icon: "update"
                                    MDButtonText:
                                        text: "Check for Updates"
                                MDButton:
                                    id: download_apk_btn
                                    style: "tonal"
                                    disabled: True
                                    on_release: app.open_update_url()
                                    MDButtonIcon:
                                        icon: "download"
                                    MDButtonText:
                                        text: "Download APK"

                    MDCard:
                        style: "elevated"
                        padding: dp(14)
                        radius: [dp(14)]
                        adaptive_height: True
                        MDBoxLayout:
                            orientation: "vertical"
                            spacing: dp(8)
                            adaptive_height: True
                            MDLabel:
                                text: "Euro-Office & Network"
                                bold: True
                                adaptive_height: True
                            MDTextField:
                                id: office_url_input
                                multiline: False
                                MDTextFieldHintText:
                                    text: "Euro-Office Document Server URL (optional)"
                            MDButton:
                                style: "tonal"
                                on_release: app.save_settings()
                                MDButtonText:
                                    text: "Save Settings"

                    MDCard:
                        style: "elevated"
                        padding: dp(14)
                        radius: [dp(14)]
                        adaptive_height: True
                        MDBoxLayout:
                            orientation: "vertical"
                            spacing: dp(8)
                            adaptive_height: True
                            MDLabel:
                                text: "Appearance & Autoplay"
                                bold: True
                                adaptive_height: True
                            MDBoxLayout:
                                spacing: dp(8)
                                adaptive_height: True
                                MDButton:
                                    style: "filled"
                                    on_release: app.toggle_theme()
                                    MDButtonIcon:
                                        icon: "theme-light-dark"
                                    MDButtonText:
                                        id: theme_toggle_txt
                                        text: "Theme: Dark"
                                MDButton:
                                    style: "tonal"
                                    on_release: app.toggle_autoplay()
                                    MDButtonIcon:
                                        icon: "play-speed"
                                    MDButtonText:
                                        id: settings_autoplay_txt
                                        text: "Auto-start: ON"
                            MDBoxLayout:
                                spacing: dp(8)
                                adaptive_height: True
                                MDButton:
                                    style: "tonal"
                                    on_release: app.toggle_autoboot()
                                    MDButtonIcon:
                                        icon: "power"
                                    MDButtonText:
                                        id: settings_autoboot_txt
                                        text: "On Boot: ON"

    MDBoxLayout:
        size_hint_y: None
        height: dp(54)
        md_bg_color: (0.105, 0.114, 0.141, 1) if app.dark_mode else (1, 1, 1, 1)
        MDScrollView:
            do_scroll_x: True
            do_scroll_y: False
            size_hint: 1, 1
            MDBoxLayout:
                adaptive_width: True
                size_hint_y: 1
                padding: [dp(4), dp(4)]
                spacing: dp(2)
                MDButton:
                    id: nav_dashboard_btn
                    style: "text"
                    on_release: app.switch_tab("dashboard")
                    MDButtonIcon:
                        icon: "view-dashboard"
                    MDButtonText:
                        text: "Home"
                MDButton:
                    id: nav_providers_btn
                    style: "text"
                    on_release: app.switch_tab("providers")
                    MDButtonIcon:
                        icon: "robot-outline"
                    MDButtonText:
                        text: "Agents"
                MDButton:
                    id: nav_history_btn
                    style: "text"
                    on_release: app.switch_tab("history")
                    MDButtonIcon:
                        icon: "history"
                    MDButtonText:
                        text: "History"
                MDButton:
                    id: nav_environment_btn
                    style: "text"
                    on_release: app.switch_tab("environment")
                    MDButtonIcon:
                        icon: "linux"
                    MDButtonText:
                        text: "Linux"
                MDButton:
                    id: nav_terminal_btn
                    style: "text"
                    on_release: app.switch_tab("terminal")
                    MDButtonIcon:
                        icon: "console"
                    MDButtonText:
                        text: "Term"
                MDButton:
                    id: nav_devices_btn
                    style: "text"
                    on_release: app.switch_tab("devices")
                    MDButtonIcon:
                        icon: "bluetooth-connect"
                    MDButtonText:
                        text: "Devices"
                MDButton:
                    id: nav_settings_btn
                    style: "text"
                    on_release: app.switch_tab("settings")
                    MDButtonIcon:
                        icon: "cog"
                    MDButtonText:
                        text: "Settings"
"""


def _java_service():
    from jnius import autoclass  # type: ignore

    activity = autoclass("org.kivy.android.PythonActivity").mActivity
    service = autoclass("org.notecomplete.notecompletecompanion.ServiceCompanion")
    return activity, service


def _start_android_service() -> bool:
    """Start the sticky Android service so the bridge keeps running without the GUI."""
    try:
        activity, service = _java_service()
        service.start(activity, "")
        return True
    except Exception:
        return False


def _stop_android_service() -> bool:
    try:
        activity, service = _java_service()
        service.stop(activity)
        return True
    except Exception:
        return False


def _port_open(port: int = DEFAULT_PORT, timeout: float = 0.25) -> bool:
    import socket

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def _stop_localhost_service(port: int = DEFAULT_PORT, timeout: float = 0.4) -> None:
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{int(port)}/service/stop",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout):
            pass
    except Exception:
        pass


def _write_crash_log(text: str) -> str:
    try:
        path = default_home() / "companion-crash.log"
        path.write_text(text, encoding="utf-8")
        return str(path)
    except Exception:
        return ""



def _disable_ripples(widget: Any) -> None:
    """Turn off KivyMD ripple on a widget subtree.

    RippleBehavior renders its effect through an FBO; on Galaxy S25 the
    Adreno driver segfaults in glDrawElements drawing that FBO on every
    touch-down (logcat: SIGSEGV libGLESv2_adreno <- kivy vbo/fbo). No
    ripple, no FBO draw, no crash -- buttons still show pressed state
    via their own background."""
    for prop in ("circular_ripple_behavior", "rectangular_ripple_behavior", "m3_ripple_behavior"):
        if hasattr(widget, prop):
            try:
                setattr(widget, prop, False)
            except Exception:
                pass
    for child in getattr(widget, "children", []) or []:
        _disable_ripples(child)

def _write_error_log(action: str, tb_text: str) -> None:
    try:
        path = default_home() / "companion-error.log"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"\n--- {action} ---\n{tb_text}\n")
    except Exception:
        pass


def _guarded(fn):
    """Wrap a UI callback so unexpected exceptions are logged and shown instead of crashing."""

    def wrapper(self, *args: Any, **kwargs: Any):
        try:
            return fn(self, *args, **kwargs)
        except Exception as exc:
            _write_error_log(fn.__name__, traceback.format_exc())
            try:
                if getattr(self, "root", None) and "dash_status" in self.root.ids:
                    self.root.ids.dash_status.text = f"Error in {fn.__name__}: {exc}"
            except Exception:
                pass
            return None

    wrapper.__name__ = fn.__name__
    return wrapper


def _run_fallback(error_text: str) -> None:
    """Plain-Kivy screen (no KivyMD) that shows the error instead of closing silently."""
    log_path = _write_crash_log(error_text)
    if not _port_open(DEFAULT_PORT):
        def _start_fallback_server() -> None:
            try:
                CompanionServer(CompanionRuntime(bind=DEFAULT_BIND, port=DEFAULT_PORT)).start(blocking=True)
            except Exception:
                pass

        try:
            threading.Thread(target=_start_fallback_server, daemon=True).start()
        except Exception:
            pass
    from kivy.app import App
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.label import Label
    from kivy.uix.scrollview import ScrollView

    class FallbackApp(App):
        title = f"{APP_NAME} v{APP_VERSION}"

        def build(self):
            box = BoxLayout(orientation="vertical", padding=12, spacing=8)
            head = Label(
                text=f"{APP_NAME} v{APP_VERSION}\nThe control panel could not start. The bridge is still running on port {DEFAULT_PORT}.\nLog: {log_path or 'n/a'}",
                size_hint_y=None,
                height=110,
                halign="left",
                valign="middle",
            )
            head.bind(size=lambda w, _s: setattr(w, "text_size", (w.width, None)))
            body = Label(text=error_text, size_hint_y=None, halign="left", valign="top", font_size="12sp")
            body.bind(width=lambda w, _v: setattr(w, "text_size", (w.width, None)))
            body.bind(texture_size=lambda w, s: setattr(w, "height", s[1]))
            scroll = ScrollView()
            scroll.add_widget(body)
            box.add_widget(head)
            box.add_widget(scroll)
            return box

    FallbackApp().run()


if HAS_KIVYMD:

    class _UiExceptionHandler(ExceptionHandler):
        """Never let an uncaught Python error in Kivy's event loop (touch, ripple, clock, layout) kill the app."""

        last_error = ""
        on_error = None

        def handle_exception(self, inst):
            text = "".join(traceback.format_exception(type(inst), inst, inst.__traceback__))
            _UiExceptionHandler.last_error = text
            _write_error_log("kivy-loop", text)
            cb = _UiExceptionHandler.on_error
            if cb is not None:
                try:
                    Clock.schedule_once(lambda _dt: cb(text), 0)
                except Exception:
                    pass
            return ExceptionManager.PASS

    ExceptionManager.add_handler(_UiExceptionHandler())


if HAS_KIVYMD:

    class NoteCompleteCompanionApp(MDApp):
        app_version = APP_VERSION
        dark_mode = True

        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            self.title = f"{APP_NAME} v{APP_VERSION}"
            self.runtime = CompanionRuntime(bind=DEFAULT_BIND, port=DEFAULT_PORT)
            self.server = CompanionServer(self.runtime)
            self.dark_mode = bool(self.runtime.dark_mode)
            self._latest_download_url = f"https://github.com/{GITHUB_REPO}/releases/latest"
            self._refresh_ev = None
            self._last_error = ""

        def build(self):
            self.theme_cls.primary_palette = "Blue"
            self.theme_cls.theme_style = "Dark" if self.dark_mode else "Light"
            root = Builder.load_string(KV)
            _disable_ripples(root)
            return root

        def _cancel_refresh(self) -> None:
            if self._refresh_ev is not None:
                try:
                    self._refresh_ev.cancel()
                except Exception:
                    pass
                self._refresh_ev = None

        def _start_service_safe(self) -> None:
            # Prefer the sticky Foreground Service (separate process, survives the GUI
            # closing and Samsung/One UI background killing); fall back to the
            # in-process thread when the FGS is unavailable or never binds.
            if self._service_running():
                return

            def _work() -> None:
                if _start_android_service():
                    for _ in range(16):
                        if _port_open(self.runtime.port, timeout=0.2):
                            return
                        time.sleep(0.25)
                try:
                    self.server.start(blocking=False)
                except OSError:
                    pass

            threading.Thread(target=_work, daemon=True).start()

        def _show_error(self, text: str) -> None:
            try:
                last = text.strip().splitlines()[-1] if text.strip() else "error"
                self._last_error = last[:160]
                self.root.ids.dash_status.text = f"Recovered from an error (logged): {self._last_error}"
            except Exception:
                pass

        def on_start(self) -> None:
            _UiExceptionHandler.on_error = self._show_error
            if self.runtime.auto_start:
                self._start_service_safe()
            self.refresh_all()
            Clock.schedule_once(lambda _dt: self.refresh_all(), 2.0)
            self._cancel_refresh()
            self._refresh_ev = Clock.schedule_interval(lambda _dt: self.refresh_all(), 8)

        def on_stop(self) -> None:
            # Keep Android Foreground Service alive when GUI closes, but stop UI polling.
            self._cancel_refresh()

        @_guarded
        def switch_tab(self, name: str) -> None:
            self.root.ids.sm.current = name
            self.refresh_all()

        def _service_running(self) -> bool:
            return self.server.running or _port_open(self.runtime.port)

        @_guarded
        def toggle_service(self) -> None:
            if self._service_running():
                if self.server.running:
                    self.server.stop()
                _stop_android_service()
                _stop_localhost_service(self.runtime.port)
            else:
                self._start_service_safe()
            Clock.schedule_once(lambda _dt: self.refresh_all(), 0.8)

        def refresh_all(self, sync: bool = False) -> None:
            """Collect state off the UI thread (subprocess / socket probes), then paint on the UI thread."""
            if not getattr(self, "root", None):
                return
            if sync:
                self._apply_refresh(self._collect_state())
                return
            if getattr(self, "_refreshing", False):
                return
            self._refreshing = True

            def _work() -> None:
                try:
                    data = self._collect_state()
                except Exception:
                    _write_error_log("refresh-collect", traceback.format_exc())
                    data = None
                Clock.schedule_once(lambda _dt: self._finish_refresh(data), 0)

            threading.Thread(target=_work, daemon=True).start()

        def _collect_state(self) -> dict[str, Any]:
            return {
                "env": self.runtime.environment(),
                "sessions": self.runtime.list_sessions(),
                "devices": self.runtime.list_devices(),
                "running": self._service_running(),
            }

        def _finish_refresh(self, data: dict[str, Any] | None) -> None:
            self._refreshing = False
            if data is not None:
                self._apply_refresh(data)

        @_guarded
        def _apply_refresh(self, data: dict[str, Any]) -> None:
            if not getattr(self, "root", None):
                return
            env, sessions, devices, running = data["env"], data["sessions"], data["devices"], data["running"]
            running_sessions = sum(1 for s in sessions if s.get("status") == "running")

            status_txt = "Running" if running else "Stopped"
            self.root.ids.dash_status.text = (
                f"Status: {status_txt} · Port {self.runtime.port}\n"
                f"Active sessions: {running_sessions} · Paired devices: {len(devices)}"
            )
            if getattr(self, "_last_error", ""):
                self.root.ids.dash_status.text += f"\nRecovered error (logged): {self._last_error}"
            self.root.ids.dash_toggle_txt.text = "Stop Service" if running else "Start Service"
            self.root.ids.dash_toggle_ico.icon = "stop-circle-outline" if running else "play-circle-outline"
            self.root.ids.dash_autoplay_txt.text = f"Autoplay: {'ON' if self.runtime.auto_start else 'OFF'}"
            self.root.ids.settings_autoplay_txt.text = f"Auto-start: {'ON' if self.runtime.auto_start else 'OFF'}"
            self.root.ids.settings_autoboot_txt.text = f"On Boot: {'ON' if self.runtime.auto_boot else 'OFF'}"
            self.root.ids.theme_toggle_txt.text = f"Theme: {'Dark' if self.dark_mode else 'Light'}"
            addrs = [env["addresses"]["localhost"], *env["addresses"]["lan"]]
            self.root.ids.dash_addresses.text = "Endpoints: " + ", ".join(addrs)

            caps = env["capabilities"]
            self.root.ids.dash_caps.text = (
                f"AI Agents: Ready\n"
                f"Euro-Office: {'Ready' if caps['euroOffice'] else 'Install LibreOffice / set URL'}\n"
                f"Code Runner: Ready · R Bridge: {'Ready' if caps['rBridge'] else 'Rscript not installed'}\n"
                f"Bluetooth Bootstrap: {'Enabled' if caps['bluetoothBootstrap'] else 'Off'}"
            )

            # Providers
            provider_icons = {
                "claude": "robot-excited-outline",
                "codex": "code-braces",
                "opencode": "console-line",
                "gemini": "creation",
                "shell": "linux",
            }
            pbox = self.root.ids.providers_box
            pbox.clear_widgets()
            card_bg = (0.106, 0.118, 0.149, 1) if self.dark_mode else (1, 1, 1, 1)
            for p in self.runtime.providers():
                pid = p["id"]
                btn_label = "Launch / Login" if p["installed"] else "Install & Login"
                card = MDBoxLayout(
                    orientation="vertical",
                    padding=dp(12),
                    spacing=dp(6),
                    radius=[dp(14)],
                    md_bg_color=card_bg,
                    adaptive_height=True,
                )
                item = MDListItem(
                    MDListItemLeadingIcon(icon=provider_icons.get(pid, "robot-outline")),
                    MDListItemHeadlineText(text=f"{p['name']} ({p['cli']})"),
                    MDListItemSupportingText(
                        text=f"Status: {'Installed' if p['installed'] else 'Not installed'} · {p.get('installCommand') or 'Built-in'}"
                    ),
                )
                actions = MDBoxLayout(spacing=dp(8), adaptive_height=True)
                play_btn = MDButton(
                    style="filled",
                    on_release=lambda _btn, _pid=pid: self.launch_provider(_pid),
                )
                _disable_ripples(play_btn)
                play_btn.add_widget(MDButtonIcon(icon="play"))
                play_btn.add_widget(MDButtonText(text=btn_label))
                actions.add_widget(play_btn)
                card.add_widget(item)
                card.add_widget(actions)
                pbox.add_widget(card)

            # History
            hbox = self.root.ids.history_box
            hbox.clear_widgets()
            if not sessions:
                hbox.add_widget(MDLabel(text="No agent sessions recorded yet.", adaptive_height=True))
            else:
                for s in sessions[:25]:
                    hbox.add_widget(
                        MDListItem(
                            MDListItemHeadlineText(text=f"[{s['status']}] {s['provider']} — {s['id']}"),
                            MDListItemSupportingText(text=(s.get("prompt") or "")[:90]),
                        )
                    )

            # Environment
            tools = env["tools"]
            self.root.ids.env_details.text = (
                f"Flavor: {env['linuxFlavor']} ({env['platform']})\n"
                f"Workspace: {env['workspace']}\n"
                f"Free storage: {env['storage']['freeMB']} MB / {env['storage']['totalMB']} MB\n"
                f"Python: {tools['python'] or 'missing'}\n"
                f"Git: {tools['git'] or 'missing'}\n"
                f"Node: {tools['node'] or 'missing'}\n"
                f"Rscript: {tools['r'] or 'missing'}\n"
                f"LibreOffice: {tools['libreoffice'] or 'missing'}"
            )

            # Devices
            dbox = self.root.ids.devices_box
            dbox.clear_widgets()
            if not devices:
                dbox.add_widget(MDLabel(text="No paired devices yet.", adaptive_height=True))
            else:
                for d in devices:
                    dbox.add_widget(
                        MDListItem(
                            MDListItemHeadlineText(text=f"{d['name']} ({d['transport']})"),
                            MDListItemSupportingText(text=f"ID: {d['id']}"),
                        )
                    )

            self.root.ids.office_url_input.text = self.runtime.euro_office_url

        @_guarded
        def generate_pair_code(self) -> None:
            info = self.runtime.create_pair_code()
            self.root.ids.pair_code_lbl.text = f"Pairing Code: {info['code']} (valid for 5 min)"

        @_guarded
        def show_bt_descriptor(self) -> None:
            desc = self.runtime.bluetooth_descriptor()
            self.root.ids.pair_code_lbl.text = (
                f"BT UUID: {desc['serviceUuid']}\n"
                f"Code: {desc['pairCode']} · Endpoints: {', '.join(desc['endpoints'][:2])}"
            )

        @_guarded
        def exec_terminal(self) -> None:
            cmd = self.root.ids.term_input.text.strip()
            if not cmd:
                return
            self.root.ids.term_input.text = ""
            self.root.ids.term_output.text = (self.root.ids.term_output.text + f"$ {cmd}\n")[-12000:]

            def _worker() -> None:
                try:
                    res = self.runtime.run_terminal(cmd)
                except Exception as exc:
                    res = {"ok": False, "stdout": "", "stderr": str(exc), "exitCode": -1}
                Clock.schedule_once(lambda _dt: self._apply_terminal_result(res), 0)

            threading.Thread(target=_worker, daemon=True).start()

        @_guarded
        def _apply_terminal_result(self, res: dict[str, Any]) -> None:
            out = f"{res.get('stdout', '')}{res.get('stderr', '')}\n"
            self.root.ids.term_output.text = (self.root.ids.term_output.text + out)[-12000:]

        @_guarded
        def launch_provider(self, provider_id: str) -> None:
            provider = next((p for p in self.runtime.providers() if p["id"] == provider_id), None)
            if not provider:
                self.root.ids.providers_status_lbl.text = f"Unknown provider: {provider_id}"
                return

            steps: list[str] = []
            if not provider["installed"] and provider.get("installCommand"):
                steps.append(provider["installCommand"])
            if provider.get("loginCommand"):
                steps.append(provider["loginCommand"])
            if not steps:
                steps.append(f'{provider["cli"]} -c "echo {provider["name"]} ready: $(uname -srm)"')

            cmd = " && ".join(steps)
            name = provider["name"]
            self.root.ids.providers_status_lbl.text = f"Running {name}: {cmd}"

            def _worker() -> None:
                try:
                    res = self.runtime.run_terminal(cmd)
                except Exception as exc:
                    res = {"ok": False, "stdout": "", "stderr": str(exc), "exitCode": -1}
                Clock.schedule_once(lambda _dt: self._apply_provider_result(name, cmd, res), 0)

            threading.Thread(target=_worker, daemon=True).start()

        @_guarded
        def _apply_provider_result(self, name: str, cmd: str, res: dict[str, Any]) -> None:
            out = f"$ {cmd}\n{res.get('stdout', '')}{res.get('stderr', '')}\n"
            self.root.ids.term_output.text = (self.root.ids.term_output.text + out)[-12000:]
            summary = (res.get("stdout") or res.get("stderr") or "Done.").strip().replace("\n", " ")[:180]
            if res.get("ok"):
                self.root.ids.providers_status_lbl.text = f"{name}: {summary}"
            else:
                self.root.ids.providers_status_lbl.text = (
                    f"{name} exited ({res.get('exitCode')}): {summary}"
                )
            self.refresh_all()

        @_guarded
        def run_bootstrap(self) -> None:
            script = Path(__file__).resolve().parent / "linux-bootstrap" / "setup-linux-env.sh"
            self.root.ids.env_details.text = "Running Linux bootstrap..."

            def _worker() -> None:
                try:
                    res = self.runtime.run_terminal(f"sh '{script}'")
                except Exception as exc:
                    res = {"ok": False, "stdout": "", "stderr": str(exc), "exitCode": -1}
                Clock.schedule_once(lambda _dt: self._apply_bootstrap_result(res), 0)

            threading.Thread(target=_worker, daemon=True).start()

        @_guarded
        def _apply_bootstrap_result(self, res: dict[str, Any]) -> None:
            self.root.ids.env_details.text = (res.get("stdout") or res.get("stderr") or "Bootstrap finished.")[:1500]

        @_guarded
        def save_settings(self) -> None:
            self.runtime.euro_office_url = self.root.ids.office_url_input.text.strip()
            self.runtime._save_state()
            self.refresh_all()

        @_guarded
        def toggle_theme(self) -> None:
            self.dark_mode = not self.dark_mode
            self.runtime.dark_mode = self.dark_mode
            self.theme_cls.theme_style = "Dark" if self.dark_mode else "Light"
            self.runtime._save_state()
            self.refresh_all()

        @_guarded
        def toggle_autoplay(self) -> None:
            self.runtime.auto_start = not self.runtime.auto_start
            self.runtime._save_state()
            if self.runtime.auto_start and not self._service_running():
                self._start_service_safe()
            self.refresh_all()

        @_guarded
        def toggle_autoboot(self) -> None:
            self.runtime.auto_boot = not self.runtime.auto_boot
            self.runtime._save_state()
            self.refresh_all()

        @_guarded
        def check_updates(self) -> None:
            self.root.ids.update_status_lbl.text = "Checking GitHub Releases..."

            def _worker() -> None:
                try:
                    res = check_for_updates()
                except Exception as exc:
                    res = {"ok": False, "error": str(exc)}
                Clock.schedule_once(lambda _dt: self._apply_update_result(res), 0)

            threading.Thread(target=_worker, daemon=True).start()

        @_guarded
        def _apply_update_result(self, res: dict[str, Any]) -> None:
            if not res.get("ok"):
                self.root.ids.update_status_lbl.text = f"Update check failed: {res.get('error')}"
                return
            self._latest_download_url = res.get("apk_url") or res.get("release_url") or self._latest_download_url
            if res.get("update_available"):
                self.root.ids.update_status_lbl.text = (
                    f"Update available: v{res['latest_version']} (installed v{res['current_version']})"
                )
                self.root.ids.download_apk_btn.disabled = False
            else:
                self.root.ids.update_status_lbl.text = (
                    f"Up to date! Installed v{res['current_version']} (latest v{res['latest_version']})"
                )
                self.root.ids.download_apk_btn.disabled = not bool(res.get("apk_url"))

        @_guarded
        def open_update_url(self) -> None:
            webbrowser.open(self._latest_download_url)


def main() -> None:
    if not HAS_KIVYMD:
        _run_fallback(KIVYMD_ERROR or "KivyMD could not be imported.")
        return
    app = None
    try:
        app = NoteCompleteCompanionApp()
        app.run()
    except Exception:
        if app is not None:
            try:
                app._cancel_refresh()
            except Exception:
                pass
        _run_fallback(traceback.format_exc())


if __name__ == "__main__":
    main()
