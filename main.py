#!/usr/bin/env python3
"""
NoteComplete Companion — Kivy Android Control Panel.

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

ANDROID = "ANDROID_ARGUMENT" in os.environ
KIVY_ERROR = ""
try:
    from kivy.base import ExceptionHandler, ExceptionManager
    from kivy.clock import Clock
    from kivy.lang import Builder
    from kivy.metrics import dp
    from kivy.app import App
    from kivy.properties import ColorProperty
    from kivy.factory import Factory
    from kivy.core.window import Window
    HAS_KIVY = True
except Exception:
    HAS_KIVY = False
    KIVY_ERROR = traceback.format_exc()


# Use direct canvas drawing on Android. KivyMD's touch and elevation
# effects draw into FBOs that crash glDrawElements on affected Adreno GPUs.
KV = """
<PanelLabel@Label>:
    size_hint_y: None
    text_size: max(1, self.width), None
    height: self.texture_size[1] + dp(4)
    font_size: '15sp'
    color: app.ink
    halign: 'left'

<PanelButton@Button>:
    size_hint_y: None
    text_size: max(1, self.width - dp(12)), None
    halign: 'center'
    font_size: '14sp'
    bold: True
    height: max(dp(48), self.texture_size[1] + dp(14))
    background_normal: ''
    background_down: ''
    background_disabled_normal: ''
    background_color: 0, 0, 0, 0
    color: app.button_ink
    disabled_color: app.secondary
    canvas.before:
        Color:
            rgba: app.surface if self.disabled else (app.pressed if self.state == 'down' else app.button_bg)
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(12)]

<PanelCard@BoxLayout>:
    orientation: 'vertical'
    size_hint_y: None
    height: self.minimum_height
    padding: dp(16)
    spacing: dp(9)
    canvas.before:
        Color:
            rgba: app.surface
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(18)]

<PanelInput@TextInput>:
    size_hint_y: None
    height: dp(52)
    multiline: False
    padding: dp(12), dp(14)
    font_size: '15sp'
    foreground_color: app.ink
    hint_text_color: app.secondary
    background_normal: ''
    background_active: ''
    background_color: app.base
    cursor_color: app.button_ink
"""


def build_panel(app):
    from kivy.factory import Factory
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.screenmanager import Screen, ScreenManager, NoTransition
    from kivy.uix.scrollview import ScrollView

    Builder.load_string(KV)
    root = BoxLayout(orientation="vertical")
    ids = root.ids

    def remember(widget, name):
        if name:
            ids[name] = widget
        return widget

    def stack(parent, name=None, **options):
        box = BoxLayout(size_hint_y=None, **options)
        box.bind(minimum_height=box.setter("height"))
        parent.add_widget(box)
        return remember(box, name)

    def label(parent, text="", name=None, **options):
        widget = Factory.PanelLabel(text=text, **options)
        parent.add_widget(widget)
        return remember(widget, name)

    def button(parent, text, callback, name=None, **options):
        widget = Factory.PanelButton(text=text, **options)
        widget.bind(on_release=lambda _: callback())
        parent.add_widget(widget)
        return remember(widget, name)

    def field(parent, name, hint):
        widget = Factory.PanelInput(hint_text=hint)
        parent.add_widget(widget)
        return remember(widget, name)

    def card(parent, heading):
        box = Factory.PanelCard()
        parent.add_widget(box)
        label(box, heading, bold=True, font_size="18sp")
        return box

    head = stack(root, padding=[dp(18), dp(10)], spacing=dp(8))
    label(head, APP_NAME, bold=True, font_size="19sp")
    label(head, f"v{APP_VERSION}", size_hint_x=None, width=dp(62), halign="right", color=app.secondary)
    sm = remember(ScreenManager(transition=NoTransition()), "sm")
    root.add_widget(sm)

    def page(name):
        screen = Screen(name=name)
        sm.add_widget(screen)
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        screen.add_widget(scroll)
        return stack(scroll, orientation="vertical", padding=[dp(14), dp(8)], spacing=dp(12))

    home = page("dashboard")
    service = card(home, "Companion service")
    label(service, "Starting service…", "dash_status")
    label(service, name="dash_addresses")
    row = stack(service, spacing=dp(8))
    button(row, "Start service", app.toggle_service, "dash_toggle_btn")
    button(row, "Refresh", app.refresh_all, "dash_refresh_btn")
    button(service, "Auto-start", app.toggle_autoplay, "dash_autoplay_btn")
    label(card(home, "Capabilities & bridge"), name="dash_caps")

    agents = page("providers")
    label(agents, "Keep the Linux session open. Select an agent to install or sign in there.", "providers_status_lbl")
    stack(agents, "providers_box", orientation="vertical", spacing=dp(10))
    stack(page("history"), "history_box", orientation="vertical", spacing=dp(10))
    env = card(page("environment"), "Linux environment")
    label(env, "1. Install Termux and open it once. Return here when the prompt appears.")
    button(env, "Get Termux", app.get_termux)
    label(env, "2. Tap setup. In Termux, long-press, paste and press Enter within 5 minutes. Allow several GB for Debian, Python, Git, Node, R and LibreOffice.")
    button(env, "Set up Linux & Office", app.run_bootstrap)
    label(env, "3. Leave that session open and return here. After a restart, use Start Linux and paste again.")
    button(env, "Start Linux", lambda: app.termux("bash ~/.notecomplete/start"))
    button(env, "Refresh", app.refresh_all)
    button(env, "Force stop Linux", app.force_stop_linux, "force_linux")
    label(env, "", "linux_result")
    label(env, "Detecting…", "env_details")

    terminal = card(page("terminal"), "Terminal")
    field(terminal, "term_input", "Enter a shell command").bind(on_text_validate=lambda _: app.exec_terminal())
    button(terminal, "Run", app.exec_terminal)
    label(terminal, "Shell ready.", "term_output")

    devices = page("devices")
    pairing = card(devices, "Pair a device")
    label(pairing, "Generate a code to pair your tablet or desktop.", "pair_code_lbl")
    button(pairing, "Generate 6-digit code", app.generate_pair_code)
    button(pairing, "Bluetooth payload", app.show_bt_descriptor)
    stack(devices, "devices_box", orientation="vertical", spacing=dp(8))

    settings = page("settings")
    updates = card(settings, "Updates")
    label(updates, f"Installed version: v{APP_VERSION}", "update_status_lbl")
    button(updates, "Check for updates", app.check_updates)
    button(updates, "Download APK", app.open_update_url, "download_apk_btn", disabled=True)
    office = card(settings, "Euro-Office")
    field(office, "office_url_input", "Document server URL (optional)").text = app.runtime.euro_office_url
    button(office, "Save settings", app.save_settings)
    options = card(settings, "Preferences")
    button(options, "Theme", app.toggle_theme, "theme_toggle_txt")
    button(options, "Auto-start", app.toggle_autoplay, "settings_autoplay_txt")
    button(options, "On boot", app.toggle_autoboot, "settings_autoboot_txt")

    nav = stack(root, orientation="vertical", spacing=dp(4), padding=[dp(10), dp(6)])
    sections = [("dashboard", "Home"), ("providers", "Agents"), ("history", "History"),
                ("environment", "Linux"), ("terminal", "Terminal"), ("devices", "Devices"), ("settings", "Settings")]

    def layout(*_):
        # Android 15+ can lay out the SDL surface behind both system bars.
        top, bottom = system_bars()
        root.padding = [0, top, 0, bottom]
        rows = [sections] if root.width >= dp(720) else [sections[:4], sections[4:]]
        if len(nav.children) == len(rows):
            return
        nav.clear_widgets()
        for items in rows:
            row = stack(nav, spacing=dp(4))
            for key, title in items:
                button(row, title, lambda k=key: app.switch_tab(k), f"nav_{key}_btn", font_size="13sp")
        highlight()

    def highlight(*_):
        for key, _title in sections:
            ids[f"nav_{key}_btn"].state = "down" if key == sm.current else "normal"

    root.bind(size=layout)
    layout()
    sm.bind(current=highlight)
    return root


def system_bars():
    if "ANDROID_ARGUMENT" not in os.environ:
        return 0, 0
    try:
        from jnius import autoclass
        activity = autoclass("org.kivy.android.PythonActivity").mActivity
        insets = activity.getWindow().getDecorView().getRootWindowInsets()
        return insets.getSystemWindowInsetTop(), insets.getSystemWindowInsetBottom()
    except Exception:
        return dp(32), dp(24)


def _java_service():
    from jnius import autoclass  # type: ignore

    activity = autoclass("org.kivy.android.PythonActivity").mActivity
    service = autoclass("org.notecomplete.notecompletecompanion.ServiceCompanion")
    return activity, service


def _start_android_service() -> bool:
    """Start the sticky Android service so the bridge keeps running without the GUI."""
    try:
        activity, service = _java_service()
        from jnius import autoclass
        intent = service.getDefaultIntent(activity, "", "NoteComplete Companion", "Starting service", "")
        extras = intent.getExtras()
        extras.putString("serviceStartAsForeground", "true")
        intent.replaceExtras(extras)
        if autoclass("android.os.Build$VERSION").SDK_INT >= 26:
            activity.startForegroundService(intent)
        else:
            activity.startService(intent)
        return True
    except Exception:
        traceback.print_exc()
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


def control(runtime, path):
    from backend.linux import control_token
    req = urllib.request.Request(f"http://127.0.0.1:{runtime.port}/{path}",
        data=None if path == "bluetooth/descriptor" else b"{}",
        headers={"Authorization": "Bearer " + control_token(runtime.data_dir)})
    with urllib.request.urlopen(req, timeout=2) as res:
        return json.load(res)


def _write_crash_log(text: str) -> str:
    try:
        path = default_home() / "companion-crash.log"
        path.write_text(text, encoding="utf-8")
        return str(path)
    except Exception:
        return ""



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


if HAS_KIVY:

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


if HAS_KIVY:

    class NoteCompleteCompanionApp(App):
        base = ColorProperty()
        surface = ColorProperty()
        ink = ColorProperty()
        secondary = ColorProperty()
        button_bg = ColorProperty()
        button_ink = ColorProperty()
        pressed = ColorProperty()

        app_version = APP_VERSION
        dark_mode = True

        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            self.title = f"{APP_NAME} v{APP_VERSION}"
            self.runtime = CompanionRuntime(bind=DEFAULT_BIND, port=DEFAULT_PORT)
            self._providers = []
            self.server = CompanionServer(self.runtime)
            self.dark_mode = bool(self.runtime.dark_mode)
            self._latest_download_url = f"https://github.com/{GITHUB_REPO}/releases/latest"
            self._refresh_ev = None
            self._last_error = ""

        def _palette(self):
            self.base = "#121621" if self.dark_mode else "#edf2fa"
            self.surface = "#1e2534" if self.dark_mode else "#ffffff"
            self.ink = "#f4f6fb" if self.dark_mode else "#162337"
            self.secondary = "#abb9d1" if self.dark_mode else "#536379"
            self.button_bg = "#283e60" if self.dark_mode else "#e1ecff"
            self.button_ink = "#dceaff" if self.dark_mode else "#103e7b"
            self.pressed = "#1759ad" if self.dark_mode else "#afccfa"
            Window.clearcolor = self.base

        def build(self):
            self._palette()
            Window.softinput_mode = "below_target"
            return build_panel(self)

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

            started = ANDROID and _start_android_service()
            def _work() -> None:
                if started:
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

        def on_pause(self):
            return True

        def on_resume(self):
            self.refresh_all()

        def handle_intent(self, intent):
            if intent and intent.getAction() == "org.notecomplete.STOP":
                intent.setAction(None)
                Clock.schedule_once(lambda dt: self.stop_safely())
                return True
            return False

        def on_start(self) -> None:
            _UiExceptionHandler.on_error = self._show_error
            stopping = False
            if ANDROID:
                from android import activity
                from android.permissions import request_permissions
                from jnius import autoclass
                activity.bind(on_new_intent=self.handle_intent)
                stopping = self.handle_intent(autoclass("org.kivy.android.PythonActivity").mActivity.getIntent())
                if not stopping and autoclass("android.os.Build$VERSION").SDK_INT >= 33:
                    request_permissions(["android.permission.POST_NOTIFICATIONS"])
            if not stopping and self.runtime.auto_start:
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
                self.stop_safely()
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

        def force_stop_linux(self):
            ids = self.root.ids
            if time.monotonic() > getattr(self, "_force_until", 0):
                self._force_until = time.monotonic() + 6
                ids.force_linux.text = "Confirm force stop"
                ids.linux_result.text = "Active work may be lost. Tap again within 6 seconds."
                def clear(dt):
                    ids.force_linux.text = "Force stop Linux"
                    if ids.linux_result.text.startswith("Active work"):
                        ids.linux_result.text = ""
                Clock.schedule_once(clear, 6)
                return
            self._force_until = 0
            ids.force_linux.text = "Force stop Linux"
            def work():
                from backend.linux import call, local_key
                try:
                    call(local_key(self.runtime.data_dir), "force_stop")
                    result = "Linux stopped."
                except ConnectionRefusedError:
                    result = "Linux is already stopped."
                except Exception as exc:
                    result = str(exc)
                Clock.schedule_once(lambda dt: setattr(ids.linux_result, "text", result))
                Clock.schedule_once(lambda dt: self.refresh_all(), 1)
            threading.Thread(target=work, daemon=True).start()

        def stop_safely(self):
            self.root.ids.sm.current = "dashboard"
            def work():
                try:
                    if ANDROID:
                        from backend.linux import call, local_key
                        try:
                            call(local_key(self.runtime.data_dir), "shutdown")
                        except ConnectionRefusedError:
                            pass
                    if self.server.running:
                        self.server.stop()
                    elif self._service_running():
                        control(self.runtime, "service/stop")
                    self._last_error = ""
                except Exception as exc:
                    Clock.schedule_once(lambda dt, msg=str(exc): self._show_error(msg))
                Clock.schedule_once(lambda dt: self.refresh_all(), 1)
            threading.Thread(target=work, daemon=True).start()

        def _collect_state(self) -> dict[str, Any]:
            return {
                "env": self.runtime.environment(),
                "providers": self.runtime.providers(),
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
            self.root.ids.dash_toggle_btn.text = "Stop Service" if running else "Start Service"
            self.root.ids.dash_autoplay_btn.text = f"Auto-start: {'ON' if self.runtime.auto_start else 'OFF'}"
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

            # Keep controls stable across polling ticks, including during a tap.
            providers = data["providers"]
            self.linux_ready = env["linuxFlavor"] == "Debian · PRoot"
            if ANDROID:
                self.root.ids.providers_status_lbl.text = ("Choose an agent and sign in through Termux."
                    if self.linux_ready else "Open Linux to set up or start the runtime first.")
            if (providers, self.linux_ready) != getattr(self, "_provider_state", None):
                self._provider_state = (providers, self.linux_ready)
                self._providers = providers
                box = self.root.ids.providers_box
                box.clear_widgets()
                for provider in providers:
                    card = Factory.PanelCard()
                    card.add_widget(Factory.PanelLabel(text=provider["name"], bold=True))
                    card.add_widget(Factory.PanelLabel(text=provider["cli"] if provider["installed"]
                                                       else provider.get("installCommand") or "Not installed"))
                    text = "Launch / Login" if provider["installed"] else "Install & Login"
                    if ANDROID and not self.linux_ready:
                        text = "Open Linux setup"
                    button = Factory.PanelButton(text=text)
                    button.bind(on_release=lambda _, pid=provider["id"]: self.launch_provider(pid))
                    card.add_widget(button)
                    box.add_widget(card)

            self.root.ids.history_box.clear_widgets()
            history = [f"[{s['status']}] {s['provider']} — {s['id']}\n{(s.get('prompt') or '')[:90]}" for s in sessions[:25]]
            for text in history or ["No agent sessions recorded yet."]:
                self.root.ids.history_box.add_widget(Factory.PanelLabel(text=text))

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

            self.root.ids.devices_box.clear_widgets()
            paired = [f"{d['name']} ({d['transport']})\nID: {d['id']}" for d in devices]
            for text in paired or ["No paired devices yet."]:
                self.root.ids.devices_box.add_widget(Factory.PanelLabel(text=text))

        @_guarded
        def generate_pair_code(self) -> None:
            info = control(self.runtime, "pair/code") if ANDROID else self.runtime.create_pair_code()
            self.root.ids.pair_code_lbl.text = f"Pairing Code: {info['code']} (valid for 5 min)"

        @_guarded
        def show_bt_descriptor(self) -> None:
            desc = control(self.runtime, "bluetooth/descriptor") if ANDROID else self.runtime.bluetooth_descriptor()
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
            if ANDROID and provider_id in ("antigravity", "claude", "codex", "opencode", "gemini", "shell"):
                if not getattr(self, "linux_ready", False):
                    self.switch_tab("environment")
                elif provider_id == "shell":
                    self.switch_tab("terminal")
                else:
                    from backend.linux import call, local_key
                    status = self.root.ids.providers_status_lbl
                    status.text = "Starting agent in Termux…"
                    def login():
                        try:
                            call(local_key(self.runtime.data_dir), "login", provider_id)
                        except Exception as exc:
                            Clock.schedule_once(lambda dt, error=str(exc): setattr(status, "text", error))
                        else:
                            Clock.schedule_once(lambda dt: self.termux(None))
                    threading.Thread(target=login, daemon=True).start()
                return
            provider = next((p for p in (self._providers or self.runtime.providers()) if p["id"] == provider_id), None)
            if not provider:
                self.root.ids.providers_status_lbl.text = f"Unknown provider: {provider_id}"
                return

            if provider_id == "antigravity":
                self.root.ids.providers_status_lbl.text = "Use Companion on Android or run agy login --no-browser in a terminal."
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
        def get_termux(self):
            url = "https://f-droid.org/packages/com.termux/"
            if ANDROID:
                from jnius import autoclass
                intent = autoclass("android.content.Intent")
                _java_service()[0].startActivity(intent(intent.ACTION_VIEW, autoclass("android.net.Uri").parse(url)))
            else:
                self.root.ids.env_details.text = url

        @_guarded
        def termux(self, command):
            if not ANDROID:
                self.root.ids.env_details.text = "Open Companion on Android to link Termux."
                return
            from jnius import autoclass
            activity = _java_service()[0]
            if command:
                clip = autoclass("android.content.ClipData").newPlainText("Companion setup", command)
                activity.getSystemService("clipboard").setPrimaryClip(clip)
            intent = autoclass("android.content.Intent")()
            intent.setClassName("com.termux", "com.termux.app.TermuxActivity")
            intent.addFlags(0x10000000)
            try:
                activity.startActivity(intent)
            except Exception:
                self.switch_tab("environment")
                self.root.ids.env_details.text = "Install and open Termux first."

        @_guarded
        def run_bootstrap(self):
            if ANDROID:
                if getattr(self, "linux_ready", False):
                    self.root.ids.linux_result.text = "Stop the current Linux session before running setup again."
                    return
                from backend.setup import setup_command
                self.termux(setup_command(self.runtime.data_dir))
            else:
                self.termux("")

        @_guarded
        def save_settings(self) -> None:
            self.runtime.euro_office_url = self.root.ids.office_url_input.text.strip()
            self.runtime.save_preferences()
            self.refresh_all()

        @_guarded
        def toggle_theme(self) -> None:
            self.dark_mode = not self.dark_mode
            self.runtime.dark_mode = self.dark_mode
            self._palette()
            self.runtime.save_preferences()
            self.refresh_all()

        @_guarded
        def toggle_autoplay(self) -> None:
            self.runtime.auto_start = not self.runtime.auto_start
            self.runtime.save_preferences()
            if self.runtime.auto_start and not self._service_running():
                self._start_service_safe()
            self.refresh_all()

        @_guarded
        def toggle_autoboot(self) -> None:
            self.runtime.auto_boot = not self.runtime.auto_boot
            self.runtime.save_preferences()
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
    if not HAS_KIVY:
        _run_fallback(KIVY_ERROR or "Kivy could not be imported.")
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
