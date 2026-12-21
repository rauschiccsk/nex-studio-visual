/**
 * DEV-830 — how much of the Claude subscription's limit is spent, in the top bar before the account's name.
 *
 * The Director, 21.12.2026: „Chcem mať aj indikátor a tú bielu čiaru, ktorá ukazuje orientačne kedy mám rezervu a kedy
 * som po. Farby chcem mať takto: zelená, pokiaľ indikátor je pred hranicou, modrá ak prekročí hranicu, žltá po
 * prekročení 75 % a červená po 95 %. Chcel by som mať tlačidlo prekontroluj teraz, to je na prípad ak Dedovia pracujú
 * a kokpit stojí.“
 *
 * One bar per window the server knows (today the week). The colour and the white line come from the server
 * (``tone``, ``elapsed``) — the thresholds are in Nastavenia, so the screen does not decide them. A click opens the
 * details and „Prekontroluj teraz“.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "nex-shared";
import { SETTINGS } from "@/config/settings";
import { formatDateTime } from "@/utils/format";
import {
  checkSubscriptionUsage,
  getSubscriptionUsage,
  type SubscriptionUsage,
  type UsageWindow,
} from "@/services/api/subscriptionUsage";

const TONE_COLOUR: Record<UsageWindow["tone"], string> = {
  green: "var(--color-status-success)",
  blue: "var(--color-status-info)",
  yellow: "var(--color-status-warning)",
  red: "var(--color-status-error)",
  grey: "var(--color-text-muted)",
};

function toneSentence(window: UsageWindow, usage: SubscriptionUsage): string {
  if (window.status === "rejected")
    return "Limit je vyčerpaný — agenti čakajú na jeho obnovenie.";
  switch (window.tone) {
    case "red":
      return `Využitie prekročilo ${usage.red_percent} %.`;
    case "yellow":
      return `Využitie prekročilo ${usage.yellow_percent} %.`;
    case "blue":
      return "Míňaš rýchlejšie, než plynie čas — využitie je za bielou čiarou.";
    case "grey":
      return "Limit sa medzitým obnovil, toto meranie je staré. Prekontroluj ho.";
    default:
      return window.elapsed == null
        ? "Využitie je pod hranicami."
        : "Máš rezervu — využitie je pred bielou čiarou.";
  }
}

function Bar({ window }: { window: UsageWindow }) {
  const colour = TONE_COLOUR[window.tone];
  return (
    <span
      className="flex items-center gap-1.5"
      data-testid={`usage-${window.window}`}
    >
      <span className="text-[var(--color-text-muted)]">{window.label}</span>
      {/* DEV-832 — on a wide screen four times the 64 px of DEV-830 (the Director: „4x dlhšie ako teraz, takto to nie je
          prehladné“). Narrower screens keep a shorter bar and a tablet only the name and the coloured percent: with both
          windows of the limit a longer top bar would cut the page's name (layout.spec.ts). */}
      <span className="relative hidden h-2 w-16 rounded-full bg-[var(--color-surface-active)] lg:block xl:w-32 2xl:w-64">
        <span
          data-testid="usage-fill"
          className="absolute inset-y-0 left-0 rounded-full"
          style={{
            width: `${Math.min(100, Math.max(0, window.utilization * 100))}%`,
            backgroundColor: colour,
          }}
        />
        {window.elapsed != null && (
          <span
            data-testid="usage-pace"
            className="absolute -top-0.5 h-3 w-0.5 -translate-x-1/2 rounded-sm bg-white"
            style={{
              left: `${window.elapsed * 100}%`,
              boxShadow: "0 0 0 1px rgba(0, 0, 0, 0.45)",
            }}
          />
        )}
      </span>
      <span data-testid="usage-percent" style={{ color: colour }}>
        {window.percent} %
      </span>
    </span>
  );
}

function Details({
  window,
  usage,
}: {
  window: UsageWindow;
  usage: SubscriptionUsage;
}) {
  return (
    <div className="space-y-0.5" data-testid={`usage-details-${window.window}`}>
      <div className="font-medium text-[var(--color-text-primary)]">
        {window.label}: {window.percent} %
      </div>
      {window.resets_at && (
        <div>Obnoví sa: {formatDateTime(window.resets_at)}</div>
      )}
      {window.elapsed != null && (
        <div>Uplynulo: {Math.round(window.elapsed * 100)} % (biela čiara)</div>
      )}
      <div style={{ color: TONE_COLOUR[window.tone] }}>
        {toneSentence(window, usage)}
      </div>
      <div className="text-[var(--color-text-muted)]">
        Zmerané: {formatDateTime(window.measured_at)}
      </div>
    </div>
  );
}

export default function SubscriptionUsageBar() {
  const [usage, setUsage] = useState<SubscriptionUsage | null>(null);
  const [open, setOpen] = useState(false);
  const [checking, setChecking] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const root = useRef<HTMLSpanElement>(null);

  const load = useCallback(() => {
    getSubscriptionUsage().then(setUsage, () => undefined); // the bar stays as it was; the next ask tries again
  }, []);

  useEffect(() => {
    load();
    const timer = window.setInterval(
      load,
      SETTINGS.SUBSCRIPTION_USAGE_REFRESH_MS,
    );
    return () => window.clearInterval(timer);
  }, [load]);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (root.current && !root.current.contains(event.target as Node))
        setOpen(false);
    };
    const escape = (event: KeyboardEvent) =>
      event.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  const check = async () => {
    setChecking(true);
    setNote(null);
    try {
      const fresh = await checkSubscriptionUsage();
      setUsage(fresh);
      if (fresh.checked === false)
        setNote(
          `Meranie je mladšie ako ${fresh.check_interval_seconds} s — kontrola nebola potrebná.`,
        );
    } catch (error) {
      setNote(error instanceof Error ? error.message : "Kontrola zlyhala.");
    } finally {
      setChecking(false);
    }
  };

  if (usage === null) return null;
  const windows = usage.windows;

  return (
    <span ref={root} className="relative hidden sm:inline-flex">
      <button
        type="button"
        data-testid="subscription-usage"
        aria-label="Limit predplatného Claude"
        aria-expanded={open}
        title="Limit predplatného Claude"
        className="flex items-center gap-3 rounded px-1.5 py-0.5 text-xs hover:bg-[var(--color-surface-hover)]"
        onClick={() => setOpen((value) => !value)}
      >
        {windows.length === 0 ? (
          <span className="text-[var(--color-text-muted)]">Limit ?</span>
        ) : (
          windows.map((window) => <Bar key={window.window} window={window} />)
        )}
      </button>
      {open && (
        <div
          role="dialog"
          aria-label="Limit predplatného Claude"
          data-testid="subscription-usage-panel"
          className="absolute right-0 top-full z-50 mt-1 w-72 space-y-3 rounded-md border border-[var(--color-border-default)] bg-[var(--color-surface-elevated)] p-3 text-xs text-[var(--color-text-secondary)] shadow-lg"
        >
          <div className="font-medium text-[var(--color-text-primary)]">
            Limit predplatného Claude
          </div>
          {windows.length === 0 ? (
            <div>
              Stav limitu ešte nie je známy. Zistí ho najbližší beh agenta alebo
              tlačidlo „Prekontroluj teraz“.
            </div>
          ) : (
            windows.map((window) => (
              <Details key={window.window} window={window} usage={usage} />
            ))
          )}
          <div className="text-[var(--color-text-muted)]">
            Zelená: pred bielou čiarou · modrá: za ňou · žltá: nad{" "}
            {usage.yellow_percent} % · červená: nad {usage.red_percent} %
          </div>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => void check()}
            disabled={checking}
          >
            {checking ? "Kontrolujem…" : "Prekontroluj teraz"}
          </Button>
          {note && (
            <div
              data-testid="subscription-usage-note"
              className="text-[var(--color-text-muted)]"
            >
              {note}
            </div>
          )}
        </div>
      )}
    </span>
  );
}
