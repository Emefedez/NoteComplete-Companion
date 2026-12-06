<p align="center">
  <img src="docs/images/header.svg" alt="NoteComplete Companion" height="84">
</p>

<p align="center">
  <a href="https://github.com/Emefedez/NoteComplete-Companion/stargazers"><img src="https://img.shields.io/github/stars/Emefedez/NoteComplete-Companion?style=flat-square&logo=github" alt="GitHub Stars"></a>
  <a href="https://github.com/Emefedez/NoteComplete-Companion/releases"><img src="https://img.shields.io/github/v/release/Emefedez/NoteComplete-Companion?include_prereleases&style=flat-square&color=22c55e" alt="Latest Release"></a>
  <img src="https://img.shields.io/badge/Android-Native%20APK-3ddc84?style=flat-square&logo=android&logoColor=white" alt="Android Native APK">
  <a href="https://github.com/Emefedez/NoteComplete-Companion/actions/workflows/build-apk.yml"><img src="https://img.shields.io/github/actions/workflow/status/Emefedez/NoteComplete-Companion/build-apk.yml?style=flat-square&label=Android%20CI" alt="Android CI"></a>
  <a href="https://github.com/Emefedez/NoteComplete"><img src="https://img.shields.io/badge/NoteComplete-Bridge%20v1-087bff?style=flat-square" alt="NoteComplete Bridge v1"></a>
</p>

<p align="center">
  <code>Android Foreground Service</code> · <code>KivyMD Control Panel</code> · <code>Claude Code / Codex / OpenCode / Gemini</code> · <code>Euro-Office Bridge</code> · <code>Code &amp; R Runner</code> · <code>Bluetooth &amp; LAN Pairing</code> · <code>In-App Update Check</code>
</p>

# NoteComplete Companion

**The standalone Android Linux runtime & control panel for [NoteComplete](https://github.com/Emefedez/NoteComplete).**

Turns your Android phone or tablet into a local-first Linux harness for AI agents, Euro-Office conversion/templates, multi-language code execution, and R plots — usable directly by NoteComplete on the same Android device (`127.0.0.1:41239`) or by an **iPad, laptop, or desktop** over LAN, Wi-Fi Direct, Tailscale, or Bluetooth bootstrap (even in a library with no shared Wi-Fi).

---

## Screenshots

| Dashboard & Companion Service | AI Agents & Shell Providers |
| :---: | :---: |
| <img src="docs/screenshots/01-dashboard.png" alt="Dashboard" width="320"> | <img src="docs/screenshots/02-providers.png" alt="Providers" width="320"> |

| Devices & Bluetooth Pairing | Settings & In-App Updates |
| :---: | :---: |
| <img src="docs/screenshots/03-devices-bluetooth.png" alt="Devices and Bluetooth Pairing" width="320"> | <img src="docs/screenshots/04-settings-updates.png" alt="Settings and Updates" width="320"> |

---

## Install (Android APK)

1. Download the latest **`NoteComplete-Companion-v*.apk`** from [Releases](https://github.com/Emefedez/NoteComplete-Companion/releases/latest).
2. Install the APK on Android (API 26+, `arm64-v8a`).
3. Open **NoteComplete Companion** — the background Foreground Service starts automatically on port `41239` and keeps running even when you close the GUI.
4. In **Settings → Check for Updates**, you can check GitHub Releases and download newer APKs directly from inside the app.

---

## Control Panel Screens (KivyMD)

| Screen | Capabilities |
| :--- | :--- |
| **Dashboard** | Foreground Service status (Start/Stop), active sessions, paired devices, LAN/localhost endpoints, Euro-Office & Code/R status |
| **Providers** | Claude Code, Codex CLI, OpenCode, Gemini CLI, Linux Shell — detect, inspect install/login commands |
| **History** | Recent agent executions, exit codes, prompts, output logs |
| **Environment** | Linux userspace flavor (Termux / PRoot-Alpine), Python/Git/Node/R/LibreOffice versions, storage, one-tap bootstrap |
| **Terminal** | Interactive shell inside the Companion Linux workspace |
| **Devices** | 6-digit pairing code generator (5-min TTL), paired device list & revocation, Bluetooth discovery payload |
| **Settings** | Euro-Office Document Server URL, network settings, **Check for Updates** + direct APK download |

---

## API Overview (`:41239`)

- `GET /health` · `GET /environment` · `GET /providers`
- `POST /sessions` · `GET /sessions` · `POST /sessions/{id}/stop` · `DELETE /sessions/{id}`
- `GET /files` · `GET /files/content` · `PUT /files/content` · `GET /git/status`
- `POST /pair/code` · `POST /pair` · `GET /devices` · `DELETE /devices/{id}` · `GET /bluetooth/descriptor`
- `POST /code/run` · `GET /r/status` · `POST /r/eval`
- `GET /office/status` · `GET /office/template` · `POST /office/convert`
- `POST /terminal/exec` · `GET /updates/check`

---

## Development & Tests

```bash
python3 -m unittest discover -s tests -v
python3 backend/server.py
```
