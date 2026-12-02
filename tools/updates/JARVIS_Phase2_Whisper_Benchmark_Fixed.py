"""Offline benchmark of JARVIS speech recognition. No microphone, network or project edits."""
import argparse
import base64
import io
import json
import os
import re
import statistics
import subprocess
import sys
import time
import wave
import importlib.metadata
from pathlib import Path

PHRASES = ('Battery status', 'RAM usage', 'Open Calculator', 'JARVIS, wake up')
PROFILES = [('base', 0), ('base', 2), ('base', 4), ('tiny.en', 2)]

# Disallow model downloads even if a cached model lacks an auxiliary file.
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'


def normalize(s):
    return ' '.join(re.findall(r'[a-z0-9]+', s.lower()))


def matches(expected, actual):
    expected, actual = normalize(expected), normalize(actual)
    # Recognize RAM as either a word or spelled letters, not fuzzy matches.
    actual = actual.replace('r a m', 'ram')
    return expected == actual


def synthesize():
    # Windows System.Speech produces synthetic WAV audio in RAM. No recording.
    script = r'''$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    foreach ($phrase in @('Battery status','RAM usage','Open Calculator','JARVIS, wake up')) {
        $stream = New-Object System.IO.MemoryStream
        try {
            $voice.SetOutputToWaveStream($stream)
            $voice.Speak($phrase)
            $voice.SetOutputToNull()
            [Console]::WriteLine([Convert]::ToBase64String($stream.ToArray()))
        } finally { $stream.Dispose() }
    }
} finally { $voice.Dispose() }
'''
    encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    p = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-EncodedCommand',encoded], capture_output=True, text=True, timeout=30, check=True)
    clips = [line.strip() for line in p.stdout.splitlines() if line.strip()]
    if len(clips) != len(PHRASES) or any(not base64.b64decode(x, validate=True).startswith(b'RIFF') for x in clips):
        raise RuntimeError('Unexpected synthetic WAV output')
    return clips


def wav_array(clip):
    """Decode synthetic PCM WAV to the same mono float32 array used by JARVIS."""
    import numpy as np
    with wave.open(io.BytesIO(base64.b64decode(clip, validate=True)), 'rb') as w:
        channels, width, rate, count = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        if not (1 <= channels <= 2 and width == 2 and 8000 <= rate <= 96000 and 0 < count <= rate * 20):
            raise ValueError('Expected short 16-bit PCM WAV')
        raw = w.readframes(count)
    audio = np.frombuffer(raw, dtype='<i2').astype(np.float32).reshape(-1, channels).mean(axis=1) / 32768.0
    if rate != 16000:
        # Linear interpolation is sufficient for this synthetic comparison;
        # all profiles receive identical audio, not a microphone recording.
        n = max(1, round(len(audio) * 16000 / rate))
        audio = np.interp(np.arange(n) * rate / 16000, np.arange(len(audio)), audio)
    return np.ascontiguousarray(audio, dtype=np.float32)


def error_result(model_name, threads, stage, exc):
    import traceback
    frames = traceback.extract_tb(exc.__traceback__)
    where = ' > '.join(f'{Path(f.filename).name}:{f.lineno}:{f.name}' for f in frames[-5:])
    # No source lines, environment variables, microphone data or full paths.
    message = str(exc).replace(str(Path.home()), '[HOME]').replace(str(Path.cwd()), '[WORKSPACE]')
    message = re.sub(r'(?i)(?:hf_|gsk_|sk-)[a-z0-9_-]{8,}', '[REDACTED]', message)
    return dict(model=model_name, threads=threads, status='failed', stage=stage,
                error_type=type(exc).__name__, detail=message[:350], where=where)


def benchmark(model_name, threads, clips):
    stage = 'imports'
    try:
        import numpy as np
        from faster_whisper import WhisperModel
        stage = 'WAV decode'
        audio_clips = [wav_array(clip) for clip in clips]
        if len(audio_clips) != len(PHRASES):
            raise ValueError('Wrong number of audio clips')
        stage = 'model load'
        kwargs = dict(device='cpu', compute_type='int8', local_files_only=True)
        if threads:
            kwargs['cpu_threads'] = threads
        start = time.perf_counter()
        model = WhisperModel(model_name, **kwargs)
        load_seconds = time.perf_counter()-start
        beam = 5 if os.environ.get('JARVIS_ACCURATE_VOICE') == '1' else 1
        stage = 'model warmup'
        segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language='en', beam_size=beam, vad_filter=False)
        list(segments)
        rows = []
        for expected, audio in zip(PHRASES, audio_clips):
            stage = 'transcribe: ' + expected
            start = time.perf_counter()
            segments, _ = model.transcribe(audio, language='en', beam_size=beam, vad_filter=True,
                                           vad_parameters={'min_silence_duration_ms':500}, task='transcribe', condition_on_previous_text=False)
            result = ' '.join(s.text.strip() for s in segments).strip()
            seconds = time.perf_counter()-start
            stage = 'score: ' + expected
            rows.append({'phrase':expected,'seconds':round(seconds,3),'match':matches(expected,result),'recognized':result[:100]})
        stage = 'summarize'
        return {'model':model_name,'threads':threads,'status':'ok','beam':beam,'load_seconds':round(load_seconds,3),'median_seconds':round(statistics.median(r['seconds'] for r in rows),3),'matches':sum(r['match'] for r in rows),'rows':rows}
    except Exception as exc:
        return error_result(model_name, threads, stage, exc)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', nargs=2, metavar=('MODEL','THREADS'))
    args=parser.parse_args()
    if args.worker:
        model, threads=args.worker
        if (model,int(threads)) not in PROFILES:
            raise SystemExit('Unknown benchmark profile')
        try:
            result=benchmark(model,int(threads),json.load(sys.stdin))
        except Exception as exc:
            result={'model':model,'threads':int(threads),'status':'benchmark failed','error_type':type(exc).__name__}
        print(json.dumps(result))
        return
    if sys.platform != 'win32':
        raise SystemExit('Run this benchmark on the Windows JARVIS laptop.')
    # Do not compete with an active JARVIS instance. User must exit from tray first.
    try:
        clips=synthesize()
    except Exception as exc:
        raise SystemExit('Synthetic speech unavailable: '+type(exc).__name__)
    print('JARVIS offline recognition benchmark: synthetic audio only; no project edits.',flush=True)
    print('Use the results to choose a profile; no settings are changed automatically.',flush=True)
    for package in ('faster-whisper','ctranslate2','numpy','av'):
        try:
            print(package, importlib.metadata.version(package), flush=True)
        except importlib.metadata.PackageNotFoundError:
            print(package, 'not installed', flush=True)
    for name, threads in PROFILES:
        print(f'PROFILE {name} threads={threads or "default"}',flush=True)
        try:
            p=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--worker',name,str(threads)],input=json.dumps(clips),text=True,capture_output=True,timeout=150)
            if p.returncode:
                print('  worker failed, exit code',p.returncode,flush=True)
                continue
            r=json.loads(p.stdout.strip().splitlines()[-1])
            if r['status']!='ok':
                print(' ',r['status'],r.get('error_type',''), 'at', r.get('stage','unknown'),flush=True)
                print('  detail:',r.get('detail',''),flush=True)
                print('  location:',r.get('where',''),flush=True)
                continue
            print(f"  beam={r['beam']} load={r['load_seconds']}s median={r['median_seconds']}s matched={r['matches']}/{len(PHRASES)}",flush=True)
            for row in r['rows']:
                print(f"  {row['phrase']}: {row['seconds']}s {'PASS' if row['match'] else 'MISMATCH'} | recognized={row['recognized']!r}",flush=True)
        except subprocess.TimeoutExpired:
            print('  profile timed out; worker stopped',flush=True)
        except (ValueError,IndexError,OSError) as exc:
            print('  benchmark output unavailable:',type(exc).__name__,flush=True)
    print('BENCHMARK COMPLETE: no files, models, or JARVIS settings changed.',flush=True)

if __name__=='__main__':
    main()
