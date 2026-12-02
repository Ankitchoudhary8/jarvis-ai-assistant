import asyncio
import json
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from httpx import ASGITransport, AsyncClient

import advanced
import main


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.client = AsyncClient(transport=ASGITransport(app=main.app), base_url='http://127.0.0.1')
        self.runner = asyncio.Runner()
        self.addCleanup(self.runner.close)
        self.addCleanup(lambda: self.runner.run(self.client.aclose()))

    def request(self, method, path, **kwargs):
        return self.runner.run(self.client.request(method, path, **kwargs))

    def sign_in(self):
        user = {'id': 'demo-user', 'email': 'demo@example.invalid', 'display_name': 'Demo', 'session': 'demo-session'}
        main.app.dependency_overrides[main.current_user] = lambda: user
        self.addCleanup(main.app.dependency_overrides.pop, main.current_user)

    def test_schedule_requires_authentication(self):
        response = self.request('POST', '/tasks/5/schedule', json={'due_at': None})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers['cache-control'], 'no-store')

    def test_password_and_session_lifecycle(self):
        account = {'id': 'demo-user', 'email': 'demo@example.invalid', 'display_name': 'Demo'}
        password = 'fixture-password'
        encoded = main.memory.hash_password(password)
        self.assertTrue(main.memory.verify_password(password, encoded))
        self.assertFalse(main.memory.verify_password('incorrect', encoded))
        active = {'fixture-token': {**account, 'session': 'session-digest'}}
        headers = {'Authorization': 'Bearer fixture-token'}
        with patch.object(main.memory, 'authenticate', return_value=account), \
                patch.object(main.memory, 'create_session', return_value='fixture-token'), \
                patch.object(main.memory, 'session_user', side_effect=active.get), \
                patch.object(main.memory, 'revoke', side_effect=lambda session: active.clear()):
            login = self.request('POST', '/auth/login', json={'email': account['email'], 'password': password})
            self.assertEqual(login.json(), {'user': account, 'token': 'fixture-token'})
            self.assertEqual(self.request('GET', '/auth/me', headers=headers).json(), account)
            self.assertEqual(self.request('POST', '/auth/logout', headers=headers).json(), {'logged_out': True})
            self.assertEqual(self.request('GET', '/auth/me', headers=headers).status_code, 401)

    def test_system_monitor_requires_login(self):
        self.assertEqual(self.request('GET', '/system/status').status_code, 401)
        self.sign_in()
        with patch.object(main.windows_commands, 'read_status', return_value='Battery: 20%, on battery power.'):
            self.assertEqual(self.request('GET', '/system/status').json(), {'report': 'Battery: 20%, on battery power.'})

    def test_schedule_targets_the_signed_in_account(self):
        self.sign_in()
        task = {'id': 5, 'title': 'Practice demo', 'due_at': None, 'completed': False}
        with patch.object(advanced, 'reschedule_task', return_value=task) as save:
            response = self.request('POST', '/tasks/5/schedule', json={'due_at': None})
        save.assert_called_once_with('demo-user', 5, None)
        self.assertEqual(response.json(), task)

    def test_schedule_validates_timezone_and_missing_tasks(self):
        self.sign_in()
        missing = self.request('POST', '/tasks/8/schedule', json={})
        naive = self.request('POST', '/tasks/8/schedule', json={'due_at': '2026-12-01T15:00'})
        with patch.object(advanced, 'reschedule_task', return_value=None):
            foreign = self.request('POST', '/tasks/8/schedule', json={'due_at': None})
        self.assertEqual((missing.status_code, naive.status_code, foreign.status_code), (422, 400, 404))
        self.assertEqual(advanced.normalize_due('2026-12-01T15:00:00+05:30'),
                         datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc).isoformat())

    def test_disabled_context_and_history_apply_to_chat(self):
        self.sign_in()
        answer = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='Hello, sir.'))])
        groq = Mock()
        groq.chat.completions.create.return_value = answer
        with patch.object(main, 'client', groq), patch.object(main.memory, 'list_memories') as facts, \
                patch.object(main.memory, 'recent_history') as prior, patch.object(main.memory, 'save_exchange') as save:
            response = self.request('POST', '/chat', json={
                'message': 'hello', 'use_saved_facts': False, 'use_chat_history': False,
            })
        self.assertEqual(response.json()['reply'], 'Hello, sir.')
        self.assertEqual(len(groq.chat.completions.create.call_args.kwargs['messages']), 2)
        for read_or_write in (facts, prior, save):
            read_or_write.assert_not_called()

    def test_disabled_history_works_for_streaming_chat(self):
        self.sign_in()
        chunk = SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content='Hello'), finish_reason='stop')])
        groq = Mock()
        groq.chat.completions.create.return_value = iter([chunk])
        with patch.object(main, 'client', groq), patch.object(main.memory, 'list_memories', return_value=[{'fact': 'Likes Python'}]), \
                patch.object(main.memory, 'recent_history') as prior, patch.object(main.memory, 'save_exchange') as save:
            response = self.request('POST', '/chat/stream', json={'message': 'hello', 'use_chat_history': False})
        self.assertIn('Likes Python', groq.chat.completions.create.call_args.kwargs['messages'][0]['content'])
        self.assertEqual([json.loads(line)['type'] for line in response.text.splitlines()], ['delta', 'done'])
        prior.assert_not_called()
        save.assert_not_called()
