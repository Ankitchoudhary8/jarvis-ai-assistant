# Viva questions and answers

1. **Why are there separate dashboard, API, and voice processes?** The dashboard presents state and requests approval, the API owns authentication and persistence, and the voice process accesses the microphone and Windows controls in the interactive session.
2. **Where is speech recognition performed?** The installed Faster Whisper base model transcribes command audio locally. JARVIS sends chat text to Groq when a conversational request needs the model.
3. **How does the system interpret a file command?** A deterministic parser extracts the action, name, and permitted destination. The voice client confirms the request, revalidates the session, and creates the file or folder using an exclusive operation.
4. **How does a reminder persist?** A scheduled task belongs to the signed-in user in Neon Postgres. The API normalizes its timestamp to UTC. The dashboard displays it in the device's local time and checks for due tasks while signed in.
5. **What happens if the dashboard is closed when a task is due?** The scheduled row remains in Neon. At the next sign-in the dashboard detects overdue tasks and can show them again according to the browser's dismissal settings.
6. **How can a user control personalization?** Users explicitly add and delete facts. The dashboard offers separate switches for including saved facts and for saving and using chat history. Voice sessions offer equivalent launch flags.
7. **How do you prevent one account from reading another's tasks?** The API resolves the bearer token to an account ID and includes that ID in reads and writes. A task's numeric ID alone provides no access.
8. **How is a password or session token stored?** Passwords use salted PBKDF2-HMAC-SHA256. Sessions use token digests. Optional automatic voice sign-in uses Windows Credential Manager after user choice.
9. **What makes Groq Vision multimodal?** The request contains both a text prompt and an image input. The model processes the primary-screen image after explicit approval, and the voice client reads the returned explanation.
10. **How does JARVIS avoid acting on a model's suggestion?** Local actions enter through explicit parsers and approved routes. The voice and API clients validate their action boundaries, confirmations, and session before execution.
11. **How do you handle battery alerts?** The tray reads Windows power state every 30 seconds. It warns once when the battery reaches each configured level on discharge and resets after charging resumes.
12. **How did you verify the system?** Tests cover temporary filesystem operations, API authentication and scope, reminder validation, memory preferences, and command routing. Live hardware and service checks use an interactive Windows session and the configured service accounts.
