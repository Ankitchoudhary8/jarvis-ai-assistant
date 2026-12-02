"""Private child worker. Audio and camera buffers are processed locally in RAM."""

import base64
import contextlib
import json
import logging
from logging.handlers import RotatingFileHandler
import psutil
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from ambient_windows import MicrophoneBusy, MicrophoneLease
from ambient_speech_policy import brief_system, short_speech, wait_speech
from ambient_diagnostics import collect_diagnostics, spoken_summary, _battery, _read
from ambient_voice import (
    ControlPipe, DesktopGuard, LocalStop, SpeechJob, VoiceSession, WAKE_PHRASE,
    end_speech_process, recognition_args, recognized_control, speaker_text,
)

MODELS = Path(__file__).resolve().parents[1] / '.runtime' / 'ambient-models'


# Record only fixed stage labels and elapsed times, never speech or command contents.
TIMING = logging.getLogger('jarvis.voice_timing')
TIMING.addHandler(logging.NullHandler())
TIMING.propagate = False


def setup_timing():
    try:
        path = Path(__file__).resolve().parents[1] / '.runtime' / 'ambient' / 'voice-timing.log'
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=128 * 1024, backupCount=1, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
        TIMING.addHandler(handler)
        TIMING.setLevel(logging.INFO)
    except OSError:
        pass  # Timing diagnostics must not stop the assistant.


def elapsed(stage, start):
    TIMING.info('%s %.3fs', stage, time.perf_counter() - start)


class TimingOutput:
    """Allowlist timing lines from legacy recognition; discard all other output."""
    PATTERN = re.compile(r'\[Timing\] Listening: (\d+\.\d+)s \| Transcription: (\d+\.\d+)s')

    def write(self, text):
        match = self.PATTERN.fullmatch(text.strip())
        if match:
            TIMING.info('capture_including_idle %ss transcription %ss', *match.groups())
        return len(text)

    def flush(self):
        pass


def wake_model():
    from openwakeword.model import Model

    files = [MODELS / name for name in ('hey_jarvis_v0.1.onnx', 'melspectrogram.onnx', 'embedding_model.onnx')]
    if not all(file.is_file() for file in files):
        raise FileNotFoundError('Local wake-word models missing.')
    return Model(wakeword_models=[str(files[0])], inference_framework='onnx',
                 melspec_model_path=str(files[1]), embedding_model_path=str(files[2]))


def local_status_reply(command):
    """Recognize a small, read-only diagnostics grammar without account or network access."""
    words = ' '.join(re.findall(r'[a-z0-9]+', command.casefold()))
    words = words.removeprefix('jarvis ')
    mapping = {
        'system diagnostics': 'all', 'run system diagnostics': 'all', 'system status': 'all',
        'check my system': 'all', 'check system status': 'all',
        'battery status': 'battery', 'check battery': 'battery', 'check my battery': 'battery',
        'what s my battery percentage': 'battery', 'what is my battery percentage': 'battery',
        'ram usage': 'memory', 'check ram': 'memory', 'check my ram': 'memory',
        'how much ram is available': 'memory', 'what is my ram usage': 'memory', 'what s my ram usage': 'memory', 'what is my cpu usage': 'cpu', 'cpu usage': 'cpu', 'check cpu': 'cpu',
        'storage status': 'disk', 'check storage': 'disk', 'disk space': 'disk',
    }
    kind = mapping.get(words)
    if not kind:
        return None
    if kind == 'all':
        return brief_system(collect_diagnostics())
    if kind == 'battery':
        battery = _battery() or {}
        pct = battery.get('percent')
        if pct is None:
            return 'Battery reading unavailable.'
        power = 'charging' if battery.get('charging') is True else 'plugged in' if battery.get('plugged') is True else 'on battery power' if battery.get('plugged') is False else 'power state unknown'
        return f'Battery is at {pct:.0f} percent, {power}.'
    if kind == 'memory':
        memory = _read(psutil.virtual_memory)
        return (f"RAM usage is {memory.percent:.0f} percent, {memory.available/(1024 ** 3):.1f} gigabytes available." if memory else 'RAM reading unavailable.')
    if kind == 'cpu':
        cpu = _read(psutil.cpu_percent, .2)
        return f'CPU usage is {cpu:.0f} percent.' if cpu is not None else 'CPU reading unavailable.'
    system_drive = os.environ.get('SystemDrive')
    disk = _read(psutil.disk_usage, system_drive + os.sep if system_drive else Path.home().anchor)
    return f"The system drive has {disk.free/(1024 ** 3):.1f} gigabytes free." if disk else 'Storage reading unavailable.'


def run_voice(policy, emit, source):
    import jarvis_voice_client_v10_1_files as voice

    control = ControlPipe(source)
    session = VoiceSession()
    desktop = DesktopGuard(voice.active_desktop)
    wait_for_report = 0
    last_status = None
    whisper_wake = False

    def allowed():
        return not control.closed.is_set() and desktop()

    def interrupted():
        return not allowed() or control.urgent.is_set()

    class ConversationAPI(voice.JarvisAPI):
        turns = ()

        def request(self, *args, **kwargs):
            if interrupted():
                raise voice.ClientError('Voice authorization or the Windows session changed.')
            return super().request(*args, **kwargs)

        def chat_payload(self, message, live, city):
            return {**super().chat_payload(message, live, city), 'conversation_context': self.turns}

        def retain_exchange(self, command, answer):
            self.turns = (*self.turns[-4:], {'role': 'user', 'content': command[:2500]},
                          {'role': 'assistant', 'content': answer[:2500]})

    api = ConversationAPI(bool(policy.get('use_memory')), False)
    loaded_listener = None
    files = voice.LocalFileSearch()
    lease = MicrophoneLease()
    speech_job = None
    try:
        speech_job = SpeechJob()
        voice.DESKTOP_INPUT = voice.MEDIA_CONTROL = voice.BROWSER_CONTROL = voice.FILE_MANAGEMENT = True

        def configure(values):
            if 'token' in values:
                token = values['token']
                new_token = token if isinstance(token, str) and token and token.isascii() and not any(c.isspace() for c in token) else None
                if api.token != new_token:
                    api.turns = ()
                    files.clear()
                api.token = new_token
            if 'use_memory' in values:
                api.use_saved_facts = values['use_memory'] is True
            if 'interruptions' in values:
                voice.BARGE_IN = values['interruptions'] is True
            if 'screen_vision' in values:
                voice.SCREEN_VISION = values['screen_vision'] is True

        configure(policy)

        def report_status(status):
            nonlocal last_status
            if status != last_status:
                last_status = status
                emit(microphone=status, phase=session.phase)

        def stop_detector():
            return LocalStop(speech_job, voice.ps_args, control.urgent.is_set, allowed, voice.BARGE_IN)

        def say(message, require_active=False):
            if interrupted() or (require_active and session.phase != 'active'):
                return
            report_status('Speaking')
            speech_started = time.perf_counter()
            detector = None
            process = None
            outcome = 'failed'
            TIMING.info('speech_start')
            try:
                detector = stop_detector()
                speech = short_speech(speaker_text(message), voice.speech_preview)
                script = voice.SPEAK_SCRIPT.replace('[void]$voice.Speak', '$voice.Rate = 1\n[void]$voice.Speak')
                process = speech_job.spawn(voice.ps_args(script), stdin=subprocess.PIPE,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                process.stdin.write(speech.encode('utf-8'))
                process.stdin.close()
                outcome = wait_speech(process, detector.stopped, control.urgent.wait)
                if outcome in {'failed', 'timeout'} and allowed():
                    report_status('Speech timed out; resuming listening' if outcome == 'timeout' else 'Windows speech output unavailable')
            except (OSError, subprocess.SubprocessError):
                if allowed():
                    report_status('Windows speech output unavailable')
            finally:
                try:
                    end_speech_process(process)
                finally:
                    try:
                        if detector is not None:
                            detector.close()
                    finally:
                        TIMING.info('speech_result %s', outcome)
                        elapsed('speech_output', speech_started)
            control.urgent.wait(.24)  # Let room echo decay before opening full recognition.

        class AmbientStreamSpeech(voice.StreamSpeech):
            def __init__(self):
                super().__init__(popen=speech_job.spawn)

            def emit(self, text):
                if self.proc is None:
                    report_status('Speaking')
                super().emit(speaker_text(text))

        def stream(api, message, live, city):
            try:
                return voice.stream_chat_interruptible(api, message, live, city,
                                                       speech_factory=AmbientStreamSpeech,
                                                       detector_factory=stop_detector)
            finally:
                control.urgent.wait(.24)

        def transition(command):
            nonlocal wait_for_report
            if command in {'wake', 'resume'}:
                previously_active = session.phase == 'active'
                session.apply(command)
                wait_for_report = time.monotonic() + 3 if command == 'wake' else 0
                if command == 'wake':
                    emit(control='wake', phase='active', microphone='Collecting local diagnostics')
                elif not previously_active:
                    report_status('Active · listening')
            elif command == 'sleep':
                if session.phase == 'active':
                    say('Standing by.')
                session.apply('sleep')
                api.turns = ()
                files.clear()
                wait_for_report = 0
                emit(control='sleep', phase='standby', microphone='Standby')
            elif command == 'shutdown':
                say('Shutting down.')
                session.apply('shutdown')
                emit(control='shutdown', phase='standby', microphone='Off')
            elif command in {'open_dashboard', 'hide_dashboard'}:
                emit(control=command, phase=session.phase)

        def approve():
            reply = loaded_listener(cancelled=interrupted)
            command = recognized_control(reply)
            if command in {'sleep', 'shutdown'}:
                transition(command)
                return ''
            return reply

        while allowed() and session.phase != 'stopped':
            pending = control.drain()
            for values in pending:
                command = values['command']
                if command == 'configure':
                    configure(values)
                elif command == 'say':
                    message = values.get('message')
                    if session.phase == 'active' and isinstance(message, str) and message.strip():
                        wait_for_report = 0
                        say(message[:1200], require_active=True)
                else:
                    transition(command)
                if session.phase == 'stopped':
                    return
            if wait_for_report:
                remaining = wait_for_report - time.monotonic()
                if remaining > 0:
                    control.ready.wait(min(.2, remaining))
                    continue
                wait_for_report = 0
            if session.phase == 'standby' and whisper_wake:
                if loaded_listener is None:
                    report_status('Preparing offline wake recognition')
                    loaded_listener = voice.load_listener(offline=True)
                report_status('Listening locally for JARVIS, wake up')
                phrase = loaded_listener(cancelled=interrupted, idle_interrupt=control.ready.is_set, wait_for_speech=True)
                if phrase and not interrupted() and not control.ready.is_set() and recognized_control(phrase) == 'wake':
                    transition('wake')
                continue
            if session.phase == 'standby':
                recognizer = speech_job.spawn(recognition_args(WAKE_PHRASE, voice.ps_args), stdin=subprocess.DEVNULL,
                                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                recognizing = threading.Event()

                def check_ready(pipe):
                    if pipe.readline().strip() == b'READY':
                        recognizing.set()

                try:
                    report_status('Starting Windows wake recognizer')
                    ready_reader = threading.Thread(target=check_ready, args=(recognizer.stdout,), daemon=True)
                    ready_reader.start()
                    ready_deadline = time.monotonic() + 12
                    while allowed() and not control.ready.wait(.08):
                        if recognizing.is_set():
                            report_status('Listening for JARVIS, wake up')
                        result = recognizer.poll()
                        if result == 0:
                            transition('wake')
                            break
                        if result is not None or (not recognizing.is_set() and time.monotonic() >= ready_deadline):
                            whisper_wake = True
                            report_status('Windows wake recognition unavailable; switching to offline Whisper')
                            break
                finally:
                    end_speech_process(recognizer)
                    ready_reader.join(timeout=.5)
                    recognizer.stdout.close()
                last_status = None
                continue
            if loaded_listener is None:
                report_status('Preparing local recognition')
                loaded_listener = voice.load_listener(offline=True)
                if interrupted():
                    continue
            report_status('Active · listening')
            command = loaded_listener(cancelled=interrupted, idle_interrupt=control.ready.is_set,
                                      wait_for_speech=True)
            if not command or interrupted():
                continue
            last_status = None
            intent = recognized_control(command)
            if intent is not None:
                transition(intent)
                continue
            report_status('Processing command')
            query_started = time.perf_counter()
            status_reply = local_status_reply(command)
            if status_reply is not None:
                elapsed('local_diagnostic', query_started)
                say(status_reply, require_active=True)
                continue
            if not api.token:
                say('Verify your owner session in the dashboard to use personalized commands.', require_active=True)
                continue
            command_started = time.perf_counter()
            try:
                voice.handle_command(api, command, False, '', say=lambda text: say(text, require_active=True),
                                     listen=approve, local_controls=True, file_search=files,
                                     instant=False, stream=stream)
            except voice.ClientError:
                say('The request could not be completed.', require_active=True)
            finally:
                elapsed('command_including_response', command_started)
    finally:
        if speech_job is not None:
            speech_job.close()
        lease.close()


def estimate_posture(points):
    for shoulder, hip, knee, ankle in ((11, 23, 25, 27), (12, 24, 26, 28)):
        if not all(getattr(points[index], 'visibility', 0) >= .65 for index in (shoulder, hip, knee, ankle)):
            continue
        thigh = abs(points[knee].y - points[hip].y)
        shin = abs(points[ankle].y - points[knee].y)
        torso = abs(points[hip].y - points[shoulder].y)
        if shin >= .07 and torso >= .10:
            if thigh < shin * .60:
                return 'Likely seated'
            if thigh > shin * .85:
                return 'Likely upright'
    return 'Uncertain'


def pose_detector():
    import mediapipe as mp

    asset = MODELS / 'pose_landmarker_lite.task'
    if not asset.is_file():
        raise FileNotFoundError('Local pose model missing.')
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(asset)), num_poses=1,
        output_segmentation_masks=False,
    )
    return mp, mp.tasks.vision.PoseLandmarker.create_from_options(options)


def run_camera(policy, emit):
    import cv2
    from jarvis_voice_client_v10_1_files import active_desktop

    cv2.setNumThreads(1)
    mp, detector = pose_detector()
    camera = None
    try:
        camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 320)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 240)
        if not camera.isOpened():
            emit(camera='Webcam unavailable')
            return
        while active_desktop():
            ok, frame = camera.read()
            if not ok:
                emit(camera='Webcam read failed')
                return
            frame = cv2.resize(frame, (320, 240), interpolation=cv2.INTER_AREA)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            result = detector.detect(image)
            points = result.pose_landmarks[0] if result.pose_landmarks else None
            state = {'camera': 'On · processing locally', 'presence': 'Person detected' if points else 'No person detected',
                     'posture': estimate_posture(points) if points and policy['posture'] else None}
            if policy['preview']:
                encoded, jpeg = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 65])
                if encoded:
                    state['preview'] = base64.b64encode(jpeg).decode('ascii')
            emit(**state)
            time.sleep(.45 if policy['preview'] else 1.2)
    finally:
        if camera is not None:
            camera.release()
        detector.close()


def main():
    out = sys.stdout

    def emit(**state):
        print(json.dumps(state), file=out, flush=True)

    kind = sys.argv[1] if len(sys.argv) == 2 else ''
    if kind not in {'microphone', 'camera'}:
        return 2
    try:
        policy = json.loads(sys.stdin.readline(8192))
        if kind == 'microphone':
            setup_timing()
            with contextlib.redirect_stdout(TimingOutput()):
                run_voice(policy, emit, sys.stdin)
        else:
            with open(os.devnull, 'w', encoding='utf-8') as quiet, contextlib.redirect_stdout(quiet):
                run_camera(policy, emit)
    except MicrophoneBusy:
        emit(microphone='Another JARVIS listener is active')
    except (ImportError, FileNotFoundError):
        emit(**{kind: 'Local dependencies or model files unavailable'})
    except Exception as error:
        emit(**{kind: f'Device or processing unavailable ({type(error).__name__})'})
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
