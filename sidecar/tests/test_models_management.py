FAST_MODEL_ID = "kitten-tts-micro-0.8"


def test_models_list_includes_installed(client, auth_headers):
    r = client.get("/models", headers=auth_headers)
    assert r.status_code == 200
    ids = {m["id"] for m in r.json()}
    assert FAST_MODEL_ID in ids


def test_download_unknown_model_404(client, auth_headers):
    r = client.post("/models/does-not-exist/download", headers=auth_headers)
    assert r.status_code == 404


def test_job_events_unknown_job_streams_error(client, auth_headers):
    with client.stream("GET", "/jobs/does-not-exist/events", headers=auth_headers) as r:
        assert r.status_code == 200
        body = "".join(r.iter_text())
    assert "unknown job_id" in body


def test_activate_not_installed_model_409(client, auth_headers):
    r = client.post("/models/kitten-tts-mini-0.8/activate", headers=auth_headers)
    assert r.status_code == 409


def test_activate_unknown_model_404(client, auth_headers):
    r = client.post("/models/does-not-exist/activate", headers=auth_headers)
    assert r.status_code == 404


def test_activate_installed_model(client, auth_headers):
    r = client.post(f"/models/{FAST_MODEL_ID}/activate", headers=auth_headers)
    assert r.status_code == 200
    assert FAST_MODEL_ID in r.json()["loaded_models"]


def test_delete_blocked_when_only_model_active(client, auth_headers):
    # Relies on test_activate_installed_model above having loaded FAST_MODEL_ID, and on it
    # being the only model ever installed in this test session — same shared-state trade-off
    # as the rest of this session-scoped test suite.
    r = client.delete(f"/models/{FAST_MODEL_ID}", headers=auth_headers)
    assert r.status_code == 409


def test_delete_unknown_model_is_a_noop(client, auth_headers):
    r = client.delete("/models/does-not-exist", headers=auth_headers)
    assert r.status_code == 200
