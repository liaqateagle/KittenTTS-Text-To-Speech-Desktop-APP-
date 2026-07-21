import { useEffect, useState } from "react";
import { Studio, type StudioPrefill } from "./routes/Studio";
import { Voices } from "./routes/Voices";
import { History } from "./routes/History";
import { Settings } from "./routes/Settings";
import { applyTheme, getThemePreference, setThemePreference, type ThemePreference } from "./lib/theme";
import "./App.css";

type Route = "studio" | "voices" | "history" | "settings";

const NAV: { id: Route; label: string; icon: string }[] = [
  { id: "studio", label: "Studio", icon: "🎙️" },
  { id: "voices", label: "Voices", icon: "🐾" },
  { id: "history", label: "History", icon: "🕘" },
  { id: "settings", label: "Settings", icon: "⚙️" },
];

const THEMES: { id: ThemePreference; label: string }[] = [
  { id: "system", label: "Auto" },
  { id: "light", label: "Light" },
  { id: "dark", label: "Dark" },
];

function App() {
  const [route, setRoute] = useState<Route>("studio");
  const [prefill, setPrefill] = useState<StudioPrefill | null>(null);
  const [pickedVoice, setPickedVoice] = useState<string | null>(null);
  const [theme, setTheme] = useState<ThemePreference>("system");

  useEffect(() => {
    getThemePreference().then((pref) => {
      setTheme(pref);
      applyTheme(pref);
    });
  }, []);

  async function handleThemeChange(pref: ThemePreference) {
    setTheme(pref);
    await setThemePreference(pref);
  }

  return (
    <div className="app-shell">
      <nav className="rail" aria-label="Main navigation">
        <div className="brand">
          <img className="brand-mark" src="/logo.svg" alt="" aria-hidden="true" width={38} height={38} />
          <span className="brand-name">
            Kitten<span>TTS</span>
            <span className="brand-tag">Voice Studio</span>
          </span>
        </div>

        {NAV.map((item) => (
          <button
            key={item.id}
            className={`rail-item${route === item.id ? " active" : ""}`}
            aria-current={route === item.id ? "page" : undefined}
            onClick={() => setRoute(item.id)}
          >
            <span className="rail-ico" aria-hidden="true">
              {item.icon}
            </span>
            {item.label}
          </button>
        ))}

        <div className="rail-spacer" />

        <div className="theme-toggle">
          <span className="theme-toggle-label">Appearance</span>
          <div className="segmented" role="group" aria-label="Theme">
            {THEMES.map((t) => (
              <button
                key={t.id}
                className={theme === t.id ? "active" : ""}
                aria-pressed={theme === t.id}
                onClick={() => handleThemeChange(t.id)}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>
      </nav>

      <div className="content">
        {route === "studio" && (
          <Studio
            prefill={prefill}
            onPrefillConsumed={() => setPrefill(null)}
            pickedVoice={pickedVoice}
            onPickedVoiceConsumed={() => setPickedVoice(null)}
            onOpenSettings={() => setRoute("settings")}
          />
        )}
        {route === "settings" && <Settings />}
        {route === "voices" && (
          <Voices
            onSelectVoice={(voiceId) => {
              setPickedVoice(voiceId);
              setRoute("studio");
            }}
          />
        )}
        {route === "history" && (
          <History
            onRegenerate={(p) => {
              setPrefill(p);
              setRoute("studio");
            }}
          />
        )}
      </div>
    </div>
  );
}

export default App;
