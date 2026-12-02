import unittest
from datetime import datetime
from unittest.mock import patch
from ambient_diagnostics import collect_diagnostics, local_status_reply, spoken_summary, ResourceAlerts, INDIA
from ambient_voice import VoiceSession

class DiagnosticsReleaseTests(unittest.TestCase):
    def test_actual_snapshot_has_consistent_readings(self):
        data = collect_diagnostics(sample_seconds=.1)
        self.assertTrue(0 <= data['cpu_percent'] <= 100)
        self.assertGreater(data['memory']['total_bytes'], 0)
        self.assertGreaterEqual(data['memory']['available_bytes'], 0)
        self.assertIn('sampled_at', data)
    def test_battery_reply_is_local(self):
        with patch('ambient_diagnostics.collect_diagnostics', return_value={'battery': {'percent': 79, 'plugged': True, 'charging': True}}):
            self.assertEqual(local_status_reply("What's my battery percentage?"), 'Battery is at 79 percent, charging.')
    def test_unavailable_is_not_fabricated(self):
        with patch('ambient_diagnostics.collect_diagnostics', return_value={'cpu_percent': None}):
            self.assertEqual(local_status_reply('Check CPU'), 'CPU reading unavailable.')
    def test_unrelated_command_not_intercepted(self):
        with patch('ambient_diagnostics.collect_diagnostics') as collect:
            self.assertIsNone(local_status_reply('Open my project'))
            collect.assert_not_called()
    def test_indian_greeting_and_unknown_readings(self):
        text = spoken_summary({}, now=datetime(2026, 12, 1, 16, tzinfo=INDIA))
        self.assertTrue(text.startswith('Good afternoon'))
        self.assertIn('Temperature unavailable', text)
    def test_low_battery_alert_does_not_repeat(self):
        alerts = ResourceAlerts(min_spacing=0)
        data = {'battery': {'percent': 10, 'plugged': False}}
        self.assertIn('Battery is low', alerts.observe(data))
        self.assertIsNone(alerts.observe(data))
    def test_persistent_lifecycle(self):
        voice = VoiceSession()
        self.assertEqual(voice.apply('wake'), 'active')
        for command in ['silence','response_complete','stop','unrelated']:
            self.assertEqual(voice.apply(command), 'active')
        self.assertEqual(voice.apply('sleep'), 'standby')
        self.assertEqual(voice.apply('resume'), 'active')
        self.assertEqual(voice.apply('shutdown'), 'stopped')
