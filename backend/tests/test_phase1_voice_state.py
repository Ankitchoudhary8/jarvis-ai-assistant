import tempfile
import unittest
from unittest.mock import Mock
from pathlib import Path
from ambient_core import AmbientEngine, AmbientSettings

class PhaseOneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.desktop = Mock()
        self.desktop.unlocked.return_value = True
        self.engine = AmbientEngine(Path(self.tmp.name), desktop=self.desktop)
        self.engine.locked = False
        self.engine.thread = Mock()
        self.engine.thread.is_alive.return_value = True
        self.engine.owner = 'owner'
        self.user = {'id':'owner', 'session':'session', 'display_name':'Fixture'}
        self.engine.authorize(self.user,'fixture-token','PIN')
        self.engine.settings = AmbientSettings(microphone=True)
        self.child = Mock()
        self.child.poll.return_value = None
        self.engine.children['microphone'] = (self.child,{})
    def test_waiting_then_active_then_speaking(self):
        self.engine.worker_state['microphone'] = 'Listening for JARVIS, wake up'
        self.assertEqual(self.engine.voice_state(),'waiting')
        self.engine.voice_active = True
        self.engine.worker_state['microphone'] = 'Active · listening'
        self.assertEqual(self.engine.voice_state(),'listening')
        self.engine.worker_state['microphone'] = 'Speaking'
        self.assertEqual(self.engine.voice_state(),'speaking')
    def test_dead_worker_never_claims_listening(self):
        self.engine.voice_active = True
        self.engine.worker_state['microphone'] = 'Active · listening'
        self.child.poll.return_value = 1
        self.assertEqual(self.engine.voice_state(),'recovering')
    def test_privacy_overrides_active(self):
        self.engine.voice_active = True
        self.engine.settings = AmbientSettings(microphone=True,mode='privacy')
        self.assertEqual(self.engine.voice_state(),'paused')
        self.assertFalse(self.engine.request_voice('wake',self.user))
    def test_explicit_dashboard_wake_checks_verification(self):
        self.assertTrue(self.engine.request_voice('wake',self.user))
        self.assertTrue(self.engine.wake_pending)
        self.engine.grant = None
        self.assertFalse(self.engine.request_voice('wake',self.user))
    def test_prevent_competing_browser_capture(self):
        self.assertFalse(self.engine.browser_mic('session','fixture','acquire'))
    def test_sleep_clears_pending_and_active(self):
        self.engine.voice_active = self.engine.wake_pending = True
        self.assertTrue(self.engine.request_voice('sleep',self.user))
        self.assertFalse(self.engine.voice_active)
        self.assertFalse(self.engine.wake_pending)

class LocalReadingTests(unittest.TestCase):
    def test_battery_and_ram_queries_are_local(self):
        from unittest.mock import patch
        from ambient_worker import local_status_reply
        with patch('ambient_worker.collect_diagnostics', return_value={'battery': {'percent': 98, 'plugged': True}, 'memory': {'percent': 42, 'available_bytes': 2 * 1024**3}}) as collect:
            self.assertIn('98 percent', local_status_reply("What's my battery percentage?"))
            self.assertIn('42 percent', local_status_reply('What is my RAM usage?'))
            self.assertIsNone(local_status_reply('Open Calculator'))
            self.assertEqual(collect.call_count, 2)
