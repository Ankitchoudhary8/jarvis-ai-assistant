import base64
import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

import jarvis_voice_client_v10_1_files as voice


class VoiceIntegrationTests(unittest.TestCase):
    def setUp(self):
        challenge = patch.object(voice.secrets, 'choice', return_value='green')
        challenge.start()
        self.addCleanup(challenge.stop)
        self.api = Mock()
        self.say = Mock()

    def test_stream_voice_privacy_flags(self):
        api = voice.JarvisAPI(use_saved_facts=False, use_chat_history=False)
        api.token = 'fixture-token'
        request = api.stream_request('hello', False, '')
        payload = json.loads(request.data)
        self.assertFalse(payload['use_saved_facts'])
        self.assertFalse(payload['use_chat_history'])
        self.assertEqual(request.get_header('Authorization'), 'Bearer fixture-token')

    def test_speech_window_ends_after_speech_then_silence(self):
        window = voice.SpeechWindow()
        for number in range(12):
            self.assertEqual(window.push(number, 0.05), 'listen')
        for number in range(window.end_frames - 1):
            self.assertEqual(window.push(number, 0.001), 'listen')
        self.assertEqual(window.push(0, 0.001), 'ready')

    def test_vision_payload_preserves_native_image_and_model(self):
        image = b'\xff\xd8fixture\xff\xd9'
        payload = voice.vision_payload('describe', image)
        self.assertEqual(payload['model'], 'qwen/qwen3.8-27b')
        text, picture = payload['messages'][0]['content']
        self.assertEqual(text['type'], 'text')
        self.assertEqual(picture['type'], 'image_url')
        header, encoded = picture['image_url']['url'].split(',', 1)
        self.assertEqual(header, 'data:image/jpeg;base64')
        self.assertEqual(base64.b64decode(encoded), image)

    def test_vision_cancel_does_not_capture_or_contact_groq(self):
        snapshot, analyze = Mock(), Mock()
        voice.handle_screen(self.api, 'describe', self.say, lambda: 'cancel', True, False,
                            enabled=True, desktop=lambda: True, snapshot=snapshot, analyze=analyze)
        self.api.request.assert_not_called()
        snapshot.assert_not_called()
        analyze.assert_not_called()

    def test_browser_requires_https_and_honors_confirmation(self):
        self.assertEqual(voice.browser_command('Navigate to http://example.com'), ('invalid', None))
        action = voice.browser_command('Open website example dot com')
        launch = Mock()
        for reply in ('cancel', 'confirm green'):
            voice.handle_browser(self.api, action, self.say, lambda: reply, True, False,
                                 enabled=True, desktop=lambda: True, launch=launch)
        self.api.request.assert_called_once_with('/auth/me', authenticated=True)
        launch.assert_called_once_with('https://example.com/')

    def test_media_plays_only_after_confirmation(self):
        key_sender = Mock()
        action = voice.media_command('Toggle playback')
        with patch.object(voice, 'MEDIA_CONTROL', True):
            voice.handle_media(self.api, action, self.say, lambda: 'cancel', True, False, None,
                               desktop=lambda: True, key_sender=key_sender)
            key_sender.assert_not_called()
            voice.handle_media(self.api, action, self.say, lambda: 'confirm green', True, False, None,
                               desktop=lambda: True, key_sender=key_sender)
        key_sender.assert_called_once_with('toggle')

    def test_media_lookup_finds_a_real_temporary_wav(self):
        workspace = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory(prefix='jarvis-media-test-', dir=workspace) as directory:
            home = Path(directory)
            music = home / 'Music'
            music.mkdir()
            sample = music / 'Demo Tone.wav'
            with wave.open(str(sample), 'wb') as audio:
                audio.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
                audio.writeframes(b'\x00\x00' * 800)

            def search(*args):
                return voice.find_local_files(*args, home=home)

            action = voice.media_command('Play song named Demo Tone')
            launch = Mock()
            with patch.object(voice, 'MEDIA_CONTROL', True):
                voice.handle_media(self.api, action, self.say, lambda: 'confirm green', True, False,
                                   voice.LocalFileSearch(), desktop=lambda: True, search=search, launch=launch)
            launch.assert_called_once_with(sample, music)

    def test_desktop_type_preserves_literal_text(self):
        controller = Mock()
        action = voice.desktop_input_command('Type text Hello, JARVIS!')
        voice.handle_desktop_input(self.api, action, self.say, lambda: 'confirm green', True, False,
                                   enabled=True, desktop=lambda: True, factory=lambda: controller)
        self.api.request.assert_called_once_with('/auth/me', authenticated=True)
        controller.type_text.assert_called_once_with('Hello, JARVIS!')
        controller.close.assert_called_once()
