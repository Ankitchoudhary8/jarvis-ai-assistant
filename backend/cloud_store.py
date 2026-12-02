"""Account-scoped PostgreSQL storage; all queries are parameterized."""
import hashlib
import hmac
import os
import secrets
import ssl
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit, unquote

SESSION_HOURS = 12
ITERATIONS = 600_000

class DatabaseUnavailable(Exception):
    pass


def connect():
    import pg8000.dbapi
    import certifi
    url = urlsplit(os.environ.get('JARVIS_DATABASE_URL', ''))
    if url.scheme not in ('postgresql', 'postgres') or not url.hostname or not url.username or not url.password or not url.path.strip('/'):
        raise DatabaseUnavailable('Configure JARVIS_DATABASE_URL in backend/.env.')
    # Enforce certificate and hostname verification irrespective of URL sslmode.
    tls = ssl.create_default_context(cafile=certifi.where())
    return pg8000.dbapi.connect(user=unquote(url.username), password=unquote(url.password),
        host=url.hostname, port=url.port or 5432, database=unquote(url.path.lstrip('/')),
        ssl_context=tls, timeout=15)


@contextmanager
def transaction():
    conn = None
    try:
        conn = connect()
        cur = conn.cursor()
        yield cur
        conn.commit()
    except (ValueError, DatabaseUnavailable):
        if conn: conn.rollback()
        raise
    except Exception as exc:
        if conn: conn.rollback()
        raise DatabaseUnavailable('Database request failed; check configuration and connectivity.') from exc
    finally:
        if conn: conn.close()

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS jarvis_users (id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE,
       display_name TEXT NOT NULL, password_hash TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now())""",
    """CREATE TABLE IF NOT EXISTS jarvis_sessions (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES jarvis_users(id) ON DELETE CASCADE,
       expires_at TIMESTAMPTZ NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS jarvis_memories (id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
       user_id TEXT NOT NULL REFERENCES jarvis_users(id) ON DELETE CASCADE, fact TEXT NOT NULL,
       created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(user_id, fact))""",
    """CREATE TABLE IF NOT EXISTS jarvis_messages (id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
       user_id TEXT NOT NULL REFERENCES jarvis_users(id) ON DELETE CASCADE,
       role TEXT NOT NULL CHECK(role IN ('user','assistant')), content TEXT NOT NULL,
       created_at TIMESTAMPTZ NOT NULL DEFAULT now())""",
    """CREATE TABLE IF NOT EXISTS jarvis_imports (user_id TEXT PRIMARY KEY REFERENCES jarvis_users(id) ON DELETE CASCADE,
       imported_at TIMESTAMPTZ NOT NULL DEFAULT now())""",
    "CREATE INDEX IF NOT EXISTS jarvis_messages_owner_idx ON jarvis_messages(user_id,id)",
    "CREATE INDEX IF NOT EXISTS jarvis_sessions_owner_idx ON jarvis_sessions(user_id)",
)

def init_db():
    with transaction() as c:
        for sql in SCHEMA: c.execute(sql)


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, ITERATIONS)
    return f'{salt.hex()}:{digest.hex()}'


def verify_password(password, encoded):
    try:
        salt, _ = encoded.split(':', 1)
        return hmac.compare_digest(hash_password(password, bytes.fromhex(salt)), encoded)
    except (ValueError, TypeError):
        return False


def token_digest(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def register(email, name, password):
    email = email.strip().lower(); name = name.strip()
    if not name or not email or len(email)>254 or email.count('@') != 1 or not all(email.split('@')) or any(ch.isspace() for ch in email):
        raise ValueError('Enter a valid email and display name.')
    if not 12 <= len(password) <= 128: raise ValueError('Use a password of 12–128 characters.')
    uid = secrets.token_hex(16)
    with transaction() as c:
        c.execute('INSERT INTO jarvis_users(id,email,display_name,password_hash) VALUES (%s,%s,%s,%s) ON CONFLICT(email) DO NOTHING RETURNING id', (uid,email,name,hash_password(password)))
        if c.fetchone() is None: raise ValueError('Unable to register with that email.')
    return {'id':uid,'email':email,'display_name':name}


def authenticate(email, password):
    with transaction() as c:
        c.execute('SELECT id,email,display_name,password_hash FROM jarvis_users WHERE email=%s',(email.strip().lower(),))
        row=c.fetchone()
    # Perform a hash even for unknown users.
    valid = verify_password(password,row[3] if row else '00'*16+':'+'00'*32)
    return dict(zip(('id','email','display_name'),row[:3])) if row and valid else None


def create_session(user):
    token=secrets.token_urlsafe(32)
    with transaction() as c:
        c.execute('DELETE FROM jarvis_sessions WHERE expires_at <= now()')
        c.execute('INSERT INTO jarvis_sessions(token_hash,user_id,expires_at) VALUES (%s,%s,%s)', (token_digest(token),user['id'],datetime.now(timezone.utc)+timedelta(hours=SESSION_HOURS)))
    return token


def session_user(token):
    digest=token_digest(token)
    with transaction() as c:
        c.execute('SELECT u.id,u.email,u.display_name FROM jarvis_users u JOIN jarvis_sessions s ON s.user_id=u.id WHERE s.token_hash=%s AND s.expires_at>now()', (digest,))
        row=c.fetchone()
    return {**dict(zip(('id','email','display_name'),row)), 'session':digest} if row else None


def revoke(session):
    with transaction() as c: c.execute('DELETE FROM jarvis_sessions WHERE token_hash=%s',(session,))


def add_memory(uid,fact):
    fact=fact.strip()
    if not 1<=len(fact)<=500: raise ValueError('Memory must be 1 to 500 characters.')
    with transaction() as c:
        c.execute('INSERT INTO jarvis_memories(user_id,fact) VALUES (%s,%s) ON CONFLICT(user_id,fact) DO NOTHING',(uid,fact))
        c.execute('SELECT id,fact,created_at FROM jarvis_memories WHERE user_id=%s AND fact=%s',(uid,fact))
        return dict(zip(('id','fact','created_at'),c.fetchone()))


def list_memories(uid):
    with transaction() as c:
        c.execute('SELECT id,fact,created_at FROM jarvis_memories WHERE user_id=%s ORDER BY id',(uid,))
        return [dict(zip(('id','fact','created_at'),r)) for r in c.fetchall()]


def delete_memory(uid,mid):
    with transaction() as c:
        c.execute('DELETE FROM jarvis_memories WHERE user_id=%s AND id=%s RETURNING id',(uid,mid))
        return c.fetchone() is not None


def clear_memories(uid):
    with transaction() as c: c.execute('DELETE FROM jarvis_memories WHERE user_id=%s',(uid,))


def save_exchange(uid,message,reply):
    with transaction() as c:
        for role,content in [('user',message),('assistant',reply)]:
            c.execute('INSERT INTO jarvis_messages(user_id,role,content) VALUES (%s,%s,%s)',(uid,role,content))


def recent_history(uid,limit=20):
    limit=max(1,min(int(limit),200))
    with transaction() as c:
        c.execute('SELECT role,content FROM jarvis_messages WHERE user_id=%s ORDER BY id DESC LIMIT %s',(uid,limit))
        return [dict(zip(('role','content'),r)) for r in reversed(c.fetchall())]


def clear_history(uid):
    with transaction() as c: c.execute('DELETE FROM jarvis_messages WHERE user_id=%s',(uid,))


def import_legacy(uid,facts,messages):
    with transaction() as c:
        c.execute('INSERT INTO jarvis_imports(user_id) VALUES (%s) ON CONFLICT(user_id) DO NOTHING RETURNING user_id',(uid,))
        if c.fetchone() is None: raise ValueError('This account already imported local data.')
        for fact,created in facts:
            c.execute('INSERT INTO jarvis_memories(user_id,fact,created_at) VALUES (%s,%s,%s) ON CONFLICT(user_id,fact) DO NOTHING',(uid,fact,created))
        for role,content,created in messages:
            c.execute('INSERT INTO jarvis_messages(user_id,role,content,created_at) VALUES (%s,%s,%s,%s)',(uid,role,content,created))
