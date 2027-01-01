// DEV-727 — the changes of a version that can be tried only at the moment of a deployment (a value noted before it and
// compared after it), offered where that moment is: at the deployment to PROD of the versions it brings. In UAT the
// version already runs, so Sprievodca lets them wait (uat_checks.AT_DEPLOY_WAITS). 11.12.2026 NEX Inbox 1.12.0 at
// MÁGERSTAV — „Ešte pred nasadením 1.12.0 si … poznač…“ in a UAT running 2.1.0; the Director: „…absolútne nie je jasné
// čo máme robiť.“ — on the proposal: „Súhlasím“.
// DEV-941 — after the deployment its changes stay offered until their result is recorded: 26.12.2026 NEX Websites for
// ICC s.r.o. — the panel vanished with „Nasadiť“, before the card compared after the update could be recorded.
// DEV-1331 — and the cards the Manažér marked „Vyskúša sa v PROD“ at this customer (a thing outside the app), which the
// server lists with them (``at_deploy`` of the customer's progress), each with why it waited; a „Nefunguje“ of such a
// card files the ticket „Nefunguje v PROD“ and the card says which.
import { useEffect, useState } from "react";

import ErrorNote from "@/components/common/ErrorNote";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { getUatChecks, getUatGuide, setUatCheck } from "@/services/api/deploy";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";
import { versionsBrought, versionsJustDeployed } from "@/lib/deployTimeChecks";

type Section = NonNullable<UatGuide["sections"]>[number];

interface Props {
  slug: string;
  rows: DeployMatrixRow[];
  /** The verified versions, newest first. */
  verified: string[];
}

const BUTTON =
  "rounded-lg border px-3 py-1.5 text-xs font-medium disabled:opacity-50 border-[var(--color-border-default)] hover:bg-[var(--color-surface-hover)]";

function Customer({ slug, row, verified }: { slug: string; row: DeployMatrixRow; verified: string[] }) {
  const brought = versionsBrought(row, verified);
  // DEV-941: what the last deployment brought and nobody recorded yet — offered after it, when it is compared.
  const deployed = versionsJustDeployed(row, verified).filter((v) => !brought.includes(v));
  const [found, setFound] = useState<{ version: string; section: Section }[]>([]);
  const [progress, setProgress] = useState<Record<string, UatProgress>>({});
  const [error, setError] = useState<HumanError | null>(null);
  const [busy, setBusy] = useState(false);
  const key = [...brought, ...deployed].join(",");

  useEffect(() => {
    let alive = true;
    const versions = [...brought, ...deployed];
    Promise.all(
      versions.map(async (version) => {
        const [guide, checks] = await Promise.all([
          getUatGuide(slug, version),
          getUatChecks(row.customer_id, version),
        ]);
        // DEV-1331: the server's list names this customer's cards marked „Vyskúša sa v PROD“ beside the guide's own.
        const apart = checks.at_deploy ?? [];
        const sections = (guide.sections ?? []).filter((s) => s.at_deploy || apart.includes(s.title));
        return { checks, found: sections.map((section) => ({ version, section })) };
      }),
    )
      .then((lists) => {
        if (!alive) return;
        const all = lists.flatMap((l) => l.found);
        const recorded = Object.fromEntries(versions.map((v, i) => [v, lists[i]!.checks]));
        // A change the deployment already brought stays offered only while its result is missing — as it was loaded,
        // so the card just recorded stays on the screen with its result.
        const open = all.filter(
          ({ version, section }) =>
            !deployed.includes(version) || !(recorded[version]?.checks ?? []).some((c) => c.item === section.title),
        );
        setFound(open);
        setProgress(recorded);
      })
      .catch((e: unknown) => alive && setError(humanizeApiError(e, "Skúšky pri nasadení sa nepodarilo načítať")));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the versions are the key
  }, [slug, row.customer_id, key]);

  if (found.length === 0 && !error) return null;

  const record = async (version: string, item: string, status: "tested" | "broken") => {
    setBusy(true);
    setError(null);
    try {
      const saved = await setUatCheck(row.customer_id, { version_number: version, item, status, note: null });
      setProgress((now) => ({ ...now, [version]: saved }));
    } catch (e: unknown) {
      setError(humanizeApiError(e, "Výsledok skúšky sa nepodarilo zapísať"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-label={`Skúšky pri nasadení na PROD — ${row.customer_name}`} className="space-y-3">
      <h3 className="text-sm font-semibold text-[var(--color-text-primary)]">Skúšky pri nasadení — {row.customer_name}</h3>
      <p className="text-xs text-[var(--color-text-secondary)]">
        {brought.length > 0
          ? "Tieto zmeny sa dajú vyskúšať len pri nasadení: čo návod chce „pred nasadením“, urob skôr, než stlačíš „Nasadiť“, a výsledok over hneď po nasadení."
          : "Nasadenie na PROD prebehlo — over výsledok týchto zmien a zapíš ho."}
      </p>
      <ErrorNote error={error} />
      {found.map(({ version, section }) => {
        const check = (progress[version]?.checks ?? []).find((c) => c.item === section.title);
        const move = (progress[version]?.moved ?? []).find((m) => m.item === section.title);
        return (
          <article key={`${version}:${section.title}`} data-deploy-time={section.title} className="space-y-2 rounded-lg border border-[var(--color-border-default)] p-3">
            <p className="text-xs text-[var(--color-text-muted)]">Verzia {version}</p>
            <h4 className="text-sm font-medium text-[var(--color-text-primary)]">{section.title}</h4>
            {section.screen && <p className="text-xs text-[var(--color-text-secondary)]">Obrazovka: {section.screen}</p>}
            {move && (
              <p className="text-xs text-[var(--color-text-secondary)]">
                V UAT sa vyskúšať nedala — {move.reason.replace(/\.+$/, "")}
                {move.moved_by ? ` (označil ${move.moved_by})` : ""}.
              </p>
            )}
            <ol className="list-decimal space-y-1 pl-5 text-sm text-[var(--color-text-primary)]">
              {(section.steps ?? []).map((step, i) => (
                <li key={i}>{step}</li>
              ))}
            </ol>
            {(section.expected ?? []).map((e, i) => (
              <p key={i} className="rounded-lg bg-[var(--color-state-success-bg)] px-3 py-2 text-sm text-[var(--color-state-success-fg)]">
                Očakávané: {e}
              </p>
            ))}
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" disabled={busy} className={BUTTON} onClick={() => void record(version, section.title, "tested")}>
                Funguje
              </button>
              <button type="button" disabled={busy} className={BUTTON} onClick={() => void record(version, section.title, "broken")}>
                Nefunguje
              </button>
              {check && (
                <span data-recorded={check.status} className="text-xs text-[var(--color-text-secondary)]">
                  {check.status === "tested" ? "Funguje" : check.status === "broken" ? "Nefunguje" : "Odložené"}
                  {check.checked_by ? ` · ${check.checked_by}` : ""}
                </span>
              )}
            </div>
            {move?.ticket && check?.status === "broken" && (
              <p className="text-xs text-[var(--color-state-warning-fg)]">Tiket „Nefunguje v PROD“: {move.ticket}.</p>
            )}
            {move?.ticket_error && <p className="text-xs text-[var(--color-state-error-fg)]">{move.ticket_error}</p>}
          </article>
        );
      })}
    </section>
  );
}

/** The PROD page's panel: for every customer a deployment to PROD would bring versions to, their changes tried at it. */
export default function DeployTimeChecks({ slug, rows, verified }: Props) {
  const waiting = rows.filter((r) => versionsBrought(r, verified).length > 0 || versionsJustDeployed(r, verified).length > 0);
  if (waiting.length === 0) return null;
  return (
    <div role="region" aria-label="Skúšky pri nasadení na PROD" className="mt-6 space-y-5 empty:hidden">
      {waiting.map((row) => (
        <Customer key={row.customer_id} slug={slug} row={row} verified={verified} />
      ))}
    </div>
  );
}
