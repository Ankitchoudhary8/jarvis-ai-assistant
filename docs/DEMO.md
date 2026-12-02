# Demonstration checklist

## Before the presentation

1. Run `.\Start-Jarvis.cmd -Check` from the project directory. Confirm the V11 services respond or their ports are available.
2. Run `.\Start-Jarvis.cmd -Demo`. Sign in using your JARVIS account and choose whether to enable the local controls for this session. Use one wake-word listener at a time.
3. Use public or synthetic content on screen. Prepare a short non-sensitive audio file in a normal personal Music or Downloads folder for the player test.

## Suggested sequence

| Step | Try | Expected result |
| --- | --- | --- |
| 1. Authentication and interface | Sign in to the dashboard and point out the triangular arc reactor. | Your name and the System briefing appear. Windows tray shows the matching triangular icon. |
| 2. Reminder persistence | Add “Practice viva” in **Tasks** with a time one minute ahead. Refresh or sign out and back in. | The schedule persists. At the due time the dashboard shows an alert. Dismiss it, reschedule it, or mark it complete. |
| 3. User-controlled memory | Save a harmless fact such as “I prefer Python examples”. Ask for a sample program with saved facts enabled. Then turn off saved-fact context and show the delete controls. | JARVIS accepts explicit facts, and the account owner controls their inclusion and removal. |
| 4. System monitoring | Click **Read system sensors** or select the tray's **System Diagnostics**. | CPU, memory, disk, and battery status appear. The tray check can demonstrate the 20% and 10% alert logic without draining the battery. |
| 5. Voice and file creation | Say “Hey JARVIS”, then “Create a folder named JARVIS Demo in Downloads”. Confirm the spoken challenge. Next say “Create a text file named JARVIS Demo Notes in Downloads”. | The folder and empty `.txt` file appear. Repeating the file command reports that it exists. |
| 6. Browser and desktop | Say “Open website example dot com”. With a supported browser focused, try “Open new tab”. With a blank Notepad document focused, say “Type text JARVIS demo”. | Each action requires its own confirmation. The new tab or typed text appears only in the appropriate foreground window. |
| 7. Media | Play the prepared audio from a supported player and say “Toggle playback”. | The Windows media key requests play or pause. Player support varies. |
| 8. Groq Vision | Open a non-sensitive diagram and say “Describe my screen”. | After confirmation, Groq explains the visible image. Keep the diagram available as an offline visual if the service is unavailable. |

## Repeatable checks

Run these checks from the project root.

```powershell
Push-Location frontend
npm.cmd run lint
npm.cmd run build
Pop-Location
Push-Location backend
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
Pop-Location
.\JarvisTray.ps1 -Check
.\Start-Jarvis.cmd -Check
```

The suite exercises real file creation in temporary workspace folders, authenticated API routing with a test store, task and memory behavior, voice confirmation, browser and media routing, and the native vision payload. Use the presentation steps for live microphone, foreground-window control, actual playback, and the live Groq response. Verify the Startup shortcut by signing out of Windows and signing back in after copying it to `shell:startup`.
