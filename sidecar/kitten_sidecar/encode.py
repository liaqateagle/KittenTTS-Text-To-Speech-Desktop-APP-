"""Audio encoding — wav/mp3/flac, all via libsndfile through soundfile.

Verified in Phase 0 de-risk (progress.md) that libsndfile 1.2.2 has native MP3 write support,
so no extra encoder dependency (ffmpeg/lameenc/pydub) is needed.
"""
from __future__ import annotations

import io

import numpy as np
import soundfile as sf

# 16-bit PCM for WAV (not 32-bit float): universally compatible for playback and export in
# any player, matching the reference implementation. float32 WAV is technically fine in Chromium
# but trips up some external tools; PCM_16 is the safe lingua franca and half the size.
_SUBTYPE = {
    "wav": "PCM_16",
    "flac": "PCM_16",
    "mp3": None,
}

_CONTENT_TYPE = {
    "wav": "audio/wav",
    "flac": "audio/flac",
    "mp3": "audio/mpeg",
}


def content_type_for(fmt: str) -> str:
    return _CONTENT_TYPE[fmt]


def encode_audio(audio: np.ndarray, sample_rate: int, fmt: str) -> bytes:
    """Encode a mono float32 waveform to bytes in the given format."""
    buf = io.BytesIO()
    subtype = _SUBTYPE[fmt]
    sf.write(buf, audio, sample_rate, format=fmt.upper(), subtype=subtype)
    return buf.getvalue()
