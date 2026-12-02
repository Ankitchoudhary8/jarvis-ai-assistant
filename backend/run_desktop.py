"""Production loopback entry point, supervised by the native Windows tray host."""
from pathlib import Path
import sys
import threading

import uvicorn


def main():
    root = Path(__file__).resolve().parents[1]
    if not (root / 'frontend' / 'dist' / 'index.html').is_file():
        raise SystemExit('Production dashboard missing. Run the release builder first.')
    # GUI-launched Python may not inherit a usable console stream.
    log_dir = root / '.runtime' / 'logs'
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / 'desktop-backend.log'
    if log_path.exists() and log_path.stat().st_size > 512 * 1024:
        log_path.replace(log_dir / 'desktop-backend.previous.log')
    log = log_path.open('a', encoding='utf-8', buffering=1)
    sys.stdout = sys.stderr = log
    from main import app
    from ambient_api import engine
    config = uvicorn.Config(app, host='127.0.0.1', port=8000, log_level='warning',
                            access_log=False, timeout_graceful_shutdown=4,
                            ws='websockets-sansio', ws_max_size=16384)
    server = uvicorn.Server(config)
    done = threading.Event()

    def watch_shutdown():
        while not done.wait(.2):
            if engine.shutting_down:
                server.should_exit = True
                return

    threading.Thread(target=watch_shutdown, daemon=True).start()
    try:
        server.run()
    finally:
        done.set()


if __name__ == '__main__':
    main()
