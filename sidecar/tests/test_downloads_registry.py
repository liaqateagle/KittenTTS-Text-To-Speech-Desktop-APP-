import pytest

from kitten_sidecar import downloads


def _fake_entry(tmp_path):
    return {
        "repo_id": "x/y",
        "model_path": str(tmp_path / "m.onnx"),
        "voices_path": str(tmp_path / "v.npz"),
        "voice_aliases": {},
        "speed_priors": {},
        "size_bytes": 0,
        "sha256_verified": True,
        "downloaded_at": "2026-01-01T00:00:00Z",
    }


def test_registry_roundtrip_is_atomic(tmp_path, monkeypatch):
    monkeypatch.setenv("KITTEN_MODELS_DIR", str(tmp_path))
    downloads._write_registry_atomic({"fake-model": _fake_entry(tmp_path)})

    registry = downloads._read_registry()
    assert "fake-model" in registry
    assert (tmp_path / "models.json").exists()
    assert not (tmp_path / "models.json.tmp").exists()


def test_installed_models_skips_entries_with_missing_files(tmp_path, monkeypatch):
    monkeypatch.setenv("KITTEN_MODELS_DIR", str(tmp_path))
    downloads._write_registry_atomic({"ghost-model": _fake_entry(tmp_path)})

    # neither m.onnx nor v.npz actually exist on disk
    assert downloads.installed_models() == []


def test_local_paths_raises_when_not_installed(tmp_path, monkeypatch):
    monkeypatch.setenv("KITTEN_MODELS_DIR", str(tmp_path))
    with pytest.raises(downloads.ModelNotInstalledError):
        downloads.local_paths("nope")


def test_delete_model_is_a_noop_for_unknown_id(tmp_path, monkeypatch):
    monkeypatch.setenv("KITTEN_MODELS_DIR", str(tmp_path))
    downloads.delete_model("nope")  # must not raise
