# JARVIS development progress

## Milestone 1 · V10.1 audit and stabilization

Completed on 1 December 2026.

- Audited the React dashboard, FastAPI entry point, account-scoped Neon store, current Windows voice client and startup scripts in `jarvis-ai-assistant`. The parent workspace contains duplicate startup files. This work targets the requested nested project.
- Fixed the dashboard's React hook lifecycle and lint errors. The earlier task refresh could abort unrelated requests, and two panels assigned callback refs during render.
- Wired `StartJarvisVoice.cmd` to the authenticated V10.1 client. It accepts explicit feature flags and returns the voice client's exit code.
- Added seven file-management regression tests covering real creation in temporary workspace directories, Downloads defaulting, exclusive file creation, rejected destinations, confirmation, disabled controls and session revalidation.
- Backed up the four changed source files in `.backups/milestone-1-20261201-131116-074`.

### Verification

- Frontend lint passed with zero errors and warnings. TypeScript and the Vite production build passed.
- All 36 top-level backend Python files parsed. FastAPI imported with the backend interpreter. API smoke checks returned HTTP 200 for `/health` and 401 for unauthenticated `/auth/me`.
- V10.1 voice CLI help ran with the workspace voice interpreter. All seven file-management tests passed.
- All six existing PowerShell scripts parsed. The tray uses the Windows information icon and its legacy wake script opens the dashboard.

## Milestone 2 · Proactive assistance and persistent scheduling

- Added date validation, UTC conversion and rescheduling to the existing account-scoped task store. The existing task schema supports the new flow without a migration.
- Added a personalized dashboard briefing, upcoming and overdue reminders, per-browser dismissal and optional desktop notifications with generic notification text. Alert checks run while the user is signed in and resume on return to the dashboard.
- Added separate controls for saved-fact context and chat history. Both chat endpoints honor the controls. Existing facts and history remain manageable through their explicit delete actions.
- Backed up affected sources in `.backups/milestone-2-20261201-131359-854`.

### Verification

- All 12 tests passed, including the seven file-management regressions. Frontend lint and production build passed.
- Local ports 8000 and 5173 respond. The backend currently listening on 8000 reports the previous API version. A direct, read-only Neon connection from the workspace shell was denied by the environment.

## Milestone 3 · V11 integration and release verification

- Added a version-aware launcher for the loopback API, dashboard, tray, and optional voice console. The demo preset enables the existing voice features only after the session opt-in and retains the spoken approvals. The launcher detects occupied ports and leaves their processes alone.
- Added an authenticated system monitor and a multi-resolution triangular reactor icon. The tray polls Windows battery state and warns at 20% and 10% when unplugged.
- Added per-session voice privacy flags and a saved-authentication check that exits without activating the microphone. The existing Windows Credential Manager target and Groq vision model remain in use.
- Generated `.runtime/JARVIS V11 Startup.lnk` and verified its command, working directory and background mode. Startup logs now stay inside the workspace.
- Added the [README](README.md), [architecture and sequence diagrams](docs/ARCHITECTURE.md), [demonstration checklist](docs/DEMO.md) and [viva questions](docs/VIVA.md).
- Backed up the revised source files in `.backups/milestone-3-20261201-131734-809`. The dashboard reactor artwork, the `.env` file, and the existing Neon data were preserved.

### Verification

- All 21 automated tests passed. They cover file creation and overwrite prevention, session and memory behavior with test data, schedule validation, speech-window behavior, and approved browser, media, desktop, and vision routing. Frontend lint and the production build passed.
- V11 FastAPI served HTTP 200 on an independent loopback port. Port 5173 served the V11 dashboard. The launcher detected the older backend on port 8000 and reported the conflict.
- Windows loaded the custom icon at 16, 24, 32, 48, and 64 pixels. Battery threshold fixtures and live system diagnostics passed. Windows reported a microphone input device, and the cached Whisper model ran an offline inference.
- The native `qwen/qwen3.8-27b` text-and-image request format passed tests. Direct network access to Neon and Groq was unavailable in the workspace session. [Groq model documentation](https://console.groq.com/docs/model/qwen/qwen3.8-27b)

### Remaining at the end of milestone 3

- Close the previous backend on port 8000 before starting the integrated V11 stack on its normal ports.
- Verify a real account sign-in and schedule round trip against the configured Neon database, and test an approved live vision request against Groq.
- Verify a spoken wake word and command, browser launch, media playback, desktop input, and tray display in the interactive Windows session. The test environment denied Windows speech synthesis for a spoken fixture.
- Copy the generated shortcut into the Windows Startup folder and verify a logon. This is outside the project workspace.

## Milestone 4 · Final release verification

Completed on 1 December 2026.

| Check | Result |
| --- | --- |
| Backend upgrade | Verified that PID 25192 ran `uvicorn main:app` from this workspace, owned loopback port 8000, reported JARVIS API 2.0.0, and had no established connections on that port. Stopped that listener and used the release launcher to start V11. `GET /` returned HTTP 200 and version `11.0.0`. |
| Frontend and launcher | The launcher reused the V11 frontend on 5173. A repeat launch reused the same backend and frontend PIDs and skipped a second tray launch. Both loopback services and the tray were still running at handover. |
| Neon and JARVIS authentication | Established a TLS connection, ran `SELECT 1`, and verified registration, login, bearer authorization, logout, and token revocation with a generated test identity in one rolled-back transaction. The running backend then rejected that identity after a real Neon lookup. No saved voice sign-in was present in this Windows session. |
| Reminders and memory | Used the real Neon store to create, list, reschedule, complete, and delete a test reminder, and to add, list, and delete a test memory. Rolled back the synthetic records. |
| Groq Vision | The existing native Qwen 3.8 27B worker correctly identified a blue triangle and a red square in a generated image. The test used no desktop screenshot. |
| Local files and browser | Created real files and folders from natural-language commands in temporary workspace directories and verified overwrite protection. The native HTTPS launch opened the test page in Edge. |
| Media and desktop | Windows accepted the native launch of a silent temporary WAV. Tests covered real WAV discovery, media confirmation, media-key routing and literal desktop input. Playback and foreground key effects were not observed. |
| System monitor and tray | Authenticated live system sensor reads passed. The tray process held its singleton mutex, the triangular asset loaded from Windows at five sizes, and the 20% and 10% simulated thresholds passed. The notification area was unavailable to the inspection tool. |
| Windows startup | Installed and verified one current-user `JARVIS V11 Startup.lnk`. The shortcut points to the workspace launcher in background mode. A Windows logon was not performed. |
| Regression and warnings | All 22 Python tests passed with deprecation warnings treated as errors. ESLint, TypeScript, the Vite build and PowerShell parsing passed. V11 backend logs showed no warning or error entries during verification. |

The launcher now checks the existing tray mutex before starting the tray. API tests use HTTPX's ASGI transport to avoid the deprecated Starlette test adapter. Source backups are in `.backups/release-verification-20261201-141145-400`.

### Checks requiring the interactive Windows session

- Sign in with the demonstration account and observe a due reminder banner or approve browser notifications if needed.
- Enable the microphone, speak the wake word and a command, and give the app's spoken confirmation. Verify foreground browser shortcuts, desktop input and actual media playback.
- Confirm the triangular icon in the notification area and observe startup after the next Windows sign-in. A physical low-battery notification was not induced.

## Milestone 5 · Cinematic React HUD

Completed on 1 December 2026.

- Redesigned sign-in, registration, and the authenticated workspace around the original triangular reactor. The HUD adds rotating rings, particles, a short entrance animation, status-driven lighting, fullscreen presentation, and responsive module navigation. Orbitron is bundled locally with its license. [Orbitron source](https://github.com/google/fonts/tree/main/ofl/orbitron)
- Connected conversation rendering to the existing `/chat/stream` endpoint. Partial replies render as they arrive, speech starts after a reply is complete, and explicit memory commands and Windows approvals retain their original routes.
- Added a Web Audio waveform that samples microphone amplitude while listening. It releases its stream and audio context when listening ends. Reduced-motion preferences disable the decorative animations and lower waveform sampling frequency.
- The telemetry panel reads CPU, RAM, battery, backend, and model status from existing V11 endpoints. It refreshes while the dashboard is visible and shows unavailable readings explicitly. Upcoming and completed reminders share the reminder module's authenticated task data. Recent activity comes from actions in the current dashboard session.
- Retained the existing Windows voice-console handoff for native Groq Vision, file creation, foreground shortcuts, and global media controls. The Media Center also plays user-selected audio locally in the browser.
- Backed up all affected source files in `.backups/cinematic-hud-20261201-143335-953`. The backend and provider configuration were preserved.

### Verification

- TypeScript checks, ESLint, the Vite production build, and all 22 backend regression tests passed.
- Local Chrome rendered the live sign-in and registration screens and showed the expected rejection for a deliberately invalid login. An isolated signed-in fixture exercised status changes, incremental streaming, live Web Audio sampling from a virtual microphone, Windows approval routing, memory, module navigation, fullscreen entry and exit, and reduced motion.
- Reviewed desktop, tablet, and mobile captures. Removed the square edge around the reactor and fixed overlapping mobile navigation. Captures are in `.runtime/hud-qa-ih4iky`.
- Opened the redesigned site through the V11 launcher at `http://127.0.0.1:5173/`. The launcher reused the existing backend, frontend, and tray. Release preflight passed.

## Milestone 6 · V12 Ambient Personal Intelligence

Completed on 1 December 2026. The workspace initially reported API version 11.0.0. V12 builds on that release and the existing cinematic HUD.

- Added a Windows Ambient supervisor with separate local voice and camera workers. Sensors are off on a new profile. The voice worker uses openWakeWord and the cached Faster Whisper model for “Hey JARVIS,” bounded follow-up turns, and opt-in spoken interruption. The browser, voice console, and Ambient worker share a Windows microphone reservation. Dashboard speech is suppressed while the background microphone is enabled.
- Added optional foreground executable and idle-time tracking, context suggestions, due-reminder awareness, and wellness reminders. The camera estimates anonymous presence and posture locally. The verified browser can preview it after granting session-specific consent. Optional local wellness summaries store daily duration totals. Camera frames and landmarks stay in memory.
- Added owner verification with a session-bound Windows Hello platform credential or a local Ambient PIN. Added privacy, guest and do-not-disturb modes, quiet hours, cooldowns, lock detection, and a dashboard and launcher emergency stop. Lock releases the owner grant and camera consent. The background wake listener can resume according to its setting and still requires owner verification before accepting a command.
- Integrated the Ambient HUD module and authenticated loopback WebSocket into the existing dashboard and launcher. Native Groq Vision keeps the existing explicit request and spoken confirmation. The existing Neon configuration, account authentication, and triangular reactor were carried forward.
- Backed up affected existing files in `.backups/ambient-v12-20261201-155541-251`. The sensor worker runs in `backend/.ambient-venv` on Python 3.12 alongside the existing backend interpreter.

### Verification

- All 34 Python regression tests passed, including the original 22. Automated tests cover lock and resume policy, privacy, guest mode, emergency stop, two-session camera consent, reminder context and cooldowns, PIN and Hello options, and authenticated WebSocket access. A fixture child verified real process start, stop, and restart without using devices. A Windows named mutex check verified exclusive microphone reservation without opening the audio input.
- openWakeWord and Faster Whisper ran locally on synthetic audio. MediaPipe ran locally on a blank image and returned no person; it emitted an upstream LiteRT sparsity warning and completed inference. The live API rejected an invalid synthetic WebSocket credential.
- TypeScript, ESLint, the Vite production build, and release preflight passed. Chrome rendered the live sign-in and registration screens and rejected a deliberately invalid login. An isolated signed-in fixture exercised the Ambient controls, dashboard speech suppression during background listening, existing modules, Web Audio with a virtual input, and responsive layouts. Fixture readings were only used in the isolated browser. Local captures are in `.runtime/hud-qa-8lHGHH`.
- The release launcher served API version `12.0.0` on port 8000 and the V12 dashboard on port 5173. The existing current-user Startup shortcut still targets the workspace launcher in background mode. Preflight confirmed model assets; no live sensor was enabled.

### Interactive verification pending

- Grant microphone access and speak “Hey JARVIS,” a follow-up, and the interruption phrase. Observe the shared speaker and microphone in a real room.
- Grant webcam access, verify the visible capture indicator and preview, then leave and return to the desk. Observe presence and posture estimates under normal lighting.
- Enroll and verify an owner credential in the interactive account. Test Windows Hello face verification on supported enrolled hardware and verify the Ambient PIN fallback. Check real lock, unlock, and a subsequent Windows sign-in. The lock policy and shortcut target were tested separately.

## V12.1 integration patch — source review and cross-platform tests

- Preserved Codex's persistent voice session, exact activation grammar, local diagnostics, native WebView2 tray host and setup source. Completed missing production Python entrypoint and dashboard base path; the native window uses the same loopback origin for API and WebSocket calls.
- Native desktop launch replaces legacy browser/Vite defaults. Legacy SmartStartup, wake and voice launchers forward to the single native supervisor. Desktop backend writes local bounded startup logs, binds only to 127.0.0.1, and shuts down upon an explicit supervisor shutdown request.
- Added a fallback to offline Whisper if an English Windows wake recognizer is unavailable; microphone consent is still required. Explicit reactivation obtains a fresh diagnostic report. Local status commands do not require a cloud request. Privacy, owner verification, action confirmations, session expiry and lock safeguards are unchanged.
- The ambient UI now reports actual active/standby state and available diagnostic readings, without launching a second microphone stream. The original triangular reactor asset is not replaced.
- 25 regression tests passed in the Linux review environment (7 diagnostics, 3 persistent voice, 7 file management, 8 voice integration); Python AST syntax check passed for all exported Python sources. The API/ambient full test modules cannot import Groq in this environment. The source export does not include frontend node_modules, reactor JPEG, icon, Python environments or Windows SDK/runtime files; native build, full regression, frontend lint/build, live Neon/Groq, physical audio, WebView2, startup and installer are not verified here. The update script gates activation on the local test/build results.


## Phase 2F

# Phase 2F — Adaptive Resource Management

The resource policy samples local CPU, available/total memory and battery every five seconds. It changes only JARVIS-owned optional work, never closes other apps or changes OS power plans. The microphone's permissions, active session and Whisper profile are unchanged. Optional webcam processing starts below normal Windows process priority; the microphone retains normal priority.

## Modes

Open **Ambient Intelligence → Adaptive performance** after owner verification. Balanced is the default. Gaming limits the reactor and periodic diagnostic workload; Performance permits higher rendering quality only under normal pressure and AC power (battery state can be unknown on desktops). All modes reduce optional work under high pressure. No mode disables continuous voice listening.

| Level | Threshold (any) | Optional work |
|---|---|---|
| Critical | RAM ≥90%, available RAM <1.5 GiB, CPU ≥95% | Low graphics, periodic diagnostics every 60 s |
| Elevated | RAM ≥82%, available RAM <2.5 GiB, CPU ≥80% | Low graphics, diagnostics every 45 s |
| Normal | Below those limits | Balanced/Performance as selected, 30 s diagnostics |

Recovery requires three consecutive lower-pressure samples. Gaming and unavailable readings select low graphics. Battery operation also selects low graphics. Renderer targets: low 8 idle / 15 busy FPS at up to 0.75× device pixel ratio cap, balanced 15/24 at 1/1.25×, high 24/30 at 1.5×. Actual FPS depends on the machine. Hidden rendering still pauses. Wake-up and explicit system queries remain immediate relative to the original code; periodic alerts can take up to the diagnostic interval.

## Recorded development history

- V12.0: local ambient listening, presence/posture estimates, permission controls.
- V12.1: standalone Windows WebView2 host, background services and persistent active mode.
- V12.2: procedural 3D reactor.
- V12.3 Phase 1: dashboard voice state synchronization and permanent listening.
- Phase 1.1: local system query and timing diagnostics.
- Phase 2A: bounded 3D rendering. Phase 2B/C: resource profiling and parent-child process investigation.
- Phase 2D: bounded speech output and shorter briefing.
- Phase 2E: Base CPU INT8 Whisper benchmark (four synthetic commands matched in all three profiles; median default 0.450 s, 2 threads 0.560 s, 4 threads 0.436 s). Four-thread profile installed; sustained live microphone performance not yet proven.
- Phase 2F: adaptive graphics and diagnostic cadence, owner-controlled mode, low-priority optional camera.

## Tests / limitations

48 targeted Python tests passed in the source reconstruction environment, including six new resource-policy tests and existing voice, speech, file and diagnostic tests. Standalone TypeScript renderer compilation passed. Full API tests requiring Groq and the full production build were not run here; the Windows update runs the regression suite and frontend lint/build. No physical microphone, battery, or Windows installer measurements were performed here. There is no claim of measured RAM savings or guaranteed response time.

For acceptance on Windows: select each mode while active; check the display reflects the selected policy; give multiple commands without the wake word; ensure privacy/lock controls still work; compare identical workload with the resource profiler.

Phase 3 (automatic recovery), broader autonomous execution and final clean-machine installation are not complete.
