// DEV-340 — a sentence of a UAT test card with the customer's address in place of the guide's placeholder, as a link;
// DEV-588 — one that opens the app the way the app is entered (UatAppLink); DEV-691 — what the guide writes in bold reads
// bold. Moved out of the list „Čo otestovať vo verzii“, which DEV-982 replaced by the cards of the UAT page.
import { Fragment, type ReactNode } from "react";

import UatAppLink, { type UatOpening } from "@/components/deploy/UatAppLink";
import { withAddresses } from "@/lib/uatAddresses";

/** DEV-691 — the guide marks a button or a screen as `**…**`; it reads bold. A lone `**` stays as written, so nothing of
 *  the text is lost. 09.12.2026 NEX Finance 0.2.0 showed „kliknite **Načítať teraz**“ in every step. */
function withBold(text: string): ReactNode[] {
  return text.split(/\*\*([^*]+?)\*\*/).map((part, i) =>
    i % 2 === 1 ? (
      <strong key={i} className="font-semibold">
        {part}
      </strong>
    ) : (
      part
    ),
  );
}

const STARS = "**";

/** DEV-340: a sentence of the guide with the customer's address in place of its placeholder, as a link — DEV-588: one
 *  that opens the app the way the app is entered. DEV-691: an address the guide writes in bold is a bold link. */
export function Linked({
  text,
  addresses,
  opening,
}: {
  text: string;
  addresses: Record<string, string>;
  opening: UatOpening;
}) {
  const parts = withAddresses(text, addresses).map((part) => ({ ...part, bold: false }));
  parts.forEach((part, i) => {
    const before = parts[i - 1];
    const after = parts[i + 1];
    if ("url" in part && before && "text" in before && after && "text" in after) {
      if (before.text.endsWith(STARS) && after.text.startsWith(STARS)) {
        before.text = before.text.slice(0, -STARS.length);
        after.text = after.text.slice(STARS.length);
        part.bold = true;
      }
    }
  });
  return (
    <>
      {parts.map((part, i) => {
        if (!("url" in part)) return <Fragment key={i}>{withBold(part.text)}</Fragment>;
        const link = (
          <UatAppLink
            url={part.url}
            opening={opening}
            className="break-all text-left text-[var(--color-text-link)] underline hover:text-[var(--color-accent-primary-hover)]"
          >
            {part.url}
          </UatAppLink>
        );
        return part.bold ? (
          <strong key={i} className="font-semibold">
            {link}
          </strong>
        ) : (
          <Fragment key={i}>{link}</Fragment>
        );
      })}
    </>
  );
}
