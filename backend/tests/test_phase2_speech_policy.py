import unittest
from datetime import datetime
from unittest.mock import Mock
from ambient_speech_policy import brief_system, short_speech, wait_speech

class SpeechPolicyTests(unittest.TestCase):
    def test_brief(self):
        text = brief_system({'cpu_percent': 24, 'memory': {'percent': 91}, 'battery': {'percent':98, 'plugged':True}, 'disk': {'percent':70}}, datetime(2026,12,1,18))
        for part in ['Good evening','CPU 24 percent','RAM 91 percent','Battery 98 percent','Storage used 70 percent','Plugged in']:
            self.assertIn(part,text)
        self.assertLessEqual(len(text.split()),38)
    def test_missing(self):
        self.assertIn('Battery unavailable',brief_system({}))
    def test_short(self):
        self.assertLessEqual(len(short_speech('word '*100,lambda t,limit:t).split()),38)
    def test_complete(self):
        self.assertEqual(wait_speech(Mock(poll=Mock(return_value=0)), lambda:False,lambda _:None), 'completed')
    def test_failure(self):
        self.assertEqual(wait_speech(Mock(poll=Mock(return_value=1)), lambda:False,lambda _:None), 'failed')
    def test_interruption(self):
        self.assertEqual(wait_speech(Mock(poll=Mock(return_value=None)), lambda:True,lambda _:None), 'interrupted')
    def test_timeout(self):
        ticks=iter([0,0,20.1])
        self.assertEqual(wait_speech(Mock(poll=Mock(return_value=None)), lambda:False,lambda _:None,clock=lambda:next(ticks)), 'timeout')
