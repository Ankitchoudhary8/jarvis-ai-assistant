"""Bounded local speech output; no audio or message logging."""
import time
from datetime import datetime, timedelta, timezone

SPEECH_TIMEOUT = 20.0


def brief_system(readings, now=None):
    hour = (now or datetime.now(timezone(timedelta(hours=5, minutes=30)))).hour
    greeting = 'Good morning' if hour < 12 else 'Good afternoon' if hour < 17 else 'Good evening'
    parts = [greeting + ', sir']
    for name, value in [('CPU', readings.get('cpu_percent')), ('RAM', (readings.get('memory') or {}).get('percent')), ('Battery', (readings.get('battery') or {}).get('percent')), ('Storage used', (readings.get('disk') or {}).get('percent'))]:
        parts.append(f'{name} {value:.0f} percent' if isinstance(value, (int, float)) else f'{name} unavailable')
    if (readings.get('battery') or {}).get('plugged') is True:
        parts.append('Plugged in')
    parts.append('Ready for your next command')
    return '. '.join(parts) + '.'


def short_speech(text, preview):
    # Existing preview strips links and markup. Avoid referring to a hidden terminal.
    clean = preview(text, limit=300).replace('The full response is in your terminal.', 'Ask for more details.').replace('The full response is available in your terminal, sir.', 'No short spoken response is available.')
    words = clean.split()
    if len(words) > 38:
        clean = ' '.join(words[:34]).rstrip(' ,;:-.') + '. Ask for more details.'
    return clean


def wait_speech(process, stopped, wait, clock=time.monotonic, timeout=SPEECH_TIMEOUT):
    deadline = clock() + timeout
    while True:
        if stopped():
            return 'interrupted'
        code = process.poll()
        if code is not None:
            return 'completed' if code == 0 else 'failed'
        if clock() >= deadline:
            return 'timeout'
        wait(.05)
