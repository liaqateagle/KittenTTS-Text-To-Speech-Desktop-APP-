import { useEffect, useState } from "react";
import {
  activateModel,
  deleteModel,
  downloadModel,
  listModels,
  onDownloadProgress,
} from "../../lib/ipc";
import type { CatalogResponse, DownloadProgressEvent, InstalledModelInfo } from "../../lib/types";

interface Props {
  catalog: CatalogResponse | null;
  onInstalledChanged?: () => void;
}

function formatMb(bytes: number): string {
  return (bytes / 1_000_000).toFixed(1);
}

export function ModelManager({ catalog, onInstalledChanged }: Props) {
  const [installed, setInstalled] = useState<InstalledModelInfo[]>([]);
  const [progress, setProgress] = useState<Record<string, DownloadProgressEvent>>({});
  const [error, setError] = useState<string | null>(null);

  function refresh() {
    listModels()
      .then(setInstalled)
      .then(onInstalledChanged)
      .catch((e) => setError(String(e)));
  }

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleDownload(modelId: string) {
    setError(null);
    try {
      const jobId = await downloadModel(modelId);
      const unlisten = await onDownloadProgress(jobId, (evt) => {
        setProgress((prev) => ({ ...prev, [modelId]: evt }));
        if (evt.state === "complete") {
          unlisten();
          refresh();
        } else if (evt.state === "error" || evt.state === "cancelled") {
          unlisten();
          if (evt.error) setError(evt.error);
        }
      });
    } catch (e) {
      setError(String(e));
    }
  }

  async function handleActivate(modelId: string) {
    setError(null);
    try {
      await activateModel(modelId);
    } catch (e) {
      setError(String(e));
    }
  }

  async function handleDelete(modelId: string) {
    setError(null);
    try {
      await deleteModel(modelId);
      refresh();
    } catch (e) {
      setError(String(e));
    }
  }

  const installedIds = new Set(installed.map((m) => m.id));

  return (
    <section className="card model-panel">
      <div className="panel-head">
        <h2>Models</h2>
        <p>Download a voice model to start generating. Larger models sound better; smaller ones are faster.</p>
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!catalog && <p className="status-line">Loading catalog…</p>}

      <ul className="model-list">
        {catalog?.models.map((m) => {
          const isInstalled = installedIds.has(m.id);
          const prog = progress[m.id];
          const downloading = prog?.state === "downloading";
          return (
            <li key={m.id} className="model-row">
              <span className="model-thumb" aria-hidden="true">
                🐈
              </span>
              <span className="model-label">
                <strong>{m.label}</strong>
                <small>
                  {m.params} · {m.notes}
                </small>
              </span>

              {isInstalled && <span className="badge badge-accent">Installed</span>}
              {downloading && (
                <span className="progress" role="status" aria-live="polite">
                  <span className="progress-track">
                    <span className="progress-fill" style={{ width: `${prog.pct}%` }} />
                  </span>
                  {prog.pct.toFixed(0)}% · {formatMb(prog.bytes)}/{formatMb(prog.total)} MB
                </span>
              )}

              <span className="model-actions">
                {!isInstalled && !downloading && (
                  <button className="btn-sm" onClick={() => handleDownload(m.id)} aria-label={`Download ${m.label}`}>
                    ⤓ Download
                  </button>
                )}
                {isInstalled && (
                  <button className="btn-sm" onClick={() => handleActivate(m.id)} aria-label={`Activate ${m.label}`}>
                    Activate
                  </button>
                )}
                {isInstalled && (
                  <button
                    className="btn-sm btn-ghost"
                    onClick={() => handleDelete(m.id)}
                    aria-label={`Delete ${m.label}`}
                  >
                    Delete
                  </button>
                )}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
