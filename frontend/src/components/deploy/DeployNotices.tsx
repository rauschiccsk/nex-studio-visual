/**
 * DEV-992 — what a deploy said, each sentence by its kind: a warning (⚠, yellow) when the Manažér has to act or something
 * does not work; information (ℹ, neutral) when NEX Studio Visual did something by itself, or left it out on purpose while
 * the installation runs. Director 29.12.2026: „Ak je to informácia, s ktorým ja nič nemám robiť tak potom zobrazme to
 * ako informáciu.“ The warnings come first — they are what the Manažér has to read.
 */
/**
 * DEV-997 — the sign of information with its emoji form (U+FE0F), drawn as an icon like the signs of the UAT cards.
 * Without it the page's font draws U+2139 as a plain letter: the Director 29.12.2026 — „…nemá ikonu ℹ. len písmeno i,
 * a to vyzerá ako "iProjekt...".“
 */
const INFORMATION_SIGN = "\u2139\uFE0F";

interface Props {
  warnings: string[];
  information: string[];
  /** The spacing and size of each line where it is drawn. */
  className?: string;
}

export default function DeployNotices({ warnings, information, className = "" }: Props) {
  return (
    <>
      {warnings.map((w, i) => (
        <div key={`w${i}`} data-kind="warning" className={`${className} text-[var(--color-state-warning-fg)]`}>
          ⚠ {w}
        </div>
      ))}
      {information.map((said, i) => (
        <div key={`i${i}`} data-kind="information" className={`${className} text-[var(--color-text-secondary)]`}>
          {INFORMATION_SIGN} {said}
        </div>
      ))}
    </>
  );
}
