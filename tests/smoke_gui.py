"""Headless smoke test of the KivyMD control panel (needs kivy + kivymd; run manually or in CI).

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

if not main.HAS_KIVYMD:
    print("KivyMD import failed:\n" + main.KIVYMD_ERROR)
    sys.exit(2)

from kivy.clock import Clock  # noqa: E402

app = main.NoteCompleteCompanionApp()
result = {"code": 1}


def run_steps(_dt):
    try:
        for tab in ("dashboard", "providers", "history", "environment", "terminal", "devices", "settings"):
            app.switch_tab(tab)
        app.generate_pair_code()
        app.show_bt_descriptor()
        app.toggle_theme()
        app.toggle_theme()
        app.toggle_autoplay()
        app.toggle_autoplay()
        app.toggle_autoboot()
        app.root.ids.term_input.text = "echo smoke"
        app.exec_terminal()
        assert "smoke" in app.root.ids.term_output.text
        app.launch_provider("shell")
        assert "Linux Shell" in app.root.ids.providers_status_lbl.text
        app.save_settings()
        app.refresh_all()
        print("SMOKE OK")
        result["code"] = 0
    except Exception:
        traceback.print_exc()
    finally:
        app.server.stop()
        app.stop()


Clock.schedule_once(run_steps, 0.8)
app.run()
sys.exit(result["code"])
