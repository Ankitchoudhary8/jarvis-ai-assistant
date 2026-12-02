"""Explicit, one-time-per-account migration from local SQLite; never modifies source."""
from pathlib import Path
from getpass import getpass
import sqlite3
from datetime import datetime, timezone
from dotenv import load_dotenv
import cloud_store as db


def main():
    root = Path(__file__).resolve().parent
    load_dotenv(root / '.env')
    source = root / 'jarvis_memory.db'
    if not source.is_file():
        print('Local memory database not found; nothing imported.'); return
    email = input('Email of your JARVIS account: ').strip()
    user = db.authenticate(email, getpass('Account password: '))
    if not user:
        print('Invalid account credentials; nothing imported.'); return
    # Read-only connection; no changes to legacy database.
    with sqlite3.connect(source.as_uri()+'?mode=ro', uri=True) as conn:
        facts = conn.execute('SELECT fact,created_at FROM memories ORDER BY id').fetchall()
        messages = conn.execute('SELECT role,content,created_at FROM conversations ORDER BY id').fetchall()
    def utc(value):
        return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
    facts = [(fact,utc(ts)) for fact,ts in facts]
    messages = [(role,content,utc(ts)) for role,content,ts in messages]
    print(f'Will copy {len(facts)} facts and {len(messages)} messages into the Neon account {user["email"]}.')
    print('Personal data will leave this computer and be stored in your configured cloud database. Local data remains untouched.')
    if input('Type IMPORT to proceed: ') != 'IMPORT':
        print('Cancelled.'); return
    db.import_legacy(user['id'],facts,messages)
    print('Import complete. Sign out and sign in to refresh your dashboard.')

if __name__ == '__main__':
    try: main()
    except ValueError as exc: print(str(exc)); raise SystemExit(1)
    except Exception: print('Import failed. Check configuration and database access. No credentials are displayed.'); raise SystemExit(1)
