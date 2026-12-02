
import av
import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

RECORD_SECONDS = 8
MODEL_SIZE = "base"
TARGET_RATE = 16000

print("=" * 45)
print(" JARVIS - WHISPER NEURAL VOICE ENGINE")
print("=" * 45)

print("Loading Whisper AI model...")

model = WhisperModel(
    MODEL_SIZE,
    device="cpu",
    compute_type="int8"
)

print("Whisper AI is ready.")


def listen():
    device = sd.query_devices(kind="input")
    sample_rate = int(device["default_samplerate"])

    print(f"Microphone: {device['name']}")
    print("\nListening... Speak now.", flush=True)

    audio = sd.rec(
        int(RECORD_SECONDS * sample_rate),
        samplerate=sample_rate,
        channels=1,
        dtype="float32"
    )

    sd.wait()

    print("Processing your voice...")

    audio = audio.flatten()

    if np.max(np.abs(audio)) < 0.003:
        print("No clear audio detected.")
        return ""

    # Convert microphone audio to 16 kHz.
    if sample_rate != TARGET_RATE:

        frame = av.AudioFrame.from_ndarray(
            audio.reshape(1, -1),
            format="flt",
            layout="mono"
        )

        frame.sample_rate = sample_rate

        resampler = av.AudioResampler(
            format="flt",
            layout="mono",
            rate=TARGET_RATE
        )

        frames = resampler.resample(frame)
        frames += resampler.resample(None)

        audio = np.concatenate([
            item.to_ndarray().flatten()
            for item in frames
        ])

    audio = np.ascontiguousarray(
        audio,
        dtype=np.float32
    )

    # Send audio directly to Whisper.
    segments, info = model.transcribe(
    audio,
    language="en",
    

        beam_size=5,
        vad_filter=True,
        task="transcribe",
        condition_on_previous_text=False
    )

    text = " ".join(
        segment.text.strip()
        for segment in segments
    ).strip()

    if not text:
        print("JARVIS: No speech recognized.")
        return ""

    print(f"Language: {info.language}")
    print(f"YOU: {text}")

    return text


if __name__ == "__main__":

    try:
        command = listen()

        if command:
            print("\nVOICE RECOGNITION SUCCESSFUL")
        else:
            print("\nPlease try speaking again.")

    except KeyboardInterrupt:
        print("\nVoice engine stopped.")

    except Exception:
        import traceback
        traceback.print_exc()
