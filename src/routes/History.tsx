import { useEffect, useMemo, useState } from "react";
import { save } from "@tauri-apps/plugin-dialog";
import { copyFile } from "@tauri-apps/plugin-fs";
import { convertFileSrc } from "@tauri-apps/api/core";
import { clearHistory, deleteHistoryRecord, listHistory } from "../lib/history";
import type { HistoryRecord } from "../lib/types";
import type { StudioPrefill } from "./Studio";

interface Props {
  onRegenerate: (prefill: StudioPrefill) => void;
}

export function History({ onRegenerate }: Props) {
  const [records, setRecords] = useState<HistoryRecord[]>([]);
  const [search, setSearch] = useState("");
  const [voiceFilter, setVoiceFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [clearedMb, setClearedMb] = useState<string | null>(null);

  function refresh() {
    listHistory()
      .then(setRecords)
      .catch((e) => setError(String(e)));
  }

  useEffect(() => {
    refresh();
  }, []);

  const voiceOptions = useMemo(
    () => Array.from(new Set(records.map((r) => r.voice))).sort(),
    [records],
  );

  const filtered = records.filter((r) => {
    if (voiceFilter && r.voice !== voiceFilter) return false;
    if (search && !r.text.toLowerCase().includes(search.toLowerCase())) return false;
    return true;
  });

  async function handleDelete(id: string) {
    await deleteHistoryRecord(id);
    refresh();
  }

  async function handleExport(record: HistoryRecord) {
    const path = await save({
      defaultPath: `kittentts-${record.id}.${record.format}`,
      filters: [{ name: record.format.toUpperCase(), extensions: [record.format] }],
    });
    if (!path) return;
    try {
      await copyFile(record.audio_path, path);
    } catch (e) {
      setError(String(e));
    }
  }

  async function handleClearAll() {
    const reclaimed = await clearHistory();
    setRecords([]);
    setError(null);
    setClearedMb((reclaimed / 1_000_000).toFixed(1));
  }

  return (
    <main className="page">
      <div className="page-head">
        <h1>History</h1>
        <p>Every generation is saved here — replay, tweak, or export any of them.</p>
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {clearedMb && (
        <p className="status-line" role="status">
          Cleared history — reclaimed {clearedMb} MB.
        </p>
      )}

      <div className="history-toolbar">
        <input
          type="text"
          placeholder="Search text…"
          aria-label="Search history by text"
          value={search}
          onChange={(e) => setSearch(e.currentTarget.value)}
        />
        <select
          value={voiceFilter}
          aria-label="Filter history by voice"
          onChange={(e) => setVoiceFilter(e.currentTarget.value)}
        >
          <option value="">All voices</option>
          {voiceOptions.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </select>
        <button onClick={handleClearAll} disabled={records.length === 0}>
          Clear All
        </button>
      </div>

      {records.length === 0 && (
        <div className="empty">
          <span className="paw" aria-hidden="true">
            🐾
          </span>
          Nothing here yet — head to the Studio and generate something.
        </div>
      )}
      {records.length > 0 && filtered.length === 0 && (
        <div className="empty">No history matches this search or filter.</div>
      )}

      <ul className="history-list">
        {filtered.map((r) => (
          <li key={r.id} className="history-row">
            <p className="history-text">{r.text}</p>
            <p className="history-sub">
              <span className="badge badge-accent">{r.voice}</span>
              <span className="badge">{r.model_id}</span>
              <span className="badge">{r.speed.toFixed(2)}×</span>
              <span className="badge">{r.format.toUpperCase()}</span>
              <span className="status-line">{new Date(r.created_at).toLocaleString()}</span>
            </p>
            {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
            <audio controls src={convertFileSrc(r.audio_path)} aria-label={`Playback for: ${r.text}`} />
            <div className="history-actions">
              <button
                className="btn-sm"
                onClick={() =>
                  onRegenerate({
                    text: r.text,
                    model_id: r.model_id,
                    voice: r.voice,
                    speed: r.speed,
                    format: r.format,
                  })
                }
              >
                ↻ Regenerate
              </button>
              <button className="btn-sm" onClick={() => handleExport(r)}>
                ⤓ Export
              </button>
              <button
                className="btn-sm"
                onClick={() => handleDelete(r.id)}
                aria-label={`Delete history entry: ${r.text}`}
              >
                🗑 Delete
              </button>
            </div>
          </li>
        ))}
      </ul>
    </main>
  );
}
