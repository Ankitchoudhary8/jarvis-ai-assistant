import unittest
from unittest.mock import Mock
from ambient_performance import ResourceManager

class ResourceTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.sample = Mock(return_value=(20, 40, 8, False))
        self.manager = ResourceManager(lambda: self.now, self.sample)
    def step(self, mode='balanced'):
        self.now += 5
        return self.manager.update(mode)
    def test_normal_modes(self):
        self.assertEqual(self.step().graphics, 'balanced')
        self.assertEqual(self.manager.update('gaming').graphics, 'low')
        self.assertEqual(self.manager.update('performance').graphics, 'high')
        self.sample.assert_called_once()
    def test_pressure_and_recovery(self):
        self.step('performance')
        self.sample.return_value = (20, 91, 1.42, False)
        self.assertEqual(self.step('performance').pressure, 'critical')
        self.assertEqual(self.manager.profile.graphics, 'low')
        self.sample.return_value = (20, 40, 8, False)
        for _ in range(2): self.assertEqual(self.step('performance').graphics, 'low')
        self.assertEqual(self.step('performance').graphics, 'high')
    def test_cpu_and_battery(self):
        self.sample.return_value = (88, 40, 8, False)
        self.assertEqual(self.step('performance').pressure, 'elevated')
        self.assertEqual(self.manager.profile.graphics, 'low')
        self.sample.return_value = (20, 40, 8, True)
        for _ in range(3): self.step('performance')
        self.assertEqual(self.manager.profile.graphics, 'low')
        self.assertTrue(self.manager.profile.on_battery)
    def test_failure_safe(self):
        self.sample.side_effect = OSError('unavailable')
        p = self.step('performance')
        self.assertEqual(p.pressure, 'unknown')
        self.assertEqual(p.graphics, 'low')
        self.assertIsNone(p.ram)
    def test_invalid_mode(self):
        self.assertEqual(self.step('bad').mode, 'balanced')
    def test_no_voice_state_in_policy(self):
        self.step()
        self.assertFalse({'microphone','voice_active','permissions'} & self.manager.snapshot().keys())

if __name__ == '__main__': unittest.main()
