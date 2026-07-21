import { useEffect, useState } from "react";
import { getCatalog } from "../lib/ipc";
import { ModelManager } from "../components/models/ModelManager";
import type { CatalogResponse } from "../lib/types";

export function Settings() {
  const [catalog, setCatalog] = useState<CatalogResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getCatalog()
      .then(setCatalog)
      .catch((e) => setError(String(e)));
  }, []);

  return (
    <main className="page">
      <div className="page-head">
        <h1>Settings</h1>
        <p>Manage voice models. Appearance lives in the sidebar.</p>
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <ModelManager catalog={catalog} />
    </main>
  );
}
