"""Phase 7 features. No arbitrary file access, shell execution or external URL input."""
import base64
import binascii
import io
from datetime import datetime, timezone
import httpx
import cloud_store as db

TASK_SCHEMA = '''CREATE TABLE IF NOT EXISTS jarvis_tasks (
 id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 user_id TEXT NOT NULL REFERENCES jarvis_users(id) ON DELETE CASCADE,
 title TEXT NOT NULL, due_at TEXT, completed INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0,1)),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now())'''


def init_tasks():
    with db.transaction() as c:
        c.execute(TASK_SCHEMA)
        c.execute('CREATE INDEX IF NOT EXISTS jarvis_tasks_owner_idx ON jarvis_tasks(user_id,id)')


def task_row(row):
    out = dict(zip(('id','title','due_at','completed'),row))
    out['completed'] = bool(out['completed'])
    return out


def list_tasks(uid):
    with db.transaction() as c:
        c.execute('SELECT id,title,due_at,completed FROM jarvis_tasks WHERE user_id=%s ORDER BY completed,id DESC',(uid,))
        return [task_row(row) for row in c.fetchall()]


def normalize_due(due):
    if due is None:
        return None
    try:
        dt = datetime.fromisoformat(due.replace('Z', '+00:00'))
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        pass
    raise ValueError('Use a valid reminder date with timezone.')


def create_task(uid,title,due):
    title=title.strip()
    if not 1<=len(title)<=200: raise ValueError('Enter a task title (1–200 characters).')
    due = normalize_due(due)
    with db.transaction() as c:
        c.execute('SELECT id FROM jarvis_users WHERE id=%s FOR UPDATE', (uid,))
        c.execute('SELECT COUNT(*) FROM jarvis_tasks WHERE user_id=%s',(uid,))
        if c.fetchone()[0]>=200: raise ValueError('Task limit reached. Delete some old tasks.')
        c.execute('INSERT INTO jarvis_tasks(user_id,title,due_at) VALUES (%s,%s,%s) RETURNING id,title,due_at,completed',(uid,title,due))
        return task_row(c.fetchone())


def complete_task(uid,tid,done):
    with db.transaction() as c:
        c.execute('UPDATE jarvis_tasks SET completed=%s WHERE user_id=%s AND id=%s RETURNING id,title,due_at,completed',(int(done),uid,tid))
        row=c.fetchone()
        return task_row(row) if row else None


def reschedule_task(uid, task_id, due):
    due = normalize_due(due)
    with db.transaction() as c:
        c.execute('UPDATE jarvis_tasks SET due_at=%s WHERE user_id=%s AND id=%s '
                  'RETURNING id,title,due_at,completed', (due, uid, task_id))
        row = c.fetchone()
        return task_row(row) if row else None


def delete_task(uid,tid):
    with db.transaction() as c:
        c.execute('DELETE FROM jarvis_tasks WHERE user_id=%s AND id=%s RETURNING id',(uid,tid))
        return c.fetchone() is not None


def weather(city):
    city=city.strip()
    if not city: raise ValueError('Enter a city name.')
    with httpx.Client(timeout=10.0) as h:
        r=h.get('https://geocoding-api.open-meteo.com/v1/search',params={'name':city,'count':1,'language':'en','format':'json'}); r.raise_for_status()
        places=r.json().get('results') or []
        if not places: raise ValueError('City not found. Try another spelling.')
        p=places[0]
        r=h.get('https://api.open-meteo.com/v1/forecast',params={'latitude':p['latitude'],'longitude':p['longitude'],'current':'temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m','timezone':'auto'}); r.raise_for_status()
        curr=r.json()['current']; code=curr['weather_code']
    if code==0: condition='Clear'
    elif code in (1,2,3): condition='Partly cloudy' if code!=3 else 'Overcast'
    elif code in (45,48): condition='Fog'
    elif code in (51,53,55,56,57): condition='Drizzle'
    elif code in (61,63,65,66,67,80,81,82): condition='Rain'
    elif code in (71,73,75,77,85,86): condition='Snow'
    elif code in (95,96,99): condition='Thunderstorm'
    else: condition='Unknown conditions'
    return {'place':', '.join(dict.fromkeys(str(p[k]) for k in ('name','admin1','country') if p.get(k))), 'temperature':curr['temperature_2m'],'humidity':curr['relative_humidity_2m'],'wind':curr['wind_speed_10m'],'condition':condition,'time':curr['time'],'source':'Open-Meteo'}


MAX_BYTES=2*1024*1024
MAX_CHARS=18000
MAX_PAGES=25


def extract_document(filename,encoded):
    try: raw=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error): raise ValueError('Invalid document encoding.')
    if not raw or len(raw)>MAX_BYTES: raise ValueError('Choose a nonempty file under 2 MiB.')
    truncated=False; pages=0
    if filename.lower().endswith('.txt'):
        try: text=raw.decode('utf-8-sig')
        except UnicodeDecodeError: raise ValueError('Text files must use UTF-8 encoding.')
    elif filename.lower().endswith('.pdf'):
        if not raw.startswith(b'%PDF-'): raise ValueError('Invalid PDF file.')
        from pypdf import PdfReader
        try:
            reader=PdfReader(io.BytesIO(raw),strict=False)
            if reader.is_encrypted: raise ValueError('Encrypted PDFs are not supported.')
            total=len(reader.pages); parts=[]; count=0
            for i in range(min(total,MAX_PAGES)):
                page=reader.pages[i]; pages+=1
                contents=page.get_contents()
                if contents is not None and len(contents.get_data())>2*MAX_BYTES: raise ValueError('PDF page is too complex. Use a smaller text PDF.')
                content=page.extract_text() or ''
                parts.append(f'[Page {i+1}]\n{content}'); count+=len(content)
                if count>=MAX_CHARS: break
            if not any(p.split('\n',1)[1].strip() for p in parts): raise ValueError('No selectable text found. Scanned PDFs need OCR, which is not included.')
            text='\n\n'.join(parts); truncated=pages<total
        except ValueError: raise
        except Exception: raise ValueError('Unable to read PDF. Try a smaller, valid text PDF.')
    else: raise ValueError('Only PDF and TXT files are supported.')
    if not text.strip(): raise ValueError('Document has no readable text.')
    return text[:MAX_CHARS], truncated or len(text)>MAX_CHARS, pages
