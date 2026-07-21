import { useEffect, useState } from "react";
import { getCatalog } from "../lib/ipc";
import { getFavouriteVoices, toggleFavouriteVoice } from "../lib/store";
import type { CatalogResponse, VoiceInfo } from "../lib/types";

interface Props {
  onSelectVoice: (voiceId: string) => void;
}

// Deterministic warm gradient per voice so each avatar is distinct but on-palette.
const AVATAR_GRADIENTS = [
  "linear-gradient(135deg, #ff9a5a, #f2604b)",
  "linear-gradient(135deg, #ffb36b, #ff7a5c)",
  "linear-gradient(135deg, #f177a6, #e8608b)",
  "linear-gradient(135deg, #f8a05c, #ef6f6f)",
  "linear-gradient(135deg, #f6c15c, #f2884b)",
  "linear-gradient(135deg, #ff8f7a, #e85c7a)",
  "linear-gradient(135deg, #ffab5e, #f26a5f)",
  "linear-gradient(135deg, #f59f6f, #e8738b)",
];

function avatarFor(voiceId: string): string {
  let h = 0;
  for (let i = 0; i < voiceId.length; i++) h = (h * 31 + voiceId.charCodeAt(i)) >>> 0;
  return AVATAR_GRADIENTS[h % AVATAR_GRADIENTS.length];
}

export function Voices({ onSelectVoice }: Props) {
  const [catalog, setCatalog] = useState<CatalogResponse | null>(null);
  const [favourites, setFavourites] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);

  useEffect(() => {
    getCatalog()
      .then(setCatalog)
      .catch((e) => setError(String(e)));
    getFavouriteVoices()
      .then(setFavourites)
      .catch(() => {});
  }, []);

  async function toggleFavourite(voiceId: string, e: React.MouseEvent) {
    e.stopPropagation();
    setFavourites(await toggleFavouriteVoice(voiceId));
  }

  function playPreview(voiceId: string, e: React.MouseEvent) {
    e.stopPropagation();
    const audio = new Audio(`/voice-previews/${voiceId}.mp3`);
    setPlaying(voiceId);
    audio.addEventListener("ended", () => setPlaying(null));
    audio.play().catch(() => setPlaying(null));
  }

  function onCardKeyDown(voiceId: string, e: React.KeyboardEvent<HTMLDivElement>) {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onSelectVoice(voiceId);
    }
  }

  const voices = catalog?.voices ?? [];
  const sorted = [...voices].sort((a, b) => {
    const af = favourites.includes(a.id) ? 0 : 1;
    const bf = favourites.includes(b.id) ? 0 : 1;
    return af - bf;
  });

  return (
    <main className="page">
      <div className="page-head">
        <h1>Voices</h1>
        <p>Eight little voices — tap ★ to pin your favourites, or a card to use it.</p>
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!catalog && !error && <p className="status-line">Loading voices…</p>}

      <div className="voice-grid">
        {sorted.map((v: VoiceInfo) => {
          const isFav = favourites.includes(v.id);
          return (
            <div
              key={v.id}
              className="voice-card"
              role="button"
              tabIndex={0}
              aria-label={`Select ${v.id} as the active voice`}
              onClick={() => onSelectVoice(v.id)}
              onKeyDown={(e) => onCardKeyDown(v.id, e)}
            >
              <div className="voice-card-header">
                <span className="voice-avatar" style={{ background: avatarFor(v.id) }} aria-hidden="true">
                  {v.id[0]}
                </span>
                <span className="voice-id">
                  <span className="voice-name">{v.id}</span>
                  <span className="voice-sub">{v.gender} · English (US)</span>
                </span>
                <button
                  className={`favourite-star${isFav ? " active" : ""}`}
                  onClick={(e) => toggleFavourite(v.id, e)}
                  aria-label={isFav ? `Remove ${v.id} from favourites` : `Add ${v.id} to favourites`}
                >
                  {isFav ? "★" : "☆"}
                </button>
              </div>

              <p className="voice-descriptor">{v.descriptor}</p>

              <div className="voice-card-footer">
                <button
                  className="btn-sm preview-btn"
                  onClick={(e) => playPreview(v.id, e)}
                  disabled={playing === v.id}
                  aria-label={`Play preview of ${v.id}`}
                >
                  {playing === v.id ? "♪ Playing…" : "▶ Preview"}
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </main>
  );
}
