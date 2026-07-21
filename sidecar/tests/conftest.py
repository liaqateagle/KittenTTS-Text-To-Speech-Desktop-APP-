import os
import time

import pytest
from fastapi.testclient import TestClient

from kitten_sidecar.api import create_app
from kitten_sidecar.engine import Engine

TOKEN = "test-token"

# Micro is the smaller of the two catalog models — use it everywhere a real model load is needed
# so the suite stays fast once weights are cached locally.
FAST_MODEL_ID = "kitten-tts-micro-0.8"


@pytest.fixture(scope="session", autouse=True)
def models_dir(tmp_path_factory: pytest.TempPathFactory):
    """Points the download manager at a throwaway directory for the whole test session, so
    tests never touch (or depend on) a developer's real installed-models directory."""
    path = tmp_path_factory.mktemp("kitten-models")
    os.environ["KITTEN_MODELS_DIR"] = str(path)
    return path


@pytest.fixture(scope="session")
def engine() -> Engine:
    return Engine(max_loaded=2)


@pytest.fixture(scope="session")
def client(engine: Engine) -> TestClient:
    app = create_app(token=TOKEN, engine=engine)
    return TestClient(app)


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(scope="session", autouse=True)
def install_fast_model(models_dir):
    """Downloads the smallest model once per test session, for real, against the real HF CDN —
    so /synthesize and the model-management tests have something actually installed to work
    with. Phase 4 made engine.py require a locally-installed model; nothing implicitly
    downloads on synthesize anymore (see progress.md)."""
    from kitten_sidecar import downloads

    job_id = downloads.start_download(FAST_MODEL_ID)
    snap = None
    for _ in range(600):  # up to ~60s
        snap = downloads.job_snapshot(job_id)
        if snap.state in ("complete", "error", "cancelled"):
            break
        time.sleep(0.1)
    assert snap is not None and snap.state == "complete", f"model install failed: {snap}"
