// DEV-588 — the one way the UAT page opens a customer's app. An app that signs in by a ticket from NEX Manager
// (auth_mode „token“) opens through the cockpit's launch (lib/uatLaunch, the same as „Spustiť“ in the customer's row):
// a ticket in the name of who clicked. A plain link to it lands on the app's „Chýba lístok na spustenie. Otvor aplikáciu
// z NEX Managera.“ — 01.12.2026 the Director met it on „Otvoriť v UAT“ of Skúška so Sprievodcom (NEX DualBook 0.2.2).
// An app with its own sign-in page, and the app's interface under /api/ (a health check), stay plain links.
import { useState, type ReactNode } from "react";

import { appTabName, openInAppTab } from "@/lib/appTab";
import { openUatApp } from "@/lib/uatLaunch";

/** How the UAT page opens one customer's app. */
export interface UatOpening {
  slug: string;
  customerId: string;
  /** The app signs in by a ticket from NEX Manager — the matrix's ``auth_mode === "token"``. */
  byTicket: boolean;
  /** What the launch said when it could not open the app; ``null`` when it opened. */
  onSaid: (said: string | null) => void;
}

/** The address's path when it leads past the app's start page — a ticket always lands there. */
function pageBeyondStart(url: string): string | null {
  try {
    const { pathname } = new URL(url);
    return pathname.replace(/\/+$/, "") || null;
  } catch {
    return null;
  }
}

/** Whether opening the address needs a ticket: everything in the app but its interface under /api/. */
function needsTicket(url: string): boolean {
  return !(pageBeyondStart(url) ?? "").startsWith("/api/");
}

export default function UatAppLink({
  url,
  opening,
  className,
  children,
}: {
  url: string;
  opening: UatOpening;
  className?: string;
  children: ReactNode;
}) {
  const [launching, setLaunching] = useState(false);
  if (!opening.byTicket || !needsTicket(url)) {
    return (
      <a
        href={url}
        target={appTabName(url)}
        onClick={(e) => {
          // DEV-702: in the app's own tab — a second opening reuses it.
          e.preventDefault();
          void openInAppTab(url);
        }}
        className={className}
      >
        {children}
      </a>
    );
  }
  const page = pageBeyondStart(url);
  return (
    <button
      type="button"
      disabled={launching}
      title={
        "Otvorí aplikáciu prihlásenú tvojím menom, ako „Spustiť“ v riadku zákazníka" +
        (page ? ` — na jej úvodnej stránke; odtiaľ prejdi na ${page}` : "")
      }
      onClick={async () => {
        setLaunching(true);
        opening.onSaid(null);
        try {
          opening.onSaid(await openUatApp(opening.customerId, opening.slug));
        } finally {
          setLaunching(false);
        }
      }}
      className={`${className ?? ""} disabled:opacity-60`}
    >
      {children}
    </button>
  );
}
