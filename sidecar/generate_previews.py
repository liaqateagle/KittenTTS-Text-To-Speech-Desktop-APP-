"""One-off/repeatable dev utility: renders the 8 static voice-preview clips shipped in
public/voice-previews/ (Phase 5, plan.md section 7 — "instant-play preview button using
pre-rendered clips, no model load needed").

Run with KITTEN_MODELS_DIR pointed at wherever a model is actually installed, e.g. the real
Tauri app-data dir on this machine:

    KITTEN_MODELS_DIR="$APPDATA/com.kittentts.desktop/models" uv run python generate_previews.py

Re-run whenever PREVIEW_MODEL_ID or the voice roster changes.
"""
import sys
from pathlib import Path

from kitten_sidecar.encode import encode_audio
from kitten_sidecar.engine import Engine
from kitten_sidecar.models import VOICE_CATALOG

PREVIEW_MODEL_ID = "kitten-tts-mini-0.8"
PREVIEW_TEXT = "Hello! This is a quick preview of my voice."
OUT_DIR = Path(__file__).resolve().parent.parent / "public" / "voice-previews"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    engine = Engine()

    for voice in VOICE_CATALOG:
        print(f"Rendering {voice.id} ...")
        audio = engine.synthesize(
            model_id=PREVIEW_MODEL_ID,
            voice=voice.id,
            text=PREVIEW_TEXT,
            speed=1.0,
            clean_text=True,
        )
        out_path = OUT_DIR / f"{voice.id}.mp3"
        out_path.write_bytes(encode_audio(audio, sample_rate=24000, fmt="mp3"))
        print(f"  -> {out_path} ({out_path.stat().st_size} bytes)")

    print("\nDone.")


if __name__ == "__main__":
    main()
