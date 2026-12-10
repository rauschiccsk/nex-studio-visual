// DEV-718 — the abbreviation and colour of every project the person sees, asked once and shared by every screen
// (GET /projects/brands); a change in the project's settings asks again.
import { useEffect, useState } from "react";
import { getProjectBrandsApi } from "@/services/api/projects";
import type { ProjectBrand } from "@/lib/projectBrand";

let brands: Map<string, ProjectBrand> | null = null;
let asking: Promise<void> | null = null;
const listeners = new Set<() => void>();

function ask(): Promise<void> {
  // Promise.resolve first: a failure even in starting the question stays a rejected promise, never a thrown render.
  asking ??= Promise.resolve()
    .then(() => getProjectBrandsApi())
    .then((found) => {
      brands = new Map(found.map((b) => [b.slug, b]));
      listeners.forEach((tell) => tell());
    })
    .catch(() => {
      // Without an answer every badge falls back to the name's initials and a colour from the slug.
    })
    .finally(() => {
      asking = null;
    });
  return asking;
}

/** Ask again — after a project's abbreviation or colour was changed, or a project was founded. */
export function refreshProjectBrands(): Promise<void> {
  return ask();
}

/** The brands known so far (``undefined`` for a project not answered yet); asks the first time it is used. */
export function useProjectBrands(): Map<string, ProjectBrand> | null {
  const [, setTick] = useState(0);
  useEffect(() => {
    const tell = () => setTick((n) => n + 1);
    listeners.add(tell);
    if (brands === null) void ask();
    return () => {
      listeners.delete(tell);
    };
  }, []);
  return brands;
}

/** The shared answer is per process; a test starts clean. @internal — exported for its test. */
export function forgetProjectBrands(): void {
  brands = null;
  asking = null;
}
