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


def show_notification():
    from jnius import autoclass
    service = autoclass("org.kivy.android.PythonService").mService
    pending = autoclass("android.app.PendingIntent")
    def action(code, name):
        intent = autoclass("android.content.Intent")()
        intent.setClassName(service.getPackageName(), "org.kivy.android.PythonActivity")
        intent.setAction(name)
        intent.addFlags(0x34000000)
        return pending.getActivity(service, code, intent, 0x0C000000)

    builder = autoclass("android.app.Notification$Builder")
    if autoclass("android.os.Build$VERSION").SDK_INT >= 26:
        channel = autoclass("android.app.NotificationChannel")("bridge", "Companion service", 2)
        service.getSystemService("notification").createNotificationChannel(channel)
        notification = builder(service, "bridge")
    else:
        notification = builder(service)
    notification.setContentTitle(APP_NAME)
    notification.setContentText("Service running · Tap to open")
    notification.setSmallIcon(service.getApplicationInfo().icon)
    notification.setContentIntent(action(0, "android.intent.action.MAIN"))
    notification.setOngoing(True)
    label = autoclass("java.lang.String")("Stop safely")
    stop = autoclass("android.app.Notification$Action")(service.getApplicationInfo().icon, label, action(1, "org.notecomplete.STOP"))
    notification.addAction(stop)
    service.startForeground(1, notification.build())


def main() -> None:
    bind = os.environ.get("COMPANION_BIND", DEFAULT_BIND)
    port = int(os.environ.get("COMPANION_PORT", str(DEFAULT_PORT)))
    runtime = CompanionRuntime(bind=bind, port=port)
    server: CompanionServer | None = None

    def _on_stop() -> None:
        _set_android_auto_restart(False)


    server = CompanionServer(runtime, on_stop=_on_stop)
    print(f"[{APP_NAME} Service v{APP_VERSION}] Starting on {bind}:{port}", flush=True)
    if "ANDROID_ARGUMENT" in os.environ:
        try:
            show_notification()
        except Exception:
            import traceback
            traceback.print_exc()
    server.start(blocking=True)


if __name__ == "__main__":
    main()
