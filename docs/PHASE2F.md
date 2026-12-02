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
