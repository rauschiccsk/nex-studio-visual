/**
 * Nová aplikácia / Úprava aplikácie (DEV-538) — the two journeys of Sprievodca, started on the Prehľad. A new
 * application begins in Nápady with the Projektant, a change of one in Nápady with the chosen application; Sprievodca
 * then leads to PROD.
 */
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Loader2, PencilLine, Plus } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { startJourneyApi, type JourneyKind } from "@/services/api/journeys";
import { useJourneyStore } from "@/store/journeyStore";
import type { ProjectRead } from "@/types";

const WAY_NEW = "Projektant › Projekt › Príprava › Návrh › Vizuál › Programovanie › Verifikácia › UAT › PROD";

export default function JourneyStart({ projects }: { projects: ProjectRead[] }) {
  const navigate = useNavigate();
  const follow = useJourneyStore((s) => s.follow);
  const [projectId, setProjectId] = useState("");
  const [busy, setBusy] = useState<JourneyKind | null>(null);
  const [error, setError] = useState<HumanError | null>(null);

  const start = async (kind: JourneyKind) => {
    setBusy(kind);
    setError(null);
    try {
      follow(await startJourneyApi(kind, kind === "change_app" ? projectId : undefined));
      navigate("/projektant");
    } catch (exc) {
      setError(humanizeApiError(exc, "Cestu sa nepodarilo začať"));
    } finally {
      setBusy(null);
    }
  };

  return (
    <section aria-label="Začať so Sprievodcom" className="mb-6 grid grid-cols-1 gap-4 md:grid-cols-2">
      <div className="flex flex-col gap-3 rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] p-5">
        <h2 className="flex items-center gap-2 text-base font-bold text-[var(--color-text-primary)]">
          <Plus className="h-4 w-4 text-[var(--color-text-link)]" aria-hidden="true" /> Nový projekt
        </h2>
        <p className="text-sm text-[var(--color-text-secondary)]">
          S Projektantom navrhneš projekt, NEX Studio Visual ho založí a Sprievodca ťa prevedie stavbou, skúškou v UAT až po
          nasadenie do PROD.
        </p>
        <p className="text-xs text-[var(--color-text-muted)]">{WAY_NEW}</p>
        <button
          type="button"
          onClick={() => void start("new_app")}
          disabled={busy !== null}
          className="inline-flex items-center gap-1.5 self-start rounded-lg bg-primary-600 px-4 py-2 text-sm font-semibold text-white hover:bg-primary-500 disabled:opacity-50"
        >
          {busy === "new_app" && <Loader2 className="h-4 w-4 animate-spin" />}
          Začať nový projekt
        </button>
      </div>
      <div className="flex flex-col gap-3 rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] p-5">
        <h2 className="flex items-center gap-2 text-base font-bold text-[var(--color-text-primary)]">
          <PencilLine className="h-4 w-4 text-[var(--color-text-link)]" aria-hidden="true" /> Úprava existujúceho projektu
        </h2>
        <p className="text-sm text-[var(--color-text-secondary)]">
          S Projektantom navrhneš zmenu, z rozhovoru vznikne tiket do novej verzie, potom stavba, skúška v UAT a PROD —
          krok za krokom.
        </p>
        <label className="flex flex-col gap-1 text-xs text-[var(--color-text-secondary)]">
          Projekt
          <select
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            className="max-w-sm rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)] px-3 py-2 text-sm text-[var(--color-text-primary)]"
          >
            <option value="">Vyber projekt…</option>
            {projects.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={() => void start("change_app")}
          disabled={busy !== null || !projectId}
          className="inline-flex items-center gap-1.5 self-start rounded-lg bg-primary-600 px-4 py-2 text-sm font-semibold text-white hover:bg-primary-500 disabled:opacity-50"
        >
          {busy === "change_app" && <Loader2 className="h-4 w-4 animate-spin" />}
          Začať úpravu
        </button>
      </div>
      <ErrorNote error={error} className="md:col-span-2" />
    </section>
  );
}
