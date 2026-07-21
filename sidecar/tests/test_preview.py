import time

FAST_MODEL_ID = "kitten-tts-micro-0.8"


def test_preview_unknown_voice_404(client, auth_headers):
    r = client.post(
        "/preview",
        headers=auth_headers,
        json={"voice": "NotAVoice", "model_id": FAST_MODEL_ID},
    )
    assert r.status_code == 404


def test_preview_not_installed_model_409(client, auth_headers):
    r = client.post(
        "/preview",
        headers=auth_headers,
        json={"voice": "Bella", "model_id": "kitten-tts-mini-0.8"},
    )
    assert r.status_code == 409


def test_preview_returns_mp3_and_is_cached(client, auth_headers):
    r1 = client.post(
        "/preview",
        headers=auth_headers,
        json={"voice": "Bella", "model_id": FAST_MODEL_ID},
    )
    assert r1.status_code == 200
    assert r1.headers["content-type"] == "audio/mpeg"
    assert len(r1.content) > 500

    t0 = time.perf_counter()
    r2 = client.post(
        "/preview",
        headers=auth_headers,
        json={"voice": "Bella", "model_id": FAST_MODEL_ID},
    )
    cached_elapsed = time.perf_counter() - t0

    assert r2.status_code == 200
    assert r2.content == r1.content  # served from the on-disk cache, byte-identical
    assert cached_elapsed < 1.0  # a cache hit should never re-run synthesis
