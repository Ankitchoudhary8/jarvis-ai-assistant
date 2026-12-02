from pathlib import Path
from dotenv import load_dotenv
import advanced
if __name__ == '__main__':
    load_dotenv(Path(__file__).resolve().parent/'.env',override=True)
    try:
        advanced.init_tasks()
        print('Phase 7 tasks table ready. Existing accounts, memories and history unchanged.')
    except Exception:
        print('Phase 7 setup failed. Check Neon connectivity and permissions; no credentials displayed.')
        raise SystemExit(1)
