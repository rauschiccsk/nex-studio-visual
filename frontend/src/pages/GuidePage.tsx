// DEV-560 — „Sprievodca“ in the left menu: it asks whether this is a new project or a change of an existing one, then
// hands the person to Projektant and leads on to the ostrá prevádzka (the journeys of DEV-538). Director 30.11.2026:
// „Pred Projektantom by sme mohli pridať "Sprievodca". Ak kliknem na to má opýtať, či to bude nový projekt, alebo oprava
// existujúceho projektu. Následne ponúkať projektanta. A potom ďalej tak ako sme to už určili predtým.“
import { useEffect, useState } from "react";

import ErrorNote from "@/components/common/ErrorNote";
import JourneyStart from "@/components/journey/JourneyStart";
import { listProjectsApi } from "@/services/api/projects";
import { workable } from "@/lib/projectArchive";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import type { ProjectRead } from "@/types";

export default function GuidePage() {
  const [projects, setProjects] = useState<ProjectRead[]>([]);
  const [error, setError] = useState<HumanError | null>(null);

  useEffect(() => {
    let live = true;
    listProjectsApi()
      .then((found) => live && setProjects(workable(found.items ?? [])))
      .catch((e: unknown) => live && setError(humanizeApiError(e, "Projekty sa nepodarilo načítať")));
    return () => {
      live = false;
    };
  }, []);

  return (
    <div className="mx-auto flex w-full flex-col gap-4 p-6">
      <div>
        <h1 className="text-lg font-bold text-[var(--color-text-primary)]">Čo chceš urobiť?</h1>
        <p className="mt-1 text-sm text-[var(--color-text-secondary)]">
          Vyber, či ide o nový projekt, alebo o úpravu projektu, ktorý už máme. Sprievodca ťa potom odovzdá Projektantovi
          a krok za krokom prevedie až po ostrú prevádzku.
        </p>
      </div>
      <JourneyStart projects={projects} />
      <ErrorNote error={error} />
    </div>
  );
}
