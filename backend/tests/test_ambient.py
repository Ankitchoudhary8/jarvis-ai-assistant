import asyncio
import json
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import uvicorn
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

import ambient_api
import ambient_core
import main
from ambient_core import AmbientEngine
from ambient_worker import estimate_posture


OWNER = {'id': 'owner-id', 'session': 'session-id', 'email': 'fixture@example.invalid', 'display_name': 'Owner'}
ORIGIN = 'http://127.0.0.1:5173'
TOKEN = 'test-ambient-token-abcdefghijklmnop'


class DesktopFixture:
    visible = True
    application = 'Code.exe'
    idle = 0

    def unlocked(self):
        return self.visible

    def sample(self, enabled):
        return (self.application, self.idle) if enabled else (None, None)


class AmbientTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='ambient-test-', dir=Path(__file__).resolve().parents[2])
        self.addCleanup(directory.cleanup)
        self.desktop = DesktopFixture()
        self.clock = 10000
        self.hour = 12
        self.lease = Mock()
        self.engine = AmbientEngine(directory.name, desktop=self.desktop, clock=lambda: self.clock,
                                    local_time=lambda: datetime(2026, 5, 1, self.hour), lease_factory=lambda: self.lease)
        self.engine.worker = Mock()
        self.engine.owner = OWNER['id']
        self.engine.tick()

    def authorize(self):
        self.assertTrue(self.engine.authorize(OWNER, TOKEN, 'Local PIN'))

    def advance(self, seconds):
        for _ in range(seconds):
            self.clock += 1
            self.engine.tick()

    def test_default_and_guest_capture_remain_off(self):
        state = self.engine.snapshot(OWNER['id'], OWNER['session'])
        self.assertFalse(state['settings']['microphone'])
        self.assertFalse(state['camera_enabled'])
        self.assertIsNone(state['application'])
        self.assertFalse(self.engine.patch({'camera': True}, OWNER))
        self.authorize()
        self.assertTrue(self.engine.patch({'activity': True, 'camera': True}, OWNER))
        self.advance(2)
        self.assertEqual(self.engine.snapshot(OWNER['id'], OWNER['session'])['application'], 'Code.exe')
        self.assertTrue(self.engine.patch({'mode': 'guest'}, OWNER))
        state = self.engine.snapshot(OWNER['id'], OWNER['session'])
        self.assertEqual(state['camera'], 'Paused')
        self.assertFalse(state['verified'])
        self.assertIsNone(state['application'])

    def test_new_verified_session_requires_new_camera_consent(self):
        self.authorize()
        self.engine.patch({'camera': True, 'preview': True}, OWNER)
        other = {**OWNER, 'session':'other-session'}
        self.assertTrue(self.engine.authorize(other, TOKEN, 'Local PIN'))
        state = self.engine.snapshot(other['id'], other['session'])
        self.assertFalse(state['camera_enabled'])
        self.assertFalse(state['preview_enabled'])

    def test_lock_resets_verification_motion_and_preview(self):
        self.authorize()
        self.engine.patch({'activity': True, 'camera': True, 'preview': True, 'microphone': True}, OWNER)
        self.engine.worker_state.update(preview='test-preview', presence='Person detected')
        self.advance(3)
        self.assertIsNotNone(self.engine.snapshot(OWNER['id'], OWNER['session'])['preview'])
        self.assertIsNone(self.engine.snapshot(OWNER['id'], 'other-session')['preview'])
        self.desktop.visible = False
        self.engine.tick()
        self.assertTrue(self.engine.locked)
        self.assertIsNone(self.engine.grant)
        self.assertNotIn('preview', self.engine.worker_state)
        self.desktop.visible = True
        self.engine.worker.reset_mock()
        self.engine.tick()
        self.engine.worker.assert_any_call('microphone', {'token': None, 'continuous': True, 'interruptions': False, 'screen_vision': False, 'use_memory': False})
        self.engine.worker.assert_any_call('camera', None)

    def test_pause_without_auto_resume_and_emergency_requires_owner(self):
        self.authorize()
        self.engine.patch({'resume_on_unlock': False}, OWNER)
        self.desktop.visible = False
        self.engine.tick()
        self.desktop.visible = True
        self.engine.tick()
        self.assertTrue(self.engine.settings.emergency)
        self.assertFalse(self.engine.patch({'emergency': False}, OWNER))
        self.authorize()
        self.assertTrue(self.engine.patch({'emergency': False, 'mode': 'normal'}, OWNER))
        self.assertTrue(self.engine.patch({'emergency': True}, {'id': 'visitor', 'session': 'elsewhere'}))
        self.assertFalse(self.engine.verified())
        self.assertTrue((self.engine.directory / 'microphone-paused').is_file())

    def test_browser_lease_exclusive_expiry_and_privacy(self):
        self.assertTrue(self.engine.browser_mic('session', 'first-lease', 'acquire'))
        self.assertFalse(self.engine.browser_mic('other', 'other-lease', 'acquire'))
        self.assertTrue(self.engine.browser_mic('session', 'first-lease', 'renew'))
        self.advance(19)
        self.lease.close.assert_called_once()
        self.assertTrue(self.engine.browser_mic('other', 'other-lease', 'acquire'))
        self.engine.patch({'mode': 'privacy'}, OWNER)
        self.assertFalse(self.engine.browser_mic('session', 'first-lease', 'acquire'))

    def test_local_emergency_signal_does_not_require_network_authentication(self):
        self.authorize()
        self.assertTrue(self.engine.browser_mic('session', 'first-lease', 'acquire'))
        self.engine.directory.mkdir(exist_ok=True)
        (self.engine.directory / 'stop-requested').touch()
        self.engine.tick()
        self.assertTrue(self.engine.settings.emergency)
        self.assertIsNone(self.engine.grant)
        self.lease.close.assert_called_once()
        self.assertFalse((self.engine.directory / 'stop-requested').exists())

    def test_real_child_lifecycle_without_opening_devices(self):
        worker_file = self.engine.directory / 'fixture_worker.py'
        worker_file.write_text(
            'import sys, time\nsys.stdin.readline()\nprint(\'{"camera":"Fixture ready"}\', flush=True)\ntime.sleep(60)\n',
            encoding='utf-8',
        )
        start_worker = AmbientEngine.worker.__get__(self.engine)
        with patch.object(ambient_core, 'PYTHON', Path(sys.executable)), patch.object(ambient_core, 'WORKER', worker_file):
            try:
                start_worker('camera', {'preview': False})
                first = self.engine.children['camera'][0]
                deadline = time.monotonic() + 3
                while self.engine.worker_state['camera'] != 'Fixture ready' and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertEqual(self.engine.worker_state['camera'], 'Fixture ready')
                self.engine.cancel_sensors()
                self.assertIsNotNone(first.poll())
                self.engine.retry.clear()
                start_worker('camera', {'preview': False})
                second = self.engine.children['camera'][0]
                self.assertNotEqual(first.pid, second.pid)
                self.engine.cancel_sensors()
                self.assertIsNotNone(second.poll())
            finally:
                self.engine.stop_child('camera')

    def test_activity_context_cooldown_and_summary(self):
        self.authorize()
        self.engine.patch({'activity': True, 'summary': True, 'suggestions': True, 'cooldown_minutes': 1}, OWNER)
        self.advance(65)
        self.assertEqual(self.engine.application, 'Code.exe')
        self.assertEqual(int(self.engine.active_seconds), 65)
        self.desktop.application = 'msedge.exe'
        self.advance(5)
        self.assertEqual(int(self.engine.app_seconds), 5)
        self.hour = 23
        self.assertTrue(self.engine.quiet())
        self.desktop.idle = 140
        self.engine.tick()
        self.assertEqual(self.engine.active_seconds, 0)
        self.engine.sync_tasks(OWNER['id'], [{'id': 2, 'due_at': (datetime.now(timezone.utc)-timedelta(hours=1)).isoformat(), 'completed': False}])
        self.assertEqual(self.engine.due_count(), 1)
        self.engine.patch({'summary': False}, OWNER)
        self.assertNotIn('totals', json.loads((self.engine.directory / 'settings.json').read_text()))

    def test_unknown_pose_is_not_reported_as_seated(self):
        from types import SimpleNamespace
        points = [SimpleNamespace(y=.1, visibility=0) for _ in range(33)]
        self.assertEqual(estimate_posture(points), 'Uncertain')
        for index, y in ((11, .2), (23, .6), (25, .62), (27, .90)):
            points[index] = SimpleNamespace(y=y, visibility=.9)
        self.assertEqual(estimate_posture(points), 'Likely seated')

    def test_followup_context_requires_no_history_lookup(self):
        context = [{'role': 'user', 'content': 'Explain callbacks.'}, {'role': 'assistant', 'content': 'They run later.'}]
        request = main.ChatRequest(message='Show an example.', use_chat_history=False, use_saved_facts=False,
                                   conversation_context=context)
        with patch.object(main.memory, 'recent_history') as load:
            messages = main.chat_messages(OWNER['id'], request, request.message)
        load.assert_not_called()
        self.assertEqual(messages[1:3], context)
        self.assertEqual(messages[-1]['content'], 'Show an example.')

    def test_pin_enrollment_and_hello_options_use_existing_account(self):
        app = FastAPI()
        self.engine.owner = None
        ambient_api.install(app, lambda: OWNER, lambda token: OWNER if token == TOKEN else None,
                            lambda email, password: OWNER if password == 'fixture-password' else None, lambda: None)

        async def exercise():
            async with AsyncClient(transport=ASGITransport(app=app), base_url='http://127.0.0.1',
                                   headers={'Origin': ORIGIN, 'Authorization': 'Bearer ' + TOKEN}) as client:
                response = await client.post('/ambient/settings', json={'camera': True})
                self.assertEqual(response.status_code, 403)
                response = await client.post('/ambient/pin/enroll', json={'pin':'539178', 'password':'fixture-password'})
                self.assertTrue(response.json()['verified'])
                self.assertEqual(response.json()['method'], 'Local PIN')
                self.assertEqual(set(self.engine.pin), {'salt', 'digest'})
                self.engine.grant = None
                response = await client.post('/ambient/pin/verify', json={'pin':'539178'})
                self.assertEqual(response.status_code, 200)
                response = await client.post('/ambient/hello/options', json={'enroll': True, 'password': 'fixture-password'},
                                             headers={'Origin':'http://localhost:5173'})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()['authenticatorSelection']['userVerification'], 'required')
        with patch.object(ambient_api, 'engine', self.engine):
            asyncio.run(exercise())

    def test_websocket_requires_loopback_origin_and_valid_session(self):
        app = FastAPI()
        ambient_api.install(app, lambda: OWNER, lambda token: OWNER if token == TOKEN else None,
                            lambda *_: None, lambda: None)
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=0, log_level='error', ws='websockets-sansio'))
        worker = threading.Thread(target=server.run, daemon=True)
        with patch.object(ambient_api, 'engine', self.engine):
            worker.start()
            try:
                end = time.monotonic() + 5
                while not server.started and worker.is_alive() and time.monotonic() < end:
                    time.sleep(.02)
                self.assertTrue(server.started)
                port = server.servers[0].sockets[0].getsockname()[1]

                async def exercise():
                    address = f'ws://127.0.0.1:{port}/ambient/ws'
                    with self.assertRaises(InvalidStatus):
                        async with connect(address, origin='https://example.invalid', proxy=None):
                            pass
                    async with connect(address, origin=ORIGIN, proxy=None) as client:
                        await client.send('invalid-token-but-long-enough-for-format')
                        with self.assertRaises(ConnectionClosed):
                            await asyncio.wait_for(client.recv(), 3)
                    async with connect(address, origin=ORIGIN, proxy=None) as client:
                        await client.send(TOKEN)
                        state = json.loads(await asyncio.wait_for(client.recv(), 3))
                        self.assertFalse(state['verified'])
                        self.assertIsNone(state['preview'])

                asyncio.run(exercise())
            finally:
                server.should_exit = True
                worker.join(timeout=5)
