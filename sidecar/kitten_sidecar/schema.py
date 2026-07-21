"""Pydantic models — single source of truth for the sidecar HTTP contract.

Phase 7's build.py emits these as JSON Schema -> TS types (json-schema-to-typescript) so the
Rust/React sides never hand-duplicate these shapes. See plan.md section 5.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

AudioFormat = Literal["wav", "mp3", "flac"]
ChunkStrategy = Literal["sentence", "none"]


class VoiceInfo(BaseModel):
    id: str
    gender: Literal["female", "male"]
    descriptor: str
    language: str = "en-US"


class ModelCatalogEntry(BaseModel):
    id: str
    repo_id: str
    label: str
    params: str
    approx_size_bytes: int
    notes: str


class CatalogResponse(BaseModel):
    models: list[ModelCatalogEntry]
    voices: list[VoiceInfo]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    loaded_models: list[str]
    uptime_s: float


class SynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=50_000)
    model_id: str
    voice: str
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    clean_text: bool = True
    format: AudioFormat = "wav"
    sample_rate: int = 24000
    chunk_strategy: ChunkStrategy = "sentence"
    seed: Optional[int] = None


class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None


JobState = Literal["downloading", "complete", "error", "cancelled"]


class InstalledModelInfo(BaseModel):
    id: str
    model_path: str
    voices_path: str
    size_bytes: int
    sha256_verified: bool
    downloaded_at: str


class DownloadStartResponse(BaseModel):
    job_id: str


class PreviewRequest(BaseModel):
    voice: str
    model_id: str


class JobEvent(BaseModel):
    pct: float
    bytes: int
    total: int
    speed_bps: float
    state: JobState
    error: Optional[str] = None
