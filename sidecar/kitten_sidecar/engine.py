"""KittenTTS engine wrapper: espeak-ng wiring, model pool with LRU eviction.

Import order matters: the espeak-ng environment variables below must be set before anything
imports `kittentts` (which imports `phonemizer.backend.EspeakBackend` at class-construction
time, not at import time — but we set this at module import for safety and to keep the fix in
one obvious place). See progress.md Phase 0 for why this is required on a machine with no
system espeak-ng install.
"""
from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict

import espeakng_loader

os.environ.setdefault("PHONEMIZER_ESPEAK_LIBRARY", espeakng_loader.get_library_path())
os.environ.setdefault("PHONEMIZER_ESPEAK_DATA_PATH", espeakng_loader.get_data_path())

import numpy as np  # noqa: E402
from kittentts.onnx_model import KittenTTS_1_Onnx  # noqa: E402

from kitten_sidecar import downloads  # noqa: E402
from kitten_sidecar.models import MODEL_BY_ID  # noqa: E402


class UnknownModelError(KeyError):
    pass


class ModelNotInstalledError(KeyError):
    """Raised when a request names a real catalog model_id that hasn't been downloaded yet.

    Distinct from UnknownModelError (which means the id isn't in the catalog at all) so the API
    layer can return a 409 "download it first" instead of a 404 "no such thing".
    """


class ModelPool:
    """Keeps at most `max_loaded` KittenTTS instances resident, evicting least-recently-used.

    A single lock serializes both pool mutation and inference calls. This is a single-user
    desktop sidecar handling one synthesis request at a time in practice; a global lock is the
    simplest correct thing and avoids relying on undocumented thread-safety of the phonemizer
    backend across concurrent calls.
    """

    def __init__(self, max_loaded: int = 2):
        self.max_loaded = max_loaded
        self._instances: "OrderedDict[str, KittenTTS_1_Onnx]" = OrderedDict()
        self._lock = threading.Lock()

    def _load(self, model_id: str) -> KittenTTS_1_Onnx:
        if model_id not in MODEL_BY_ID:
            raise UnknownModelError(model_id)
        try:
            files = downloads.local_paths(model_id)
        except downloads.ModelNotInstalledError:
            raise ModelNotInstalledError(model_id) from None
        return KittenTTS_1_Onnx(
            model_path=str(files.model_path),
            voices_path=str(files.voices_path),
            speed_priors=files.speed_priors,
            voice_aliases=files.voice_aliases,
        )

    def get(self, model_id: str) -> KittenTTS_1_Onnx:
        with self._lock:
            instance = self._instances.pop(model_id, None)
            if instance is not None:
                self._instances[model_id] = instance  # mark as most-recently-used
                return instance

            instance = self._load(model_id)
            self._instances[model_id] = instance
            while len(self._instances) > self.max_loaded:
                self._instances.popitem(last=False)
            return instance

    @property
    def loaded_ids(self) -> list[str]:
        with self._lock:
            return list(self._instances.keys())

    def synthesize(
        self,
        model_id: str,
        voice: str,
        text: str,
        speed: float = 1.0,
        clean_text: bool = True,
    ) -> np.ndarray:
        with self._lock:
            instance = self._instances.get(model_id)
            if instance is None:
                instance = self._load(model_id)
                self._instances[model_id] = instance
                while len(self._instances) > self.max_loaded:
                    self._instances.popitem(last=False)
            else:
                self._instances.move_to_end(model_id)

            # Invalid voice raises ValueError from inside KittenTTS_1_Onnx._prepare_inputs.
            audio = instance.generate(text, voice=voice, speed=speed, clean_text=clean_text)
            return np.asarray(audio, dtype=np.float32).squeeze()


class Engine:
    def __init__(self, max_loaded: int = 2):
        self.pool = ModelPool(max_loaded=max_loaded)
        self.start_time = time.monotonic()

    @property
    def uptime_s(self) -> float:
        return time.monotonic() - self.start_time

    def synthesize(self, model_id: str, voice: str, text: str, speed: float, clean_text: bool) -> np.ndarray:
        return self.pool.synthesize(model_id, voice, text, speed=speed, clean_text=clean_text)
