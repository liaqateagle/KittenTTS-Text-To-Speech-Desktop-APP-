import { getStore } from "./store";

export type ThemePreference = "system" | "light" | "dark";

export function applyTheme(pref: ThemePreference): void {
  const root = document.documentElement;
  if (pref === "system") {
    delete root.dataset.theme;
  } else {
    root.dataset.theme = pref;
  }
}

export async function getThemePreference(): Promise<ThemePreference> {
  const store = await getStore();
  return (await store.get<ThemePreference>("theme")) ?? "system";
}

export async function setThemePreference(pref: ThemePreference): Promise<void> {
  const store = await getStore();
  await store.set("theme", pref);
  applyTheme(pref);
}
