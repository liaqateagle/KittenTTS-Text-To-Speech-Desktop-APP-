"""Static catalog: the 4 KittenTTS v0.8 model variants and 8 voices.

Ground truth per plan.md section 1 (verified 2026-07-20). The upstream repo does not publish
per-voice metadata (age, accent, timbre) or per-model quality notes, so the descriptive fields
here are authored by us for the UI.
"""
from __future__ import annotations

from kitten_sidecar.schema import ModelCatalogEntry, VoiceInfo

# Mini leads: best quality, and its config carries no per-voice speed priors, so every voice is
# naturally paced at speed 1.0 (unlike the nano variants, whose 0.8 female-voice priors read
# slowly). Micro is the lighter option. The nano variants were dropped deliberately.
MODEL_CATALOG: list[ModelCatalogEntry] = [
    ModelCatalogEntry(
        id="kitten-tts-mini-0.8",
        repo_id="KittenML/kitten-tts-mini-0.8",
        label="Mini",
        params="80M",
        approx_size_bytes=79 * 1024 * 1024,
        notes="Best quality · recommended",
    ),
    ModelCatalogEntry(
        id="kitten-tts-micro-0.8",
        repo_id="KittenML/kitten-tts-micro-0.8",
        label="Micro",
        params="40M",
        approx_size_bytes=41 * 1024 * 1024,
        notes="Lighter & faster",
    ),
]

MODEL_BY_ID: dict[str, ModelCatalogEntry] = {m.id: m for m in MODEL_CATALOG}

VOICE_CATALOG: list[VoiceInfo] = [
    VoiceInfo(id="Bella", gender="female", descriptor="Warm and conversational", language="en-US"),
    VoiceInfo(id="Jasper", gender="male", descriptor="Calm and measured", language="en-US"),
    VoiceInfo(id="Luna", gender="female", descriptor="Bright and expressive", language="en-US"),
    VoiceInfo(id="Bruno", gender="male", descriptor="Deep and steady", language="en-US"),
    VoiceInfo(id="Rosie", gender="female", descriptor="Crisp and energetic", language="en-US"),
    VoiceInfo(id="Hugo", gender="male", descriptor="Friendly and light", language="en-US"),
    VoiceInfo(id="Kiki", gender="female", descriptor="Soft and youthful", language="en-US"),
    VoiceInfo(id="Leo", gender="male", descriptor="Confident and clear", language="en-US"),
]

VOICE_BY_ID: dict[str, VoiceInfo] = {v.id: v for v in VOICE_CATALOG}
