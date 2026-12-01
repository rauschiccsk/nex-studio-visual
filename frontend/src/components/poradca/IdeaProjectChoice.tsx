// DEV-580 — what a talk with Projektant is about: a new project, or a change of an existing one. Chosen before the first
// message of a new talk and changed in the header of an open one. Director 01.12.2026: „na tejto obrazovke nie je na prvý
// pohľad (intuitívne) vidno, že ktorou aplikáciou pracujem.“

/** The value of „Nový projekt“; any other non-empty value is the id of the project the talk changes. */
export const NEW_PROJECT = "new";

export interface ChoosableProject {
  id: string;
  name: string;
}

export default function IdeaProjectChoice({
  value,
  projects,
  onChange,
  disabled = false,
}: {
  /** ``""`` — not chosen yet, {@link NEW_PROJECT}, or the id of the project the talk changes. */
  value: string;
  projects: ChoosableProject[];
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  return (
    <label className="flex flex-col gap-1 text-xs text-[var(--color-text-secondary)]">
      O čo v rozhovore ide
      <select
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        className="max-w-sm rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)] px-3 py-2 text-sm text-[var(--color-text-primary)] disabled:opacity-50"
      >
        {value === "" && <option value="">Vyber: nový projekt, alebo zmena projektu…</option>}
        <option value={NEW_PROJECT}>Nový projekt</option>
        <optgroup label="Zmena projektu">
          {projects.map((project) => (
            <option key={project.id} value={project.id}>
              {project.name}
            </option>
          ))}
        </optgroup>
      </select>
    </label>
  );
}
