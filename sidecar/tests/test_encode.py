import io

import numpy as np
import soundfile as sf

from kitten_sidecar.encode import content_type_for, encode_audio

SR = 24000


def _sine(seconds: float = 0.5) -> np.ndarray:
    t = np.linspace(0, seconds, int(SR * seconds), endpoint=False)
    return (0.1 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def test_content_type_mapping():
    assert content_type_for("wav") == "audio/wav"
    assert content_type_for("mp3") == "audio/mpeg"
    assert content_type_for("flac") == "audio/flac"


def test_encode_wav_roundtrip():
    audio = _sine()
    data = encode_audio(audio, SR, "wav")
    out, sr = sf.read(io.BytesIO(data))
    assert sr == SR
    assert len(out) == len(audio)


def test_encode_flac_roundtrip():
    audio = _sine()
    data = encode_audio(audio, SR, "flac")
    out, sr = sf.read(io.BytesIO(data))
    assert sr == SR
    assert len(out) == len(audio)


def test_encode_mp3_produces_bytes():
    audio = _sine()
    data = encode_audio(audio, SR, "mp3")
    assert len(data) > 0
    # MP3 frame boundaries don't round-trip to an exact sample count; just confirm it decodes.
    out, sr = sf.read(io.BytesIO(data))
    assert sr == SR
    assert len(out) > 0
