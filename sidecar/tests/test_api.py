FAST_MODEL_ID = "kitten-tts-micro-0.8"


def test_health_requires_auth(client):
    r = client.get("/health")
    assert r.status_code == 401


def test_health_rejects_bad_token(client):
    r = client.get("/health", headers={"Authorization": "Bearer wrong"})
    assert r.status_code == 401


def test_health_ok(client, auth_headers):
    r = client.get("/health", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "uptime_s" in body


def test_catalog_shape(client, auth_headers):
    r = client.get("/catalog", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert len(body["models"]) == 2
    assert len(body["voices"]) == 8
    assert {m["id"] for m in body["models"]} == {
        "kitten-tts-mini-0.8",
        "kitten-tts-micro-0.8",
    }
    assert {v["id"] for v in body["voices"]} == {
        "Bella", "Jasper", "Luna", "Bruno", "Rosie", "Hugo", "Kiki", "Leo",
    }


def test_synthesize_unknown_model_404(client, auth_headers):
    r = client.post(
        "/synthesize",
        headers=auth_headers,
        json={"text": "hi", "model_id": "does-not-exist", "voice": "Bella"},
    )
    assert r.status_code == 404


def test_synthesize_not_installed_409(client, auth_headers):
    # kitten-tts-mini-0.8 is a real catalog entry but never downloaded in this test session
    # (only FAST_MODEL_ID is, via the conftest fixture) — must not silently trigger a download.
    r = client.post(
        "/synthesize",
        headers=auth_headers,
        json={"text": "hi", "model_id": "kitten-tts-mini-0.8", "voice": "Bella"},
    )
    assert r.status_code == 409


def test_synthesize_invalid_voice_400(client, auth_headers):
    r = client.post(
        "/synthesize",
        headers=auth_headers,
        json={"text": "hi", "model_id": FAST_MODEL_ID, "voice": "NotAVoice"},
    )
    assert r.status_code == 400


def test_synthesize_wav(client, auth_headers):
    r = client.post(
        "/synthesize",
        headers=auth_headers,
        json={
            "text": "This is a pytest synthesis check.",
            "model_id": FAST_MODEL_ID,
            "voice": "Bella",
            "format": "wav",
        },
    )
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"
    assert len(r.content) > 1000


def test_synthesize_mp3_and_flac(client, auth_headers):
    for fmt, content_type in (("mp3", "audio/mpeg"), ("flac", "audio/flac")):
        r = client.post(
            "/synthesize",
            headers=auth_headers,
            json={
                "text": "Format check.",
                "model_id": FAST_MODEL_ID,
                "voice": "Leo",
                "format": fmt,
            },
        )
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == content_type


def test_health_reflects_loaded_models_after_synthesis(client, auth_headers):
    r = client.get("/health", headers=auth_headers)
    assert FAST_MODEL_ID in r.json()["loaded_models"]
