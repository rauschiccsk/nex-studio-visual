/**
 * Presunúť nápad (DEV-542) — the admin account moves an idea, with its talk with Poradca, to another account, and the
 * idea shows how it moved. 28.11.2026 the Director's ideas were scattered among the accounts he ran builds under:
 * „nápady tiež sú porozhadzované medzi užívateľmi a nápady sa nedajú presúvať“.
 */
import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { moveIdeaApi, type IdeaMove as Move } from "@/services/api/ideaMove";
import { listUsersApi } from "@/services/api/users";
import type { UserRead } from "@/types";
import { formatDate } from "@/utils/format";

interface Props {
  ideaId: string;
  moves: Move[];
  /** Only the admin account moves an idea; everyone sees how it moved. */
  canMove: boolean;
  onMoved: () => void;
}

function label(user: UserRead): string {
  const name = [user.first_name, user.last_name].filter(Boolean).join(" ");
  return name ? `${user.username} (${name})` : user.username;
}

export default function IdeaMove({ ideaId, moves, canMove, onMoved }: Props) {
  const [open, setOpen] = useState(false);
  const [users, setUsers] = useState<UserRead[]>([]);
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    listUsersApi({ is_active: true, limit: 200 })
      .then((page) => !cancelled && setUsers(page.items))
      .catch((exc) => !cancelled && setError(humanizeApiError(exc, "Kontá sa nepodarilo načítať")));
    return () => {
      cancelled = true;
    };
  }, [open]);

  const move = async () => {
    setBusy(true);
    setError(null);
    try {
      await moveIdeaApi(ideaId, target);
      setOpen(false);
      setTarget("");
      onMoved();
    } catch (exc) {
      setError(humanizeApiError(exc, "Rozhovor sa nepodarilo presunúť"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-1">
      {moves.map((one) => (
        <p key={one.at} className="text-[11px] text-[var(--color-text-muted)]">
          Presunutý <span className="text-[var(--color-role-time,currentColor)]">{formatDate(one.at)}</span>: {one.from_name ?? "—"} → {one.to_name ?? "—"} ({one.by_name ?? "—"})
        </p>
      ))}
      {canMove && !open && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="self-start rounded-md border border-[var(--color-border-default)] px-2 py-1 text-xs text-[var(--color-text-primary)] hover:bg-[var(--color-surface-hover)]"
        >
          Presunúť rozhovor…
        </button>
      )}
      {canMove && open && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1 text-[11px] text-[var(--color-text-secondary)]">
            Na konto
            <select
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              className="rounded-md border border-[var(--color-border-default)] bg-[var(--color-canvas)] px-2 py-1 text-xs text-[var(--color-text-primary)]"
            >
              <option value="">Vyber konto…</option>
              {users.map((user) => (
                <option key={user.id} value={user.id}>
                  {label(user)}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={() => void move()}
            disabled={busy || !target}
            className="inline-flex items-center gap-1.5 rounded-md bg-primary-600 px-3 py-1 text-xs font-medium text-white hover:bg-primary-500 disabled:opacity-50"
          >
            {busy && <Loader2 className="h-3 w-3 animate-spin" />}
            Presunúť
          </button>
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="rounded-md border border-[var(--color-border-default)] px-2 py-1 text-xs text-[var(--color-text-secondary)]"
          >
            Zrušiť
          </button>
        </div>
      )}
      <ErrorNote error={error} className="mt-1" />
    </div>
  );
}
