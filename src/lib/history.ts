import { appDataDir, join } from "@tauri-apps/api/path";
import { exists, mkdir, remove, writeFile } from "@tauri-apps/plugin-fs";
import { getStore } from "./store";
import type { AudioFormat, HistoryRecord } from "./types";

async function historyDir(): Promise<string> {
  const dir = await join(await appDataDir(), "history");
  if (!(await exists(dir))) await mkdir(dir, { recursive: true });
  return dir;
}

export async function listHistory(): Promise<HistoryRecord[]> {
  const store = await getStore();
  return (await store.get<HistoryRecord[]>("history")) ?? [];
}

async function saveHistory(records: HistoryRecord[]): Promise<void> {
  const store = await getStore();
  await store.set("history", records);
}

export interface AddHistoryParams {
  text: string;
  model_id: string;
  voice: string;
  speed: number;
  format: AudioFormat;
}

export async function addHistoryRecord(
  audioBytes: Uint8Array,
  meta: AddHistoryParams,
): Promise<HistoryRecord> {
  const dir = await historyDir();
  const id = crypto.randomUUID();
  const audio_path = await join(dir, `${id}.${meta.format}`);
  await writeFile(audio_path, audioBytes);

  const record: HistoryRecord = {
    id,
    created_at: new Date().toISOString(),
    audio_path,
    size_bytes: audioBytes.byteLength,
    ...meta,
  };

  const records = await listHistory();
  records.unshift(record);
  await saveHistory(records);
  return record;
}

export async function deleteHistoryRecord(id: string): Promise<void> {
  const records = await listHistory();
  const target = records.find((r) => r.id === id);
  if (target) {
    try {
      await remove(target.audio_path);
    } catch {
      // file already gone — still drop the record
    }
  }
  await saveHistory(records.filter((r) => r.id !== id));
}

/** Deletes every history entry's audio file and clears the record list. Returns bytes freed. */
export async function clearHistory(): Promise<number> {
  const records = await listHistory();
  let reclaimed = 0;
  for (const r of records) {
    reclaimed += r.size_bytes;
    try {
      await remove(r.audio_path);
    } catch {
      // file already gone
    }
  }
  await saveHistory([]);
  return reclaimed;
}
