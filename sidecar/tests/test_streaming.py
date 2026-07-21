import io
import struct

import soundfile as sf

FAST_MODEL_ID = "kitten-tts-micro-0.8"


def _parse_frames(body: bytes) -> list[bytes]:
    frames = []
    offset = 0
    while offset < len(body):
        (length,) = struct.unpack_from(">I", body, offset)
        offset += 4
        frames.append(body[offset : offset + length])
        offset += length
    return frames


def test_stream_rejects_non_wav_format(client, auth_headers):
    r = client.post(
        "/synthesize/stream",
        headers=auth_headers,
        json={"text": "hi", "model_id": FAST_MODEL_ID, "voice": "Bella", "format": "mp3"},
    )
    assert r.status_code == 400


def test_stream_unknown_voice_404(client, auth_headers):
    r = client.post(
        "/synthesize/stream",
        headers=auth_headers,
        json={"text": "hi", "model_id": FAST_MODEL_ID, "voice": "NotAVoice"},
    )
    assert r.status_code == 404


def test_stream_not_installed_model_409(client, auth_headers):
    r = client.post(
        "/synthesize/stream",
        headers=auth_headers,
        json={"text": "hi", "model_id": "kitten-tts-mini-0.8", "voice": "Bella"},
    )
    assert r.status_code == 409


def test_stream_yields_one_frame_per_sentence_each_a_valid_wav(client, auth_headers):
    text = "This is chunk one. This is chunk two. This is chunk three."
    r = client.post(
        "/synthesize/stream",
        headers=auth_headers,
        json={
            "text": text,
            "model_id": FAST_MODEL_ID,
            "voice": "Bella",
            "chunk_strategy": "sentence",
        },
    )
    assert r.status_code == 200
    frames = _parse_frames(r.content)
    assert len(frames) == 3

    for frame in frames:
        info = sf.info(io.BytesIO(frame))
        assert info.samplerate == 24000
        assert info.channels == 1
        assert info.frames > 0


def test_stream_none_strategy_yields_single_frame(client, auth_headers):
    text = "This is chunk one. This is chunk two."
    r = client.post(
        "/synthesize/stream",
        headers=auth_headers,
        json={
            "text": text,
            "model_id": FAST_MODEL_ID,
            "voice": "Bella",
            "chunk_strategy": "none",
        },
    )
    assert r.status_code == 200
    frames = _parse_frames(r.content)
    assert len(frames) == 1
