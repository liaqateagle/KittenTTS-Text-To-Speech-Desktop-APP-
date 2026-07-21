// Persisted app state (favourite voices, generation history) via tauri-plugin-store — one JSON
// file in the app data dir, autosaved. Deliberately not the sidecar's concern: this is
// client-side UI state, not synthesis state.
import { load, type Store } from "@tauri-apps/plugin-store";

let storePromise: Promise<Store> | null = null;

function getStore(): Promise<Store> {
  if (!storePromise) storePromise = load("app-state.json", { autoSave: true });
  return storePromise;
}

export async function getFavouriteVoices(): Promise<string[]> {
  const store = await getStore();
  return (await store.get<string[]>("favourite_voices")) ?? [];
}

export async function toggleFavouriteVoice(voiceId: string): Promise<string[]> {
  const current = await getFavouriteVoices();
  const next = current.includes(voiceId)
    ? current.filter((id) => id !== voiceId)
    : [...current, voiceId];
  const store = await getStore();
  await store.set("favourite_voices", next);
  return next;
}

export { getStore };
