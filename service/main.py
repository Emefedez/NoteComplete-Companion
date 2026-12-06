"""Android Foreground Service entry point for NoteComplete Companion.

Keeps the Companion HTTP/Agent/Euro-Office/Code/R bridge running on :41239
even when the KivyMD control panel GUI is minimized or closed.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.server import CompanionRuntime, CompanionServer
from version import APP_NAME, APP_VERSION, DEFAULT_BIND, DEFAULT_PORT


def _set_android_auto_restart(enabled: bool) -> None:
    """Configure Python-for-Android service auto-restart flag when running on Android."""
    try:
        from jnius import autoclass  # type: ignore

        PythonService = autoclass("org.kivy.android.PythonService")
        service = PythonService.mService
        if service is None:
            return
        service.setAutoRestartService(bool(enabled))
    except Exception:
        # Running outside Android (desktop/test) — no-op.
        pass


def main() -> None:
    bind = os.environ.get("COMPANION_BIND", DEFAULT_BIND)
    port = int(os.environ.get("COMPANION_PORT", str(DEFAULT_PORT)))
    runtime = CompanionRuntime(bind=bind, port=port)
    server: CompanionServer | None = None

    def _on_stop() -> None:
        _set_android_auto_restart(False)
        if server is not None:
            server.stop()

    server = CompanionServer(runtime, on_stop=_on_stop)
    print(f"[{APP_NAME} Service v{APP_VERSION}] Starting on {bind}:{port}", flush=True)
    server.start(blocking=True)


if __name__ == "__main__":
    main()
