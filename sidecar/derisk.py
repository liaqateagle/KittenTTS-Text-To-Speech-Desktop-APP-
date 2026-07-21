"""Phase 0 de-risk script (see plan.md section 9).

Verifies, on this Windows dev machine:
  - kittentts loads and synthesizes without a system espeak-ng install
    (wiring phonemizer to the bundled espeakng_loader DLL instead)
  - measures cold-load time and synth latency for kitten-tts-mini-0.8
  - confirms output WAV is 24kHz mono float32-derived audio

Run: uv run python derisk.py
"""
import os
import time

import espeakng_loader

# Must run before kittentts imports phonemizer.backend.EspeakBackend,
# since kittentts never wires this up itself (see METADATA/onnx_model.py).
os.environ["PHONEMIZER_ESPEAK_LIBRARY"] = espeakng_loader.get_library_path()
os.environ["PHONEMIZER_ESPEAK_DATA_PATH"] = espeakng_loader.get_data_path()

from kittentts import KittenTTS  # noqa: E402

MODEL = "KittenML/kitten-tts-mini-0.8"
TEXT = "This is a de-risking test of KittenTTS running fully offline on Windows."
OUT = "derisk_output.wav"

print(f"[1/3] Loading {MODEL} ...")
t0 = time.perf_counter()
model = KittenTTS(MODEL)
load_s = time.perf_counter() - t0
print(f"      loaded in {load_s:.2f}s")

print("[2/3] Synthesizing ...")
t0 = time.perf_counter()
model.generate_to_file(TEXT, OUT, voice="Jasper", speed=1.0)
synth_s = time.perf_counter() - t0
print(f"      synthesized in {synth_s:.2f}s")

print("[3/3] Verifying output ...")
import soundfile as sf

info = sf.info(OUT)
print(f"      samplerate={info.samplerate} channels={info.channels} "
      f"duration={info.duration:.2f}s frames={info.frames}")

assert info.samplerate == 24000, "expected 24kHz output"
assert info.channels == 1, "expected mono output"

print("\nOK — synthesis works without a system espeak-ng install.")
print(f"load={load_s:.2f}s synth={synth_s:.2f}s audio_duration={info.duration:.2f}s")
