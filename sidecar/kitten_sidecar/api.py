"""FastAPI routes. Every route requires `Authorization: Bearer <token>` (plan.md section 2).

No `from __future__ import annotations` here deliberately: it defers annotations to strings,
and FastAPI resolves the `_auth: AuthDep` parameter (a name local to `create_app`) via
`typing.get_type_hints` against the function's module globals — which can't see closure
locals, so the dependency silently fails to bind and `_auth` gets misread as a plain query
param. Keep annotations eager in files that build FastAPI dependencies inside closures.
"""

import asyncio
import hmac
import json
import struct
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from kitten_sidecar import __version__, downloads
from kitten_sidecar.chunking import chunk_text
from kitten_sidecar.encode import content_type_for, encode_audio
from kitten_sidecar.engine import Engine, ModelNotInstalledError, UnknownModelError
from kitten_sidecar.models import MODEL_CATALOG, VOICE_BY_ID, VOICE_CATALOG
from kitten_sidecar.schema import (
    CatalogResponse,
    DownloadStartResponse,
    HealthResponse,
    InstalledModelInfo,
    PreviewRequest,
    SynthesizeRequest,
)

# Fixed sentence for every voice preview — plan.md section 5 ("Short fixed sentence for a
# voice, cached on disk"). Same text for all voices so the previews are directly comparable.
PREVIEW_TEXT = "Hello! This is a quick preview of my voice."

# Origins a browser tab could plausibly send; nothing legitimate should ever match, since the
# only intended caller is the Rust proxy (which sends no Origin header at all). Blunts
# DNS-rebinding / malicious-webpage-hits-localhost attacks per plan.md section 2.
_ALLOWED_ORIGINS: set[str] = set()


def create_app(token: str, engine: Engine) -> FastAPI:
    app = FastAPI(title="kitten-sidecar", version=__version__)
    app.state.token = token
    app.state.engine = engine

    def require_auth(request: Request) -> None:
        origin = request.headers.get("origin")
        if origin is not None and origin not in _ALLOWED_ORIGINS:
            raise HTTPException(status_code=403, detail="origin not allowed")

        auth = request.headers.get("authorization", "")
        scheme, _, presented = auth.partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(presented, request.app.state.token):
            raise HTTPException(status_code=401, detail="missing or invalid bearer token")

    AuthDep = Annotated[None, Depends(require_auth)]

    @app.get("/health", response_model=HealthResponse)
    def health(_auth: AuthDep) -> HealthResponse:
        return HealthResponse(
            status="ok",
            version=__version__,
            loaded_models=engine.pool.loaded_ids,
            uptime_s=engine.uptime_s,
        )

    @app.get("/catalog", response_model=CatalogResponse)
    def catalog(_auth: AuthDep) -> CatalogResponse:
        return CatalogResponse(models=MODEL_CATALOG, voices=VOICE_CATALOG)

    @app.post("/synthesize")
    def synthesize(req: SynthesizeRequest, _auth: AuthDep) -> Response:
        try:
            audio = engine.synthesize(
                model_id=req.model_id,
                voice=req.voice,
                text=req.text,
                speed=req.speed,
                clean_text=req.clean_text,
            )
        except UnknownModelError:
            raise HTTPException(status_code=404, detail=f"unknown model_id: {req.model_id}")
        except ModelNotInstalledError:
            raise HTTPException(
                status_code=409,
                detail=f"model '{req.model_id}' is not installed — download it first",
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        body = encode_audio(audio, sample_rate=req.sample_rate, fmt=req.format)
        return Response(content=body, media_type=content_type_for(req.format))

    @app.post("/synthesize/stream")
    def synthesize_stream(req: SynthesizeRequest, _auth: AuthDep) -> StreamingResponse:
        """Chunked synthesis: each sentence-sized piece is synthesized and streamed as a
        length-prefixed WAV frame (`>I` big-endian byte count + raw WAV bytes) as soon as it's
        ready, so a client can start playing chunk 1 while chunk 2 is still rendering. WAV only
        — every chunk must be an independently decodable file, which rules out mp3/flac framing
        without a lot more work for a Polish-phase feature. See progress.md for the first-chunk
        latency caveat: HTTP error codes for a bad request still work (validated below, before
        any bytes are sent), but a failure *after* streaming starts can only truncate the
        stream — there is no way to attach an HTTP error status once the 200 has gone out.
        """
        if req.format != "wav":
            raise HTTPException(status_code=400, detail="streaming only supports format=wav")
        if req.voice not in VOICE_BY_ID:
            raise HTTPException(status_code=404, detail=f"unknown voice: {req.voice}")

        pieces = chunk_text(req.text, req.chunk_strategy)
        if not pieces:
            raise HTTPException(status_code=400, detail="text is empty")

        # Preflight-load the model so a bad model_id comes back as a real HTTP status instead
        # of a truncated stream, and so the first chunk isn't paying cold-load latency too.
        try:
            engine.pool.get(req.model_id)
        except UnknownModelError:
            raise HTTPException(status_code=404, detail=f"unknown model_id: {req.model_id}")
        except ModelNotInstalledError:
            raise HTTPException(
                status_code=409,
                detail=f"model '{req.model_id}' is not installed — download it first",
            )

        def stream():
            for piece in pieces:
                audio = engine.synthesize(
                    model_id=req.model_id,
                    voice=req.voice,
                    text=piece,
                    speed=req.speed,
                    clean_text=req.clean_text,
                )
                body = encode_audio(audio, sample_rate=req.sample_rate, fmt="wav")
                yield struct.pack(">I", len(body)) + body

        return StreamingResponse(stream(), media_type="application/octet-stream")

    @app.post("/preview")
    def preview(req: PreviewRequest, _auth: AuthDep) -> Response:
        if req.voice not in VOICE_BY_ID:
            raise HTTPException(status_code=404, detail=f"unknown voice: {req.voice}")

        cache_path = downloads.previews_dir() / f"{req.model_id}__{req.voice}.mp3"
        if not cache_path.exists():
            try:
                audio = engine.synthesize(
                    model_id=req.model_id,
                    voice=req.voice,
                    text=PREVIEW_TEXT,
                    speed=1.0,
                    clean_text=True,
                )
            except UnknownModelError:
                raise HTTPException(status_code=404, detail=f"unknown model_id: {req.model_id}")
            except ModelNotInstalledError:
                raise HTTPException(
                    status_code=409,
                    detail=f"model '{req.model_id}' is not installed — download it first",
                )
            cache_path.write_bytes(encode_audio(audio, sample_rate=24000, fmt="mp3"))

        return Response(content=cache_path.read_bytes(), media_type="audio/mpeg")

    @app.get("/models", response_model=list[InstalledModelInfo])
    def list_models(_auth: AuthDep) -> list[InstalledModelInfo]:
        return downloads.installed_models()

    @app.post("/models/{model_id}/download", response_model=DownloadStartResponse)
    def download_model(model_id: str, _auth: AuthDep) -> DownloadStartResponse:
        try:
            job_id = downloads.start_download(model_id)
        except downloads.UnknownModelError:
            raise HTTPException(status_code=404, detail=f"unknown model_id: {model_id}")
        return DownloadStartResponse(job_id=job_id)

    @app.get("/jobs/{job_id}/events")
    async def job_events(job_id: str, _auth: AuthDep) -> StreamingResponse:
        async def stream():
            while True:
                snapshot = downloads.job_snapshot(job_id)
                if snapshot is None:
                    yield f"event: error\ndata: {json.dumps({'error': 'unknown job_id'})}\n\n"
                    return
                yield f"data: {snapshot.model_dump_json()}\n\n"
                if snapshot.state in ("complete", "error", "cancelled"):
                    return
                await asyncio.sleep(0.25)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/cancel/{job_id}")
    def cancel_job(job_id: str, _auth: AuthDep) -> dict:
        downloads.cancel_job(job_id)
        return {"ok": True}

    @app.delete("/models/{model_id}")
    def delete_model(model_id: str, _auth: AuthDep) -> dict:
        installed = downloads.installed_models()
        is_loaded = model_id in engine.pool.loaded_ids
        if is_loaded and len(installed) == 1:
            raise HTTPException(
                status_code=409,
                detail="cannot delete the only installed model while it's active",
            )
        downloads.delete_model(model_id)
        return {"ok": True}

    @app.post("/models/{model_id}/activate", response_model=HealthResponse)
    def activate_model(model_id: str, _auth: AuthDep) -> HealthResponse:
        try:
            engine.pool.get(model_id)
        except UnknownModelError:
            raise HTTPException(status_code=404, detail=f"unknown model_id: {model_id}")
        except ModelNotInstalledError:
            raise HTTPException(
                status_code=409,
                detail=f"model '{model_id}' is not installed — download it first",
            )
        return HealthResponse(
            status="ok",
            version=__version__,
            loaded_models=engine.pool.loaded_ids,
            uptime_s=engine.uptime_s,
        )

    return app
