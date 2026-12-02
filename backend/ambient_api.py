"""Authenticated loopback controls and WebSocket snapshots for ambient services."""

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from ambient_core import AmbientEngine

ORIGINS = {'http://127.0.0.1:5173', 'http://localhost:5173', 'http://localhost:8000', 'http://127.0.0.1:8000'}
HELLO_ORIGINS = {'http://localhost:8000', 'http://localhost:5173'}
RP = 'localhost'
engine = AmbientEngine()
attempts = deque()
challenges = {}


@asynccontextmanager
async def lifespan(_):
    engine.start()
    try:
        yield
    finally:
        engine.stop()


class SettingsChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    microphone: bool | None = None
    performance_mode: Literal['balanced', 'gaming', 'performance'] | None = None
    camera: bool | None = None
    preview: bool | None = None
    posture: bool | None = None
    activity: bool | None = None
    continuous: bool | None = None
    interruptions: bool | None = None
    screen_vision: bool | None = None
    use_memory: bool | None = None
    suggestions: bool | None = None
    summary: bool | None = None
    resume_on_unlock: bool | None = None
    dnd: bool | None = None
    emergency: bool | None = None
    mode: Literal['normal', 'privacy', 'guest'] | None = None
    cooldown_minutes: int | None = Field(default=None, ge=1, le=180)
    quiet_start: int | None = Field(default=None, ge=0, le=23)
    quiet_end: int | None = Field(default=None, ge=0, le=23)


class PinRequest(BaseModel):
    pin: str = Field(pattern=r'^[0-9]{6,12}$')
    password: str | None = Field(default=None, min_length=1, max_length=128)


class HelloOptions(BaseModel):
    enroll: bool = False
    password: str | None = Field(default=None, min_length=1, max_length=128)


class HelloResponse(BaseModel):
    enroll: bool = False
    credential: str = Field(min_length=20, max_length=16000)


class VoiceControl(BaseModel):
    action: Literal['wake', 'sleep']


class BrowserMic(BaseModel):
    op: Literal['acquire', 'renew', 'release']
    key: str = Field(pattern=r'^[a-zA-Z0-9-]{16,80}$')


def browser_origin(request, hello=False):
    origin = request.headers.get('origin')
    if origin not in (HELLO_ORIGINS if hello else ORIGINS):
        raise HTTPException(403, 'Use the local dashboard for this action.')


def attempt():
    now = time.monotonic()
    with engine.lock:
        while attempts and now - attempts[0] > 300:
            attempts.popleft()
        if len(attempts) >= 8:
            raise HTTPException(429, 'Too many verification attempts. Try again in five minutes.')
        attempts.append(now)


def pin_digest(pin, salt):
    return hashlib.scrypt(pin.encode('ascii'), salt=salt, n=16384, r=8, p=1).hex()


def check_owner(user, enrollment=False):
    if engine.owner != user['id'] and not (enrollment and engine.owner is None):
        raise HTTPException(403, 'This Windows installation is assigned to another JARVIS account.')


def allow_password(user, password, authenticate, limit_auth):
    if not password:
        raise HTTPException(400, 'Re-enter your JARVIS password to enroll an owner method.')
    limit_auth()
    signed = authenticate(user['email'], password)
    if not signed or signed['id'] != user['id']:
        raise HTTPException(403, 'The account password did not match.')


def authorize(user, bearer, method):
    if not engine.authorize(user, bearer.removeprefix('Bearer '), method):
        raise HTTPException(409, 'Verify ownership on the unlocked Windows desktop.')
    return engine.snapshot(user['id'], user['session'])


def install(app, current_user, session_user, authenticate, limit_auth):
    @app.get('/ambient/state')
    def state(user=Depends(current_user)):
        return engine.snapshot(user['id'], user['session'])

    @app.post('/ambient/settings')
    def settings(body: SettingsChange, request: Request, user=Depends(current_user)):
        browser_origin(request)
        changes = body.model_dump(exclude_none=True)
        if not changes:
            raise HTTPException(400, 'Choose a setting to update.')
        if not engine.patch(changes, user):
            raise HTTPException(403, 'Verify the owner first.')
        return engine.snapshot(user['id'], user['session'])

    @app.post('/ambient/voice-control')
    def voice_control(body: VoiceControl, request: Request, user=Depends(current_user)):
        browser_origin(request)
        if not engine.request_voice(body.action, user):
            raise HTTPException(409, 'Verify the owner, enable the background microphone and resume Ambient first.')
        return engine.snapshot(user['id'], user['session'])

    @app.post('/ambient/browser-microphone')
    def microphone(body: BrowserMic, request: Request, user=Depends(current_user)):
        browser_origin(request)
        if not engine.browser_mic(user['session'], body.key, body.op):
            raise HTTPException(409, 'The microphone is busy or paused by Ambient privacy controls.')
        return {'accepted': True}

    @app.post('/ambient/pin/enroll')
    def enroll_pin(body: PinRequest, request: Request, user=Depends(current_user), authorization: str = Header()):
        browser_origin(request)
        check_owner(user, enrollment=True)
        allow_password(user, body.password, authenticate, limit_auth)
        if not engine.desktop.unlocked():
            raise HTTPException(409, 'Unlock Windows before enrolling an owner method.')
        salt = secrets.token_bytes(16)
        digest = pin_digest(body.pin, salt)
        with engine.lock:
            check_owner(user, enrollment=True)
            engine.owner = user['id']
            engine.pin = {'salt': salt.hex(), 'digest': digest}
            engine.save()
        return authorize(user, authorization, 'Local PIN')

    @app.post('/ambient/pin/verify')
    def verify_pin(body: PinRequest, request: Request, user=Depends(current_user), authorization: str = Header()):
        browser_origin(request)
        check_owner(user)
        attempt()
        with engine.lock:
            record = engine.pin
        if not record or not hmac.compare_digest(record['digest'], pin_digest(body.pin, bytes.fromhex(record['salt']))):
            raise HTTPException(403, 'PIN verification failed.')
        return authorize(user, authorization, 'Local PIN')

    @app.post('/ambient/hello/options')
    def hello_options(body: HelloOptions, request: Request, user=Depends(current_user)):
        from webauthn import generate_authentication_options, generate_registration_options, options_to_json
        from webauthn.helpers import base64url_to_bytes
        from webauthn.helpers.structs import (
            AuthenticatorAttachment, AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
            ResidentKeyRequirement, UserVerificationRequirement,
        )
        browser_origin(request, hello=True)
        check_owner(user, enrollment=body.enroll)
        if not engine.desktop.unlocked():
            raise HTTPException(409, 'Unlock Windows first.')
        if body.enroll:
            allow_password(user, body.password, authenticate, limit_auth)
            options = generate_registration_options(
                rp_id=RP, rp_name='JARVIS Ambient', user_name='JARVIS owner', user_id=user['id'].encode(),
                authenticator_selection=AuthenticatorSelectionCriteria(
                    authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                    resident_key=ResidentKeyRequirement.DISCOURAGED,
                    user_verification=UserVerificationRequirement.REQUIRED,
                ),
            )
        else:
            with engine.lock:
                saved = engine.passkey
            if not saved:
                raise HTTPException(409, 'Enroll Windows Hello first.')
            options = generate_authentication_options(
                rp_id=RP, allow_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(saved['id']))],
                user_verification=UserVerificationRequirement.REQUIRED,
            )
        now = time.monotonic()
        with engine.lock:
            for key, (_, expiry) in list(challenges.items()):
                if now >= expiry:
                    del challenges[key]
            if len(challenges) >= 20:
                raise HTTPException(429, 'Too many verification prompts. Try again in one minute.')
            challenges[(user['session'], body.enroll, request.headers['origin'])] = (options.challenge, now + 60)
        return json.loads(options_to_json(options))

    @app.post('/ambient/hello/verify')
    def hello_verify(body: HelloResponse, request: Request, user=Depends(current_user), authorization: str = Header()):
        from webauthn import verify_authentication_response, verify_registration_response
        from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
        from webauthn.helpers.exceptions import WebAuthnException
        browser_origin(request, hello=True)
        check_owner(user, enrollment=body.enroll)
        with engine.lock:
            check_owner(user, enrollment=body.enroll)
            item = challenges.pop((user['session'], body.enroll, request.headers['origin']), None)
            if not item or time.monotonic() >= item[1]:
                raise HTTPException(409, 'The Windows Hello prompt expired.')
            if not engine.desktop.unlocked():
                raise HTTPException(409, 'Unlock Windows first.')
            fields = {'credential': body.credential, 'expected_challenge': item[0], 'expected_rp_id': RP,
                      'expected_origin': request.headers['origin'], 'require_user_verification': True}
            try:
                if body.enroll:
                    result = verify_registration_response(**fields)
                    engine.owner = user['id']
                    engine.passkey = {'id': bytes_to_base64url(result.credential_id),
                                      'key': bytes_to_base64url(result.credential_public_key), 'count': result.sign_count}
                else:
                    saved = engine.passkey
                    if not saved or json.loads(body.credential).get('id') != saved['id']:
                        raise HTTPException(403, 'This Windows Hello credential is not enrolled.')
                    result = verify_authentication_response(
                        **fields, credential_public_key=base64url_to_bytes(saved['key']),
                        credential_current_sign_count=saved['count'],
                    )
                    engine.passkey = {**saved, 'count': result.new_sign_count}
                engine.save()
            except (WebAuthnException, ValueError, TypeError) as exc:
                raise HTTPException(403, 'Windows Hello verification failed.') from exc
        return authorize(user, authorization, 'Windows Hello')

    @app.websocket('/ambient/ws')
    async def updates(socket: WebSocket):
        if socket.headers.get('origin') not in ORIGINS or socket.url.hostname not in {'127.0.0.1', 'localhost'}:
            await socket.close(code=1008)
            return
        await socket.accept()
        user = None
        try:
            token = await asyncio.wait_for(socket.receive_text(), 5)
            if not re.fullmatch(r'[A-Za-z0-9_-]{20,140}', token):
                await socket.close(code=4401)
                return
            user = await run_in_threadpool(session_user, token)
            if user is None:
                await socket.close(code=4401)
                return
            last_verify = last_send = time.monotonic()
            previous = None
            while True:
                now = time.monotonic()
                if now - last_verify > 25:
                    if not await run_in_threadpool(session_user, token):
                        await socket.close(code=4401)
                        return
                    last_verify = now
                snapshot = engine.snapshot(user['id'], user['session'])
                if snapshot != previous or now - last_send > 10:
                    await socket.send_json(snapshot)
                    previous, last_send = snapshot, now
                await asyncio.sleep(.5)
        except (WebSocketDisconnect, TimeoutError, RuntimeError, OSError):
            return
        except Exception:
            await socket.close(code=1011)
        finally:
            if user:
                with engine.lock:
                    if engine.verified(user['id'], user['session']):
                        engine.disable_camera()
