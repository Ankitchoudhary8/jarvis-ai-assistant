"""JARVIS V8 voice client. Run using backend/.voice-venv on Windows.
Uses the existing authenticated local API and whisper_voice.py.
Optional Windows Credential Manager sign-in; no dashboard-only actions are executed here.
"""
import argparse
import ctypes
from ctypes import wintypes
import base64
import getpass
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import (Request, build_opener, ProxyHandler,
                            HTTPRedirectHandler)

API = 'http://127.0.0.1:8000'
BACKEND = Path(sys.prefix).parent


class ClientError(Exception):
    pass



# Windows Generic Credential, persisted only for this Windows user/computer.
CREDENTIAL_TARGET = 'JARVIS.VoiceClient.127.0.0.1.8000'

class Credential(ctypes.Structure):
    _fields_ = [
        ('Flags', wintypes.DWORD), ('Type', wintypes.DWORD),
        ('TargetName', wintypes.LPWSTR), ('Comment', wintypes.LPWSTR),
        ('LastWritten', wintypes.FILETIME), ('CredentialBlobSize', wintypes.DWORD),
        ('CredentialBlob', ctypes.POINTER(ctypes.c_ubyte)),
        ('Persist', wintypes.DWORD), ('AttributeCount', wintypes.DWORD),
        ('Attributes', ctypes.c_void_p), ('TargetAlias', wintypes.LPWSTR),
        ('UserName', wintypes.LPWSTR),
    ]

class WindowsVault:
    def __init__(self):
        if sys.platform != 'win32':
            raise ClientError('Windows Credential Manager is available only on Windows.')
        self.dll = ctypes.WinDLL('Advapi32.dll', use_last_error=True)
        self.dll.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(Credential))]
        self.dll.CredReadW.restype = wintypes.BOOL
        self.dll.CredWriteW.argtypes = [ctypes.POINTER(Credential), wintypes.DWORD]
        self.dll.CredWriteW.restype = wintypes.BOOL
        self.dll.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self.dll.CredDeleteW.restype = wintypes.BOOL
        self.dll.CredFree.argtypes = [ctypes.c_void_p]
        self.dll.CredFree.restype = None

    def read(self):
        ptr = ctypes.POINTER(Credential)()
        if not self.dll.CredReadW(CREDENTIAL_TARGET, 1, 0, ctypes.byref(ptr)):
            if ctypes.get_last_error() == 1168:
                return None
            raise ClientError('Could not read Windows Credential Manager.')
        try:
            c = ptr.contents
            if not 0 < c.CredentialBlobSize <= 2560:
                raise ClientError('Saved JARVIS credential is invalid. Use --forget to remove it.')
            raw = ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize)
            try:
                result = json.loads(raw.decode('utf-8'))
            except (ValueError, UnicodeError):
                raise ClientError('Saved JARVIS credential is invalid. Use --forget to remove it.') from None
            if not valid_profile(result):
                raise ClientError('Saved JARVIS credential is invalid. Use --forget to remove it.')
            return result
        finally:
            self.dll.CredFree(ctypes.cast(ptr, ctypes.c_void_p))

    def write(self, profile):
        if not valid_profile(profile):
            raise ClientError('Invalid sign-in settings.')
        raw = json.dumps(profile, ensure_ascii=False).encode('utf-8')
        if len(raw) > 2560:
            raise ClientError('Sign-in settings are too large for Windows Credential Manager.')
        buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        c = Credential()
        c.Type = 1  # CRED_TYPE_GENERIC
        c.TargetName = CREDENTIAL_TARGET
        c.Comment = 'Opt-in JARVIS automatic voice sign-in'
        c.UserName = profile['email']
        c.CredentialBlobSize = len(raw)
        c.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
        c.Persist = 2  # CRED_PERSIST_LOCAL_MACHINE (current user, current PC)
        try:
            if not self.dll.CredWriteW(ctypes.byref(c), 0):
                raise ClientError('Could not save sign-in in Windows Credential Manager.')
        finally:
            ctypes.memset(buf, 0, len(raw))

    def delete(self):
        if not self.dll.CredDeleteW(CREDENTIAL_TARGET, 1, 0):
            if ctypes.get_last_error() != 1168:
                raise ClientError('Could not remove saved JARVIS sign-in.')


def valid_profile(p):
    return (isinstance(p, dict)
            and isinstance(p.get('email'), str) and 3 <= len(p['email']) <= 254
            and isinstance(p.get('password'), str) and 1 <= len(p['password']) <= 128
            and isinstance(p.get('city'), str) and 0 <= len(p['city']) <= 100
            and type(p.get('live')) is bool)


def sign_in(api, vault, manual=False):
    profile = None if manual else vault.read()
    if profile is not None:
        try:
            api.login(profile['email'], profile['password'])
            print('AUTOMATIC SIGN-IN SUCCESSFUL', flush=True)
            return profile['live'], profile['city']
        except ClientError as exc:
            if getattr(exc, 'status', None) != 401:
                raise  # No repeated password attempts on service/network failures.
            vault.delete()
            print('Saved sign-in was rejected and removed. Please sign in again.')
        finally:
            profile.clear()
    print('Sign in with your existing JARVIS account. Password input is hidden.')
    email = input('Email: ').strip()
    password = getpass.getpass('Password: ')
    try:
        api.login(email, password)
        print('SIGNED IN SUCCESSFULLY')
        print('Spoken commands are transcribed locally. Chat text may be sent to Groq and stored in your account history.')
        print('Live lookups may send relevant text or city to external providers. Avoid sensitive information.')
        live = input('Allow live news/weather/web lookups? [y/N]: ').strip().lower() in {'y', 'yes'}
        city = input('Default weather city [Jaipur, India]: ').strip() or 'Jaipur, India'
        if len(city) > 100:
            raise ClientError('City must be at most 100 characters.')
        print('Remembering sign-in stores your JARVIS password in Windows Credential Manager, not a text file.')
        print('Other software running as your Windows user may be able to access it. Use only on a trusted personal PC.')
        if input('Remember sign-in and live preferences on this PC? [y/N]: ').strip().lower() in {'y', 'yes'}:
            vault.write({'email': email, 'password': password, 'live': live, 'city': city})
            print('SAVED IN WINDOWS CREDENTIAL MANAGER', flush=True)
        elif manual:
            vault.delete()
        return live, city
    finally:
        del password


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class JarvisAPI:
    def __init__(self):
        self.token = None
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def request(self, path, payload=None, authenticated=False):
        headers = {'Accept': 'application/json'}
        if authenticated:
            if not self.token:
                raise ClientError('Sign in first.')
            headers['Authorization'] = 'Bearer ' + self.token
        body = None
        if payload is not None:
            headers['Content-Type'] = 'application/json'
            body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        req = Request(API + path, data=body, headers=headers)
        try:
            with self.opener.open(req, timeout=90) as response:
                data = json.loads(response.read().decode('utf-8'))
        except HTTPError as exc:
            messages = {401: 'Sign-in failed or session expired.',
                        403: 'The backend denied this request.',
                        422: 'Request format rejected by the backend.',
                        429: 'Usage limit reached. Try again later.',
                        503: 'Backend service unavailable. Check Neon or Groq status.'}
            if exc.code == 401 and authenticated:
                self.token = None
            error = ClientError(messages.get(exc.code, f'Backend HTTP error {exc.code}.'))
            error.status = exc.code
            raise error from None
        except (URLError, TimeoutError, OSError):
            raise ClientError('Cannot reach JARVIS backend. Run SmartStartup.ps1 and retry.') from None
        except (ValueError, UnicodeError):
            raise ClientError('Backend did not return valid JSON.') from None
        if not isinstance(data, dict):
            raise ClientError('Unexpected backend response.')
        return data

    def login(self, email, password):
        result = self.request('/auth/login', {'email': email, 'password': password})
        token = result.get('token')
        if not isinstance(token, str) or not token or not token.isascii() or any(c.isspace() for c in token):
            raise ClientError('Login response did not contain the expected session token.')
        self.token = token

    def chat(self, message, live=False, city=''):
        if not isinstance(message, str) or not 1 <= len(message.strip()) <= 4000:
            raise ClientError('Please use a command between 1 and 4000 characters.')
        return self.request('/chat', {'message': message.strip(), 'personality': 'classic',
                                     'live_enabled': bool(live), 'city': city}, True)

    def logout(self):
        if self.token:
            try:
                self.request('/auth/logout', {}, True)
            except ClientError:
                print('Could not revoke session remotely. Local token discarded.')
            finally:
                self.token = None


# Static PowerShell code. Spoken text is passed as data via stdin, never as code.
SPEAK_SCRIPT = r'''
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
$words = [Console]::In.ReadToEnd()
$voice = New-Object -ComObject SAPI.SpVoice
[void]$voice.Speak($words, 16)
'''
WAKE_SCRIPT = r'''
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$culture = [System.Globalization.CultureInfo]::new('en-US')
$engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($culture)
try {
    $builder = New-Object System.Speech.Recognition.GrammarBuilder
    $builder.Culture = $culture
    $builder.Append('Hey Jarvis')
    $engine.LoadGrammar([System.Speech.Recognition.Grammar]::new($builder))
    $engine.SetInputToDefaultAudioDevice()
    while ($true) {
        $result = $engine.Recognize([TimeSpan]::FromSeconds(5))
        if ($null -ne $result -and $result.Text -eq 'Hey Jarvis' -and $result.Confidence -ge 0.65) {
            [Console]::WriteLine('WAKE_ACCEPTED')
            break
        }
    }
} finally { $engine.Dispose() }
'''


def ps_args(script):
    encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
    return ['powershell.exe', '-NoProfile', '-NonInteractive', '-STA', '-EncodedCommand', encoded]


def speech_preview(text, limit=380):
    """Keep speech brief; full text is always printed separately."""
    lines = []
    for line in text.splitlines():
        if re.match(r'^\s*(?:retrieved at\b|sources?\s*:|references\s*:)', line, re.I):
            continue
        line = re.sub(r'\[([^\]]+)\]\(https?://[^)]+\)', r'\1', line)
        line = re.sub(r'https?://\S+', '', line)
        line = re.sub(r'\s*[–—-]\s*published\b.*$', '', line, flags=re.I)
        line = re.sub(r'[*#`]', '', line).strip()
        if line:
            lines.append(line)
    speech = ' '.join(lines)
    speech = re.sub(r'\s+', ' ', speech).strip()
    if not speech:
        return 'The full response is available in your terminal, sir.'
    if len(speech) > limit:
        short = speech[:limit].rsplit(' ', 1)[0].rstrip(' ,;:-')
        if not short:
            short = speech[:limit]
        speech = short + '. The full response is in your terminal.'
    return speech


def speak(text):
    print('JARVIS:', text, flush=True)
    speech = speech_preview(text)
    print('[Speaking a brief response...]', flush=True)
    try:
        subprocess.run(ps_args(SPEAK_SCRIPT), input=speech.encode('utf-8'),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True, timeout=40)
    except subprocess.TimeoutExpired:
        print('Voice output timed out. Continuing without audio.', flush=True)
    except (OSError, subprocess.SubprocessError):
        print('Windows voice output unavailable. Read the answer above.', flush=True)
    finally:
        print('[Voice output finished.]', flush=True)


def wait_for_wake():
    print('\nStandby: say Hey JARVIS. Press Ctrl+C to exit.', flush=True)
    # Recognition ends and releases microphone before Whisper takes over.
    proc = subprocess.Popen(ps_args(WAKE_SCRIPT), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        output, _ = proc.communicate()
        if proc.returncode != 0 or b'WAKE_ACCEPTED' not in output:
            raise ClientError('Windows wake listener failed. Disable other microphone listeners and check audio settings.')
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def load_listener():
    path = BACKEND / 'whisper_voice.py'
    if not path.is_file():
        raise ClientError('whisper_voice.py not found. Run using the existing backend .voice-venv Python.')
    spec = importlib.util.spec_from_file_location('jarvis_existing_whisper', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, 'listen', None)):
        raise ClientError('Existing Whisper file has no listen() function.')
    return module.listen


def normalized(text):
    return re.sub(r'[^a-z0-9 ]', '', text.lower()).strip()


def handle_command(api, command, live, city, say=speak):
    norm = normalized(command)
    if norm in {'exit jarvis', 'jarvis exit', 'quit jarvis'}:
        say('Goodbye, sir.')
        return 'exit'
    if norm in {'stop listening', 'go to sleep', 'standby', 'jarvis stop listening'}:
        say('Returning to standby, sir.')
        return 'standby'
    # Avoid persistent memory writes caused by a mistaken voice transcription.
    if re.match(r'^remember\b', command.strip(), re.I):
        say('Please use the dashboard to save a memory, sir.')
        return 'continue'
    result = api.chat(command, live, city)
    if result.get('pending_action'):
        # V8 requires approval from the dashboard using the originating session.
        # Do not spoof Origin, print the token, or call any execution endpoint.
        say('This action needs dashboard approval. Please repeat the command in your signed-in dashboard and approve it there. No action was executed here.')
        return 'continue'
    reply = result.get('reply')
    if not isinstance(reply, str) or not reply.strip():
        raise ClientError('Backend response did not contain a readable reply.')
    say(reply)
    return 'continue'


def conversation(api, listen, live, city, wake_mode):
    while True:
        if wake_mode:
            wait_for_wake()
        speak('Yes sir. How may I assist you?')
        misses = 0
        while misses < 2:
            print("[Ready for your next command.]", flush=True)
            command = listen()
            if not isinstance(command, str) or not command.strip():
                misses += 1
                if misses < 2:
                    speak('I did not catch that. Please try again.')
                continue
            misses = 0
            try:
                outcome = handle_command(api, command, live, city)
            except ClientError as exc:
                speak(str(exc))
                # Do not automatically replay a request that might have been processed.
                if not api.token:
                    return
                continue
            if outcome == 'exit':
                return
            if outcome == 'standby':
                break
        if misses >= 2:
            speak('No command detected. Returning to standby.' if wake_mode else 'No command detected. Ending this session.')
        if not wake_mode:
            return


def main():
    parser = argparse.ArgumentParser(description='JARVIS authenticated voice client')
    parser.add_argument('--wake', action='store_true', help='Wait for Hey JARVIS between conversations')
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--forget', action='store_true', help='Remove saved sign-in and exit')
    options.add_argument('--manual', action='store_true', help='Sign in manually and update saved preferences')
    args = parser.parse_args()
    api = JarvisAPI()
    try:
        vault = WindowsVault()
        if args.forget:
            vault.delete()
            print('SAVED SIGN-IN REMOVED')
            return 0
        health = api.request('/')
        if health.get('assistant') != 'JARVIS' or health.get('status') != 'online':
            raise ClientError('The local API does not identify itself as JARVIS.')
        print('JARVIS V8 | HANDS-FREE VOICE CLIENT V3')
        print('Disable tray/browser wake mode before using this client. Ctrl+C exits.')
        print('Chat text may be sent to Groq and stored in your account history. Live lookups may use external providers.')
        live, city = sign_in(api, vault, args.manual)
        listen = load_listener()
        print('VOICE CLIENT READY')
        conversation(api, listen, live, city, args.wake)
    except KeyboardInterrupt:
        print('\nVoice client stopped.')
    except ClientError as exc:
        print('JARVIS:', exc)
        return 1
    except Exception as exc:
        # Avoid dumping potentially sensitive request/response data.
        print(f'Voice client failed ({type(exc).__name__}). Check microphone and existing Whisper setup.')
        return 1
    finally:
        api.logout()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
