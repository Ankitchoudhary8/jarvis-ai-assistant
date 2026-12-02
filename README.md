# JARVIS AI Personal Assistant — reconstructed source through Phase 2F

**Snapshot status:** Reconstructed from the uploaded December 1 source export, the later current-source export, and development updates through Phase 2F. Phase 2F installation on the live PC has not been confirmed. Local runtimes, model caches, credentials, generated binaries and the Windows icon were not present in the source exports. A clean-machine build and physical voice/desktop tests are pending.

**Repository import verification:** all 124 reconstructed source and update files are included. The import re-ran 48 successful Python tests; two API test modules could not load because Groq is not installed in the import environment. A manual GitHub Actions workflow is provided for targeted tests and the frontend build; it has not been run.

# JARVIS AI Personal Assistant — Windows desktop

Private final-year project source. React/TypeScript, FastAPI, local Faster Whisper, Groq Vision, Neon PostgreSQL and native WebView2 host. The triangular 3D reactor, authenticated local desktop controls, consent-based ambient intelligence and persistent voice session are retained.

## Current release and setup

Phase 2F adds adaptive resource management. See [Phase 2F and development history](docs/PHASE2F.md) and [development log](DEVELOPMENT_PROGRESS.md). This is a source repository, not a ready-to-run installer. The existing Windows installation has its virtual environments, WebView2 runtime, local models, frontend build, credentials and startup shortcut separately. Those are intentionally not in Git. A clean-machine bootstrap has not yet been verified.

On the existing Windows workstation, launch JARVIS from its desktop shortcut or `Start-Jarvis.cmd`. Enable the background wake microphone in Ambient Intelligence, verify the owner, then say **JARVIS, wake up**. No VS Code or external browser is required for normal operation. The local production dashboard is `http://127.0.0.1:8000/dashboard/`.

For development: install the pinned dependencies in the appropriate compatible environments, configure your own local `backend/.env` (see `backend/.env.example`), install frontend packages, run tests, and build with `/dashboard/` as the asset base. The source includes `desktop/Build-Desktop.ps1` for the existing in-place Windows packaging process. Never commit `.env`, database credentials, biometric/PIN data, runtime logs or model caches.

Older setup notes below document earlier versions and may refer to the old port 5173 development workflow. The current production path above takes precedence.

---

# JARVIS AI Personal Assistant · V12.0 Ambient Personal Intelligence

A Windows personal assistant for a final-year B.Tech project. JARVIS combines an arc-reactor dashboard, authenticated chat, local speech recognition, personal reminders, system monitoring, and explicit Windows controls.

## Launch on Windows

Open PowerShell in the `jarvis-ai-assistant` folder. The project uses the installed backend and voice virtual environments, the existing frontend dependencies, and the existing `backend/.env`.

```powershell
.\Start-Jarvis.cmd -Check
.\Start-Jarvis.cmd
```

Sign in at `http://127.0.0.1:5173/`. The launcher starts or reuses the V12 backend on port 8000, the dashboard on port 5173, and the triangular reactor tray. The backend starts the Ambient supervisor. Startup logs go to `.runtime/logs`.

| Command | Purpose |
| --- | --- |
| `.\Start-Jarvis.cmd -NoBrowser -NoTray` | Start the local services only. |
| `.\Start-Jarvis.cmd -Voice` | Start the authenticated wake-word voice console. |
| `.\Start-Jarvis.cmd -Demo` | Offer the file, browser, media, desktop, and native vision controls for this voice session. The console asks before enabling local controls, and individual actions retain their confirmation prompts. |
| `.\Start-Jarvis.cmd -Voice -NoSavedFacts -NoChatHistory` | Exclude saved facts and previous chats from voice context and skip saving new voice exchanges for the session. |
| `.\StartJarvisVoice.cmd --check-auth` | Verify a previously saved voice sign-in without activating the microphone. |
| `.\Start-Jarvis.cmd -CreateStartupShortcut` | Generate a Windows logon shortcut in `.runtime`. |
| `.\Start-Jarvis.cmd -StopAmbient` | Request a local emergency stop even when the dashboard or Neon is unreachable. |

If `-Check` reports an older service on port 8000 or 5173, close the old JARVIS launcher and rerun the check. If you explicitly launched the old API from a terminal, use Ctrl+C in that terminal. The launcher leaves occupied processes untouched.

The existing `JARVIS V11 Startup.lnk` points to the current launcher and starts V12 in the background at Windows sign-in. Its filename stays stable so the upgrade uses one Windows Startup entry. On a fresh installation, `-CreateStartupShortcut` prepares a matching shortcut for the current user's Startup folder.

## Ambient Intelligence

1. Sign in with your existing JARVIS account and open **Ambient Intelligence**. Sensor permissions are off on a fresh profile.
2. Enroll an Ambient PIN by re-entering your JARVIS account password. The PIN is local to JARVIS and stored as a salted hash. For Windows Hello, open `http://localhost:5173/` and choose **Enroll Windows Hello** if the browser reports a user-verifying platform authenticator. Windows chooses the available enrolled method, such as face or PIN. [Microsoft platform authentication](https://learn.microsoft.com/en-us/windows/win32/webauthn/-webauthn-portal)
3. Enable the sensors you want. The background microphone waits locally for “Hey JARVIS” and passes speech to local Faster Whisper after activation and owner verification. The follow-up switch controls whether a new wake phrase is required for each turn. The separate interruption switch enables the existing “JARVIS stop speaking” command.
4. Use **Privacy mode**, **Guest mode**, or **Emergency stop** to pause monitoring. **Do not disturb** and quiet hours suppress proactive suggestions. After a Windows lock, a previously enabled wake detector can resume according to your setting. Owner verification and fresh webcam consent are required for personalized camera access after lock or disconnect.

The Ambient panel receives authenticated loopback WebSocket updates. Camera processing uses local OpenCV and MediaPipe. The preview switch exposes frames only to the verified local session, and visible camera status appears while capture runs. Presence and sitting are estimates and do not identify people. Activity monitoring reads the foreground executable name and Windows last-input time. The optional summary stores only daily usage and seated-estimate totals inside `.runtime/ambient`.

Ambient voice keeps a short follow-up context in memory for the active conversation. Explicitly spoken chat requests and that context use the existing Groq chat API. Ambient chat history is disabled. Saved facts are used only when the separate Ambient preference is enabled. Screen analysis requires the screen-analysis setting, an explicit request, and the existing spoken confirmation before one image is sent to Groq.

The browser microphone, Ambient worker, and Windows voice console coordinate through one Windows microphone reservation. Dashboard replies stay in text while the background microphone is enabled so browser speech cannot trigger it. Turn off the background microphone in **Ambient Intelligence** before using the manual `-Demo` voice console.

### Rebuilding the local environments

The workspace uses the existing backend interpreter and a separate Python 3.12 environment for Ambient sensors. Rebuild the environments only when needed.

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\backend\.voice-venv\Scripts\python.exe -m venv backend\.ambient-venv
.\backend\.ambient-venv\Scripts\python.exe -m pip install -r backend\requirements-ambient.txt
```

Place `hey_jarvis_v0.1.onnx`, `melspectrogram.onnx`, `embedding_model.onnx`, and `pose_landmarker_lite.task` in `.runtime/ambient-models`. Ambient uses the existing local Faster Whisper `base` cache and checks the model files with `-Check`. [openWakeWord model release](https://github.com/dscripka/openWakeWord/releases/tag/v0.5.1) [MediaPipe model bundle](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task)

## Features

| Feature | Where to use it |
| --- | --- |
| Personal briefing | Sign in and open **Command Center** to see your greeting and upcoming reminders. Toggle the briefing and reminders in **Settings**. |
| Persistent reminders | Use **Reminders** to create a task, add or change a date, mark it complete, or remove it. The backend stores timestamps in UTC and the dashboard shows device-local time. |
| Reminder delivery | Due reminders appear in the signed-in dashboard and catch up after sign-in. Enable desktop notifications from **Reminders** if your browser supports them. Dismissals are specific to your browser and account. |
| Personalized memory | Use **Memory** to add or delete facts and choose whether they are sent in Groq chat context. The separate conversation-history switch controls use and storage of chat exchanges. Explicit deletion is available for saved facts and chat history. |
| System monitor | Open **System Telemetry**, say “Check system status”, or use the tray's **System Diagnostics**. The tray gives low and critical battery alerts at 20% and 10% while unplugged. |
| Desktop voice | Run with `-Demo`, say “Hey JARVIS”, then give an explicit command. JARVIS uses a spoken challenge for actions such as file creation, browser navigation, and keyboard input. |
| Native vision | In a demo voice session, show a non-sensitive window and ask “Describe my screen”. After confirmation, one primary-display image goes directly to Groq's `qwen/qwen3.8-27b` model. [Groq vision documentation](https://console.groq.com/docs/vision) |

Reminders require an open, signed-in dashboard for on-time delivery. Your schedules survive a browser or app restart in Neon. The tray monitors battery independently of the dashboard. The project uses the existing service accounts and local speech options. Groq, Neon, and optional providers remain subject to the limits on those accounts.

## Project guide

- [Architecture and data flow](docs/ARCHITECTURE.md)
- [Demonstration and test instructions](docs/DEMO.md)
- [Viva questions](docs/VIVA.md)
- [Development progress and release verification](DEVELOPMENT_PROGRESS.md)

## V12.1 native desktop release (supersedes the V12 browser launch instructions above)

Build the update with the supplied `Complete_JARVIS_V12_1.py` from the existing workspace. It uses the installed Python environments and Node dependencies, backs up only affected files, checks regression tests and builds `.runtime/release/JARVIS-Setup.exe` and `desktop/bin/JARVIS.exe`. It does not package credentials, dependencies or databases. The installer is an in-place Windows x64 workspace upgrade, not a self-contained installer for a new computer. It uses the existing WebView2 runtime; the build may retrieve the pinned Microsoft WebView2 SDK from NuGet if absent.

After a successful installation, open JARVIS via the tray or `desktop/bin/JARVIS.exe`. At first use, sign in and verify the owner in Ambient, then enable Background wake-word microphone. Leave the native dashboard minimized or closed: the host and backend keep running. Say **JARVIS, wake up**; after the spoken local status report, speak commands without a wake word. Say **JARVIS, go to sleep** for standby or **JARVIS, shut down** to exit. The privacy mode and Windows lock suspend capture. Existing owner-verification expiry and authenticated action confirmations still apply; local diagnostic commands remain available while active without a cloud account. No claim of biometric identity is made from webcam presence alone.

The current-user Startup shortcut launches the native host in background mode after Windows sign-in. Reboot/sign-in, real microphone, webcam, speech and owner verification require physical tests. If another service occupies port 8000, the native host refuses to kill it. Inspect `.runtime/logs/native-desktop.log` and `.runtime/logs/desktop-backend.log` for local startup problems. Do not share logs containing personal data.
