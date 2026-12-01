/**
 * DEV-576 — on every screen the app is NEX Studio Visual: never „kokpit“, never the old „NEX Studio“.
 *
 * Director 01.12.2026: „chcel by som aby v aplikácii nepoužívali pojem "Kokpit" - toto je len pre nás tu v developmente,
 * v aplikácii mábyť všade pomenovanie "NEX Studio Visual". Keď už budeme meniť tak poprosím aj v prihlasovacom okinku
 * Doplniť tento názov, teraz je tam "NEX Studio" a toto je názov starej verzie nášho vývojového prostredia.“ The rule
 * reads every text the screens say — string literals, template text and JSX text parsed out of each source file — so a
 * new screen cannot bring an old name back. Comments and code names (`cockpit`) are the code's own notes.
 */
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { SRC, sources, texts, textsSaying } from "./screenTexts";

/** The working name of development in any form, and the previous product's name in any form not followed by „Visual“. */
const OLD_NAME = /kokpit|NEX Studi\w*\b(?! Visual)/i;

describe("the app is NEX Studio Visual on every screen (DEV-576)", () => {
  it("no text of the screens uses an old name", () => {
    expect(textsSaying(OLD_NAME)).toEqual([]);
  });

  it("the login window names the app in its heading and next to the version", () => {
    const said = texts(join(SRC, "pages/LoginPage.tsx")).map((text) => text.trim());

    expect(said).toContain("NEX Studio Visual");
    expect(said.filter((text) => text.startsWith("NEX Studio Visual"))).toHaveLength(2);
  });

  it("the rule reads texts out of real sources and sees each form of the old names", () => {
    expect(sources().length).toBeGreaterThan(100);
    for (const sentence of ["Kokpit sa aktualizuje", "v kokpite", "chyba kokpitu", "NEX Studio má chybu", "NEX Studio "]) {
      expect(OLD_NAME.test(sentence)).toBe(true);
    }
    for (const sentence of ["NEX Studio Visual", "NEX Studio Visual má chybu", "the cockpit's screens"]) {
      expect(OLD_NAME.test(sentence)).toBe(false);
    }
  });
});
