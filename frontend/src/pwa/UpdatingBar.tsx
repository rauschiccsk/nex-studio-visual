import { UPDATING_WORDS, useCockpitUpdatingStore } from "./cockpitUpdating";

/**
 * DEV-579 — the update of NEX Studio Visual, said in every open window: coming, or under way. A status, not an error —
 * the work of the agents goes on through it (DEV-577, DEV-578). Pinned to the bottom like the offer of the new version
 * that follows it.
 */
export function UpdatingBar() {
  const updating = useCockpitUpdatingStore((s) => s.updating);
  if (updating === null) return null;
  return (
    <div role="status" className="fixed inset-x-0 bottom-0 z-50 flex justify-center p-4 pointer-events-none">
      <div className="pointer-events-auto flex w-full max-w-md items-center gap-3 rounded-lg border border-border-default bg-surface-elevated px-4 py-3 shadow-lg">
        <span className="flex-1 text-sm text-text-primary">{UPDATING_WORDS[updating]}</span>
      </div>
    </div>
  );
}
