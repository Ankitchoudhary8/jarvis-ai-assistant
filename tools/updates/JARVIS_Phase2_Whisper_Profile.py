"""Phase 2E: pin benchmarked offline Whisper profile; privacy-safe timing only.
Run from the JARVIS workspace with the assistant exited. No network or model downloads.
"""
import ast
from datetime import datetime
from pathlib import Path
import shutil
import sys

REL = Path('backend/jarvis_voice_client_v10_1_files.py')
OLD = 'def load_listener(*, offline=False):\n    import av\n    import numpy as np\n    import sounddevice as sd\n    from faster_whisper import WhisperModel\n\n    print(\'Loading Turbo Whisper model (base, CPU INT8)...\', flush=True)\n    model = WhisperModel(\'base\', device=\'cpu\', compute_type=\'int8\', local_files_only=offline)\n    beam = 5 if os.environ.get("JARVIS_ACCURATE_VOICE") == "1" else 1\n    # Warm the model without using a microphone or contacting the JARVIS API.\n    segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language=\'en\', beam_size=beam, vad_filter=False)\n    list(segments)\n    print(\'TURBO LISTENER READY | automatic end-of-speech | English\', flush=True)\n\n    def listen(*, cancelled=None, idle_interrupt=None, wait_for_speech=False):\n        rate = int(sd.query_devices(kind=\'input\')[\'default_samplerate\'])\n        block = max(1, round(rate * 0.03))\n        window = SpeechWindow(frame_seconds=block / rate, start_seconds=None if wait_for_speech else 6)\n        started = time.perf_counter()\n        print(\'Listening... Speak now.\', flush=True)\n        with sd.InputStream(samplerate=rate, channels=1, dtype=\'float32\', blocksize=block) as stream:\n            while True:\n                if (cancelled and cancelled()) or (idle_interrupt and not window.started and idle_interrupt()):\n                    return \'\'\n                data, overflowed = stream.read(block)\n                if overflowed:\n                    print(\'Audio dropped. Please repeat the whole command.\', flush=True)\n                    return \'\'\n                data = data.reshape(-1).copy()\n                if not np.isfinite(data).all():\n                    return \'\'\n                rms = float(np.sqrt(np.mean(data * data)))\n                status = window.push(data, rms)\n                if status != \'listen\':\n                    break\n        recorded = time.perf_counter() - started\n        if status != \'ready\':\n            if status == \'too_long\':\n                print(\'Command too long. Please use a shorter complete command.\', flush=True)\n            return \'\'\n        if cancelled and cancelled():\n            return \'\'\n        audio = np.concatenate(window.frames).astype(np.float32, copy=False)\n        if rate != 16000:\n            frame = av.AudioFrame.from_ndarray(audio.reshape(1, -1), format=\'flt\', layout=\'mono\')\n            frame.sample_rate = rate\n            resampler = av.AudioResampler(format=\'flt\', layout=\'mono\', rate=16000)\n            frames = resampler.resample(frame) + resampler.resample(None)\n            if not frames:\n                return \'\'\n            audio = np.concatenate([f.to_ndarray().reshape(-1) for f in frames])\n        audio = np.ascontiguousarray(audio, dtype=np.float32)\n        print(\'Processing your voice...\', flush=True)\n        started = time.perf_counter()\n        segments, _ = model.transcribe(audio, language=\'en\', beam_size=beam, vad_filter=True,\n                                       vad_parameters={\'min_silence_duration_ms\': 500},\n                                       task=\'transcribe\', condition_on_previous_text=False)\n        text = \' \'.join(s.text.strip() for s in segments).strip()\n        print(f\'[Timing] Listening: {recorded:.2f}s | Transcription: {time.perf_counter() - started:.2f}s\', flush=True)\n        if text:\n            print(\'YOU:\', text, flush=True)\n        return text\n    return listen'
NEW = 'def load_listener(*, offline=False):\n    import av\n    import numpy as np\n    import sounddevice as sd\n    from faster_whisper import WhisperModel\n\n    print(\'Loading Turbo Whisper model (base, CPU INT8)...\', flush=True)\n    # Pin the benchmarked profile only for the background offline worker.\n    profile = {\'cpu_threads\': 4} if offline else {}\n    model = WhisperModel(\'base\', device=\'cpu\', compute_type=\'int8\', local_files_only=offline, **profile)\n    beam = 5 if os.environ.get("JARVIS_ACCURATE_VOICE") == "1" else 1\n    import logging\n    timing = logging.getLogger(\'jarvis.voice_timing\')\n    if offline:\n        timing.info(\'whisper_profile base cpu_int8 threads=4 beam=%d\', beam)\n    # Warm the model without using a microphone or contacting the JARVIS API.\n    segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language=\'en\', beam_size=beam, vad_filter=False)\n    list(segments)\n    print(\'TURBO LISTENER READY | automatic end-of-speech | English\', flush=True)\n\n    def listen(*, cancelled=None, idle_interrupt=None, wait_for_speech=False):\n        rate = int(sd.query_devices(kind=\'input\')[\'default_samplerate\'])\n        block = max(1, round(rate * 0.03))\n        window = SpeechWindow(frame_seconds=block / rate, start_seconds=None if wait_for_speech else 6)\n        started = time.perf_counter()\n        print(\'Listening... Speak now.\', flush=True)\n        with sd.InputStream(samplerate=rate, channels=1, dtype=\'float32\', blocksize=block) as stream:\n            while True:\n                if (cancelled and cancelled()) or (idle_interrupt and not window.started and idle_interrupt()):\n                    return \'\'\n                data, overflowed = stream.read(block)\n                if overflowed:\n                    print(\'Audio dropped. Please repeat the whole command.\', flush=True)\n                    return \'\'\n                data = data.reshape(-1).copy()\n                if not np.isfinite(data).all():\n                    return \'\'\n                rms = float(np.sqrt(np.mean(data * data)))\n                status = window.push(data, rms)\n                if status != \'listen\':\n                    break\n        recorded = time.perf_counter() - started\n        if status != \'ready\':\n            if status == \'too_long\':\n                print(\'Command too long. Please use a shorter complete command.\', flush=True)\n            return \'\'\n        if cancelled and cancelled():\n            return \'\'\n        audio = np.concatenate(window.frames).astype(np.float32, copy=False)\n        if rate != 16000:\n            frame = av.AudioFrame.from_ndarray(audio.reshape(1, -1), format=\'flt\', layout=\'mono\')\n            frame.sample_rate = rate\n            resampler = av.AudioResampler(format=\'flt\', layout=\'mono\', rate=16000)\n            frames = resampler.resample(frame) + resampler.resample(None)\n            if not frames:\n                return \'\'\n            audio = np.concatenate([f.to_ndarray().reshape(-1) for f in frames])\n        audio = np.ascontiguousarray(audio, dtype=np.float32)\n        print(\'Processing your voice...\', flush=True)\n        started = time.perf_counter()\n        segments, _ = model.transcribe(audio, language=\'en\', beam_size=beam, vad_filter=True,\n                                       vad_parameters={\'min_silence_duration_ms\': 500},\n                                       task=\'transcribe\', condition_on_previous_text=False)\n        text = \' \'.join(s.text.strip() for s in segments).strip()\n        decoded = time.perf_counter() - started\n        if offline:\n            timing.info(\'whisper_audio %.2fs decode %.3fs\', len(audio) / 16000, decoded)\n        print(f\'[Timing] Listening: {recorded:.2f}s | Transcription: {decoded:.2f}s\', flush=True)\n        if text:\n            print(\'YOU:\', text, flush=True)\n        return text\n    return listen'


def patched(source):
    tree = ast.parse(source)
    matches = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'load_listener']
    if len(matches) != 1:
        raise ValueError('Expected exactly one load_listener function')
    node = matches[0]
    lines = source.splitlines(keepends=True)
    actual = ''.join(lines[node.lineno-1:node.end_lineno]).rstrip('\n')
    if actual == NEW:
        return source
    if actual != OLD:
        raise ValueError('Unexpected load_listener source; no changes applied')
    replacement = ''.join(lines[:node.lineno-1]) + NEW + ('\n' if lines[node.end_lineno-1].endswith('\n') else '') + ''.join(lines[node.end_lineno:])
    compile(replacement, str(REL), 'exec')
    return replacement


def main():
    path = Path.cwd() / REL
    if not path.is_file():
        raise SystemExit('Run from the JARVIS project root.')
    original = path.read_bytes()
    source = original.decode('utf-8-sig').replace('\r\n', '\n')
    try:
        result = patched(source)
    except (ValueError, SyntaxError) as exc:
        raise SystemExit('UPDATE STOPPED: ' + str(exc)) from None
    if result == source:
        print('PHASE 2E WHISPER PROFILE ALREADY INSTALLED')
        return
    backup = Path.cwd() / '.backups' / ('phase2e-whisper-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f')) / REL
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup)
    temp = path.with_name(path.name + '.phase2e.tmp')
    created = False
    try:
        with temp.open('x', encoding='utf-8-sig' if original.startswith(b'\xef\xbb\xbf') else 'utf-8', newline='\r\n' if b'\r\n' in original else '\n') as f:
            created = True
            f.write(result)
        compile(temp.read_text(encoding='utf-8-sig'), str(REL), 'exec')
        if path.read_bytes() != original:
            raise RuntimeError('Source changed during update; no replacement made.')
        temp.replace(path)
    finally:
        if created and temp.exists():
            temp.unlink()
    print('PHASE 2E WHISPER PROFILE INSTALLED')
    print('Backup:', backup)
    print('Offline profile: Base, CPU INT8, 4 threads; existing beam preference retained.')
    print('Restart JARVIS normally. Timing log includes audio duration and decode time.')


if __name__ == '__main__':
    main()
