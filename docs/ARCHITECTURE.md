# JARVIS V11 architecture

```mermaid
flowchart LR
    subgraph PC[Windows workstation]
        Launcher[PowerShell launcher]
        Dashboard[React and Vite dashboard]
        API[FastAPI on loopback]
        Voice[Whisper voice client]
        Tray[Windows tray and battery monitor]
        Vault[Windows Credential Manager]
        Desktop[Allowlisted Windows actions]
        Launcher --> Dashboard
        Launcher --> API
        Launcher --> Tray
        Dashboard -->|Bearer session| API
        Voice -->|Bearer session| API
        Voice -.->|Optional saved sign-in| Vault
        Voice -->|Explicit voice confirmation| Desktop
        API -->|Session-bound dashboard approval| Desktop
    end
    API -->|TLS, parameterized SQL| Neon[(Neon Postgres)]
    API -->|Chat context according to settings| Groq[Groq]
    Voice -->|One approved image and prompt| GroqVision[Groq Qwen 3.8 27B Vision]
```

The backend authenticates requests and uses the signed-in account ID for task, history, and memory queries. A bearer session expires after 12 hours and can be revoked by signing out. Passwords use salted PBKDF2-HMAC-SHA256. The database stores session token digests. The frontend keeps its session in memory for the signed-in page.

The dashboard uses the existing Vite development server on `127.0.0.1:5173`. The Python API listens on `127.0.0.1:8000` with the existing host and browser-origin restrictions. The app keeps local model and desktop operations in the voice process. Whisper runs locally. Vision sends an approved image to the configured native multimodal Groq model. No local OCR dependency is used.

## Reminder lifecycle

```mermaid
sequenceDiagram
    actor User
    participant Dashboard
    participant API as FastAPI
    participant DB as Neon Postgres
    User->>Dashboard: Add task and choose local reminder time
    Dashboard->>API: Submit authenticated task with UTC timestamp
    API->>DB: Validate and save account-owned schedule
    DB-->>API: Return persisted task
    API-->>Dashboard: Display saved reminder
    Dashboard->>Dashboard: Compare current time with stored due time
    Dashboard-->>User: Show due reminder and optional notification
    User->>Dashboard: Dismiss, reschedule, or complete
    Note over Dashboard,DB: Dismissal is local to the browser. Schedule edits and completion sync to Neon.
```

## Desktop action lifecycle

```mermaid
flowchart LR
    Mic[Wake word and audio] --> Whisper[Local Whisper transcription]
    Whisper --> Intent[Explicit command parser]
    Intent --> Approval[Opt-in and spoken challenge]
    Approval --> Session[Verify session and desktop]
    Session --> Guard[Validate destination, window, or action]
    Guard --> Action[Perform one approved operation]
    Approval -->|Cancel or timeout| Stop[End request]
```

For file creation, the parser restricts destinations to normal Documents, Downloads, and Desktop paths. The writer uses exclusive creation so an existing file cannot be replaced. For keyboard and browser input, the client rechecks the foreground window before applying a shortcut or input sequence. The tray uses native Windows power status for background battery checks.
