import base64
import io
import json
import os
import queue
import threading
import time
import unittest
from unittest.mock import patch

import ambient_worker
import jarvis_voice_client_v10_1_files as legacy
from ambient_voice import WAKE_PHRASE, recognition_args, recognized_control, speaker_text


class FakeSpeech:
    def __init__(self, result, ready=False):
        self.result = result
        self.stdin = io.BytesIO()
        self.stdout = io.BytesIO(b'READY\n' if ready else b'')

    def poll(self):
        return self.result

    def kill(self):
        self.result = -1

    def wait(self, timeout):
        return self.result


class PersistentVoiceTests(unittest.TestCase):
    def test_exact_phrase_and_lifecycle_command_matching(self):
        self.assertEqual(recognized_control('JARVIS, wake up!'), 'wake')
        self.assertEqual(recognized_control('JARVIS, go to sleep'), 'sleep')
        self.assertEqual(recognized_control('JARVIS, shut down.'), 'shutdown')
        self.assertEqual(recognized_control('Jarvis shutdown.'), 'shutdown')
        self.assertEqual(recognized_control('go to sleep'), 'ignore')
        for nearby in ['Hey Jarvis', 'Jarvis wake up earlier', 'please wake up', 'Tell Jarvis to wake up']:
            with self.subTest(text=nearby):
                self.assertIsNone(recognized_control(nearby))
        script = recognition_args(WAKE_PHRASE, lambda script: script)
        self.assertIn("$grammar.Append('Jarvis wake up')", script)
        self.assertIn('SetInputToDefaultAudioDevice', script)
        self.assertNotIn('SetInputToWaveFile', script)
        self.assertNotIn('Hey Jarvis', script)
        self.assertEqual(speaker_text('Say JARVIS, stop speaking!'), 'Say the interruption phrase!')

    def test_indefinite_wait_does_not_transcribe_silence_or_end_the_session(self):
        window = legacy.SpeechWindow(start_seconds=None)
        for _ in range(12000):
            self.assertEqual(window.push(None, 0), 'listen')
        self.assertFalse(window.started)
        self.assertLessEqual(len(window.pre), 10)

    def test_worker_keeps_listening_in_background_until_explicit_sleep(self):
        reads, writes = os.pipe()
        source = os.fdopen(reads, encoding='utf-8')
        supervisor = os.fdopen(writes, 'w', encoding='utf-8', buffering=1)
        utterances = queue.SimpleQueue()
        captures = []
        events = []
        speech = []
        handled = []
        errors = []
        exits = []

        class Lease:
            def close(self):
                exits.append('microphone')

        class SpeechJob:
            starts = 0

            def spawn(self, args, **kwargs):
                script = base64.b64decode(args[-1]).decode('utf-16-le')
                if WAKE_PHRASE in script:
                    self.starts += 1
                    return FakeSpeech(0 if self.starts == 1 else None, ready=True)
                pipe = FakeSpeech(0)

                class RecordSpeech(io.BytesIO):
                    def close(self):
                        if not self.closed:
                            speech.append(self.getvalue().decode('utf-8'))
                        super().close()

                pipe.stdin = RecordSpeech()
                return pipe

            def close(self):
                exits.append('speech')

        def listen(*, cancelled, idle_interrupt, wait_for_speech):
            captures.append(wait_for_speech)
            while not (cancelled() or idle_interrupt()):
                try:
                    return utterances.get(timeout=.02)
                except queue.Empty:
                    pass
            return ''

        def handle(api, command, *args, **kwargs):
            handled.append((api.token, command, kwargs['instant'], kwargs['local_controls']))
            kwargs['say']('Ready for the next command.')
            return 'continue'

        def send(command, **kwargs):
            supervisor.write(json.dumps(dict(command=command, **kwargs)) + '\n')

        def wait_for(predicate):
            until = time.monotonic() + 6
            while not predicate() and not errors and time.monotonic() < until:
                time.sleep(.02)
            self.assertFalse(errors, errors)
            self.assertTrue(predicate(), (events, speech, handled))

        def emit(**event):
            events.append(event)

        def worker():
            try:
                ambient_worker.run_voice({'token': None}, emit, source)
            except BaseException as exc:
                errors.append(exc)

        with (patch.object(ambient_worker, 'MicrophoneLease', Lease),
              patch.object(ambient_worker, 'SpeechJob', SpeechJob),
              patch.object(legacy, 'active_desktop', return_value=True),
              patch.object(legacy, 'load_listener', return_value=listen),
              patch.object(legacy, 'handle_command', side_effect=handle)):
            thread = threading.Thread(target=worker, daemon=True)
            thread.start()
            try:
                wait_for(lambda: any(event.get('control') == 'wake' for event in events))
                send('say', message='Good evening. Local diagnostics are ready.')
                wait_for(lambda: bool(captures and speech))
                self.assertEqual(speech[0], 'Good evening. Local diagnostics are ready.')
                for _ in range(10):
                    utterances.put('')
                utterances.put('what did I save')
                wait_for(lambda: any('Verify your owner session' in words for words in speech))
                self.assertFalse(handled)
                # Commands queued during speech are processed before the next capture.
                previous_captures = len(captures)
                send('configure', token='fixture-token')
                wait_for(lambda: len(captures) > previous_captures)
                utterances.put('first command')
                utterances.put('')
                utterances.put('second command')
                wait_for(lambda: len(handled) == 2)
                self.assertEqual(handled, [('fixture-token', 'first command', False, True),
                                           ('fixture-token', 'second command', False, True)])
                self.assertTrue(all(captures))
                self.assertNotIn('sleep', [event.get('control') for event in events])
                utterances.put('Open dashboard.')
                utterances.put('Hide the dashboard.')
                wait_for(lambda: any(event.get('control') == 'hide_dashboard' for event in events))
                self.assertIn('open_dashboard', [event.get('control') for event in events])
                utterances.put('JARVIS, go to sleep.')
                wait_for(lambda: any(event.get('control') == 'sleep' for event in events))
                send('resume')
                wait_for(lambda: events[-1].get('microphone') == 'Active · listening')
                self.assertEqual([event.get('control') for event in events].count('wake'), 1)
                utterances.put('JARVIS, shut down.')
                wait_for(lambda: any(event.get('control') == 'shutdown' for event in events))
            finally:
                supervisor.close()
                thread.join(5)
                source.close()
        self.assertFalse(thread.is_alive())
        self.assertEqual(exits, ['speech', 'microphone'])
