"""Headless smoke test of the Kivy control panel (needs kivy; run manually or in CI).

    SDL_VIDEODRIVER=offscreen python tests/smoke_gui.py
Exits 0 and prints SMOKE OK when every screen builds and every button handler runs.
"""

import os
import sys
import tempfile
import traceback
from pathlib import Path

os.environ.setdefault("KIVY_NO_ARGS", "1")
os.environ.setdefault("COMPANION_HOME", tempfile.mkdtemp(prefix="nc-smoke-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main  # noqa: E402

if not main.HAS_KIVY:
    print("Kivy import failed:\n" + main.KIVY_ERROR)
    sys.exit(2)

from kivy.clock import Clock  # noqa: E402
from kivy.core.window import Window  # noqa: E402
from kivy.input.motionevent import MotionEvent  # noqa: E402


class _FakeTouch(MotionEvent):
    def __init__(self, x: float, y: float, uid: int) -> None:
        sx = x / max(Window.width, 1)
        sy = y / max(Window.height, 1)
        super().__init__(
            device="smoke",
            id=uid,
            args={"x": sx, "y": sy},
            is_touch=True,
            type_id="touch",
        )
        self.profile = ["pos"]
        self.sx = sx
        self.sy = sy
        self.pos = (x, y)

    def depack(self, args):
        self.sx = args["x"]
        self.sy = args["y"]
        super().depack(args)


_touch_seq = {"n": 1}


def tap_widget(widget) -> None:
    cx, cy = widget.to_window(*widget.center)
    _touch_seq["n"] += 1
    touch = _FakeTouch(cx, cy, _touch_seq["n"])
    Window.on_motion("begin", touch)
    Window.on_motion("end", touch)


app = main.NoteCompleteCompanionApp()
result = {"code": 1}


def run_phase1(_dt):
    try:
        # Dispatch real MotionEvent touches to Dashboard buttons
        tap_widget(app.root.ids.dash_refresh_btn)
        tap_widget(app.root.ids.dash_autoplay_btn)
        tap_widget(app.root.ids.dash_autoplay_btn)
        tap_widget(app.root.ids.dash_toggle_btn)

        # Switch through all 7 screens
        for tab in ("dashboard", "providers", "history", "environment", "terminal", "devices", "settings"):
            app.switch_tab(tab)
            assert app.root.ids.sm.current == tab

        app.generate_pair_code()
        app.show_bt_descriptor()
        app.toggle_theme()
        app.toggle_theme()
        app.toggle_autoplay()
        app.toggle_autoplay()
        app.toggle_autoboot()
        app.root.ids.term_input.text = "echo smoke"
        app.exec_terminal()
        # Exercise a click before the first background provider scan completes.
        app._providers = []
        app.launch_provider("shell")
        assert "Linux Shell" in app.root.ids.providers_status_lbl.text
        app.save_settings()
        app.refresh_all(sync=True)
        Clock.schedule_once(run_phase2, 1.0)
    except Exception:
        traceback.print_exc()
        app.server.stop()
        app.stop()


def run_phase2(_dt):
    try:
        assert "smoke" in app.root.ids.term_output.text, f"Expected 'smoke' in term_output: {app.root.ids.term_output.text!r}"
        err_log = main.default_home() / "companion-error.log"
        assert not err_log.exists(), f"Unexpected UI errors logged:\n{err_log.read_text()}"
        print("SMOKE OK")
        result["code"] = 0
    except Exception:
        traceback.print_exc()
    finally:
        app.server.stop()
        app.stop()


Clock.schedule_once(run_phase1, 0.8)
app.run()
sys.exit(result["code"])
