"""Initialize only JARVIS tables in the explicitly configured database."""
from pathlib import Path
from dotenv import load_dotenv
import cloud_store as db

if __name__ == '__main__':
    load_dotenv(Path(__file__).resolve().parent / '.env')
    try:
        db.init_db()
        print('JARVIS Neon database ready. Account, session, memory and history tables initialized.')
    except Exception:
        print('Database setup failed. Check the dedicated Neon connection URL, TLS, role permissions and installed packages. No credentials are displayed.')
        raise SystemExit(1)
