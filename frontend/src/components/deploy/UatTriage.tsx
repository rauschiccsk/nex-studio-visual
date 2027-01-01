// DEV-1331 — after Tester UAT the UAT page tells, for every card that did not pass, its group, why in one sentence and
// the ONE step the person clicks: a new version with the card's ticket, the person's own test, the customer's decision
// or „Vyskúša sa v PROD“ with a reason, or the agent's group to confirm. Above the cards, one sentence counts the cards
// per group with the first step — the same sentence as the Sprievodca bar. Director 01.01.2027: „Založím projekt,
// kokpit pekne vedie ma až do UAT testov. Potom však podľa výsledkov testov ja neviem ako pokračovať.“
import { useState } from "react";
import { Link } from "react-router-dom";

import type { UatMove, UatSortedCard, UatTriage } from "@/types/deploy";
import { newVersionPath } from "@/lib/uatTriage";

const QUIET =
  "rounded border border-[var(--color-border-default)] px-2 py-1 text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] disabled:opacity-50";
const FILLED =
  "rounded bg-primary-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-primary-500 disabled:opacity-50";
const NOTE_BOX =
  "mt-1 w-full rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1 text-sm text-[var(--color-text-primary)]";

/** The group of a card on its closed row, beside where it stands. */
export function GroupChip({ card }: { card: UatSortedCard }) {
  return (
    <span
      data-group={card.group ?? "agent"}
      className="shrink-0 rounded border border-[var(--color-border-default)] px-1.5 text-[11px] leading-4 text-[var(--color-text-secondary)]"
    >
      {card.label}
    </span>
  );
}

/** The sentence above the cards after a run of Tester UAT — while a card still holds the acceptance. */
export function TriageSummary({ triage }: { triage: UatTriage | null | undefined }) {
  if (!triage?.summary) return null;
  return (
    <p
      role="status"
      aria-label="Po Testerovi UAT"
      className="rounded-md border border-[var(--color-border-default)] bg-[var(--color-state-info-bg)] px-3 py-2 text-sm text-[var(--color-state-info-fg)]"
    >
      {triage.summary}
    </p>
  );
}

interface CardProps {
  card: UatSortedCard;
  slug: string;
  /** The groups a person may choose from, with their names. */
  groups: UatTriage["groups"];
  /** The tickets of every card a new version fixes — one new version for all of them. */
  newVersionTickets: string[];
  /** A UAT tester, or a version accepted already: the group is read, nothing is decided — the decisions are the
   *  Manažér's, before the acceptance. */
  readOnly: boolean;
  busy: boolean;
  /** Confirm the agent's group (`group` null) or choose another with why; resolves whether it went through. */
  onGroup: (group: number | null, reason: string | null) => Promise<boolean>;
  /** Mark the card „Vyskúša sa v PROD“ with why. */
  onMove: (reason: string) => Promise<boolean>;
}

/** The group, why and the one step of an opened card, with the step's controls. */
export function CardTriage({ card, slug, groups, newVersionTickets, readOnly, busy, onGroup, onMove }: CardProps) {
  const [choosing, setChoosing] = useState(false);
  const [choice, setChoice] = useState<number | null>(null);
  const [moving, setMoving] = useState(false);
  const [why, setWhy] = useState("");
  const others = (groups ?? []).filter((g) => g.group !== card.group);
  const manager = !readOnly;

  async function choose() {
    if (choice == null) return;
    if (await onGroup(choice, why.trim())) {
      setChoosing(false);
      setChoice(null);
      setWhy("");
    }
  }

  async function move() {
    if (await onMove(why.trim())) {
      setMoving(false);
      setWhy("");
    }
  }

  return (
    <div
      data-triage-step={card.step}
      className="mt-3 space-y-1.5 rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 text-xs"
    >
      <p className="text-[var(--color-text-primary)]">
        <span className="font-semibold">{card.label}</span>
        {card.group != null && <> — {card.why}</>}
      </p>
      <p className="text-[var(--color-text-secondary)]">{card.said}</p>
      {manager && (
        <div className="flex flex-wrap items-center gap-2">
          {card.step === "confirm" && (
            <button type="button" disabled={busy} onClick={() => void onGroup(null, null)} className={FILLED}>
              Potvrdiť
            </button>
          )}
          {card.may_decide && card.group != null && (
            <button
              type="button"
              aria-expanded={choosing}
              disabled={busy}
              onClick={() => {
                setMoving(false);
                setChoosing(!choosing);
                setWhy("");
              }}
              className={QUIET}
            >
              {card.step === "confirm" ? "Vybrať inú skupinu" : "Zmeniť skupinu"}
            </button>
          )}
          {card.step === "new_version" && (card.tickets ?? []).length > 0 && (
            <Link
              to={newVersionPath(slug, newVersionTickets)}
              title={`Tikety: ${newVersionTickets.join(", ")}`}
              className={FILLED}
            >
              Založiť novú verziu
            </Link>
          )}
          {card.step === "outside" && (
            <button
              type="button"
              aria-expanded={moving}
              disabled={busy}
              onClick={() => {
                setChoosing(false);
                setMoving(!moving);
                setWhy("");
              }}
              className={QUIET}
            >
              Vyskúša sa v PROD
            </button>
          )}
        </div>
      )}
      {manager && choosing && (
        <div className="space-y-2">
          <label className="block text-[var(--color-text-secondary)]">
            Skupina
            <select
              value={choice ?? ""}
              onChange={(e) => setChoice(e.target.value ? Number(e.target.value) : null)}
              className={NOTE_BOX}
            >
              <option value="">Vyber skupinu</option>
              {others.map((g) => (
                <option key={g.group} value={g.group}>
                  {g.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-[var(--color-text-secondary)]">
            Prečo karta patrí do tejto skupiny
            <textarea
              data-no-draft="krátky dôvod zmeny skupiny — odíde hneď s rozhodnutím"
              lang="sk"
              spellCheck={true}
              rows={2}
              value={why}
              onChange={(e) => setWhy(e.target.value)}
              className={NOTE_BOX}
            />
          </label>
          <button
            type="button"
            disabled={busy || choice == null || !why.trim()}
            onClick={() => void choose()}
            className={FILLED}
          >
            Uložiť skupinu
          </button>
        </div>
      )}
      {manager && moving && (
        <div className="space-y-2">
          <label className="block text-[var(--color-text-secondary)]">
            Prečo sa karta v UAT vyskúšať nedá
            <textarea
              data-no-draft="krátky dôvod — odíde hneď so záznamom „Vyskúša sa v PROD“"
              lang="sk"
              spellCheck={true}
              rows={2}
              value={why}
              onChange={(e) => setWhy(e.target.value)}
              className={NOTE_BOX}
            />
          </label>
          <button type="button" disabled={busy || !why.trim()} onClick={() => void move()} className={FILLED}>
            Označiť „Vyskúša sa v PROD“
          </button>
        </div>
      )}
    </div>
  );
}

/** A card marked „Vyskúša sa v PROD“, in the grey part of the cards tried at the deployment: why, who, and — before
 *  the acceptance, for the Manažér — taking it back to UAT. */
export function MovedNote({
  move,
  mayTakeBack,
  busy,
  onTakeBack,
}: {
  move: UatMove;
  mayTakeBack: boolean;
  busy: boolean;
  onTakeBack: () => void;
}) {
  return (
    <div className="mt-3 space-y-1 border-t border-[var(--color-border-default)] pt-2 text-xs">
      <p className="text-[var(--color-text-secondary)]">
        Vyskúša sa v PROD — {move.reason.replace(/\.+$/, "")}
        {move.moved_by ? ` (označil ${move.moved_by})` : ""}. Skúša sa pri nasadení na PROD, tu v UAT sa nezapisuje.
      </p>
      {move.ticket && (
        <p className="text-[var(--color-state-warning-fg)]">Pri nasadení nefungovala — tiket {move.ticket}.</p>
      )}
      {mayTakeBack && (
        <button type="button" disabled={busy} onClick={onTakeBack} className={QUIET}>
          Vrátiť do UAT
        </button>
      )}
    </div>
  );
}
