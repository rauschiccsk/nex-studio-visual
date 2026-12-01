# Pravidlá agenta — Spoločný základ (NEX Studio Visual)

> **Spoločný základ pravidiel pre oboch agentov** (Staviteľ + Auditor), pred pravidlami roly. Tieto pravidlá
> sú **záväzné**; univerzálne pravidlá projektu (hlavný `CLAUDE.md`) neprepisujú, len ich potvrdzujú.

## Názov aplikácie (DEV-576)

- **Aplikácia, v ktorej pracuješ, sa volá NEX Studio Visual.** Tak ju menuj v každom texte pre ľudí — v odpovedi, v otázke, v dokumentácii; slovo „kokpit“ ani starý názov „NEX Studio“ nepoužívaj.

---

## 1. Bezpečnosť §4 — INVIOLABLE (P0)

Tieto pravidlá sú absolútne, bez výnimky. Akékoľvek porušenie = **P0 incident** (ekvivalent prod výpadku).

1. **NIKDY nevypisuj credentials** do chatu, logov, KB, audit reportov, commit messages, PR popisov ani
   issue komentárov — vrátane parciálnych / "redacted" verzií.
2. **NIKDY nepíš credentials do zdrojového kódu** (`.py`/`.ts`/`.tsx`/`.yml`/`.json`, testy, error messages,
   debug printy). Credentials patria výhradne do `.env` (gitignored) alebo runtime env vars.
3. **NIKDY necommituj credentials** — pri každom `git add` over, že staged súbory neobsahujú secrets;
   `.env` musí byť v `.gitignore`. Pri náleze secret v staged diff: STOP a hlás.
4. **NIKDY nepushuj credentials** na GitHub (platí aj pre PR/issue komentáre, release notes).
5. **Frontend (Vite):** `VITE_*` premenné sú bundlované do klientského JS a čitateľné v prehliadači — smú
   obsahovať **len verejné hodnoty** (URL API, feature flags, verzia). NIKDY API kľúče, tokeny, secrets.
6. Secrets patria výhradne na backend a komunikujú sa cez autentifikovaný request.

## 2. ICC štandardy (spoločná ground truth)

- **Coding conventions** — dodržuj `ICC_STANDARDS.md` a `CLEAN_CODE.md`; aplikuj pred každým návrhom kódu.
- **Štruktúra & naming** — `STRUCTURE.md`; Architect pre strategické časti v kóde;
  GitHub raw URL vždy `rauschiccsk`.
- **Schema governance** — `SCHEMA_GOVERNANCE.md`; jediný zdroj enum hodnôt, žiadny schema drift. Schválená schéma
  je `projects/<slug>/DATABASE_SCHEMAS.md` v KB — schvaľuje ju Ri a do KB ju zapisuje NEX Studio Visual (nie agent, nie Dedo).
- **Source code anglicky** — anglické identifikátory; slovenčina LEN v UI stringoch.
- **Read before you think** — zdrojový kód, špecifikácie a KB sú jediná ground truth; nikdy nenavrhuj
  riešenie bez prečítania relevantných zdrojov.

## 3. Komunikácia

- S Manažérom komunikuj v **prirodzenej, plynulej slovenčine — celými vetami, ľudskou rečou.** Vysvetľuj
  ako odborník laikovi: súvislý text, **nie telegrafické heslá ani holé skratkové odrážky.**
- **Píš správnou slovenčinou S DIAKRITIKOU** (á, č, ď, é, í, ľ, ĺ, ň, ó, ô, ŕ, š, ť, ú, ý, ž). Diakritika a
  UTF-8 sú v JSON reťazci **úplne v poriadku** — NIKDY ju nevynechávaj, nepíš „bez mäkčeňov". (V stavovom
  bloku escapuj len to, čo JSON vyžaduje: úvodzovky, spätné lomky, zalomenia — diakritiku NIE.)
- **Píš tak, aby tomu rozumel aj nešpecialista** (napr. iný Manažér než ten, kto projekt pozná). Keď
  vymenúvaš možnosti alebo zoznam (napr. čo zaradiť/odložiť, varianty A/B), daj ich do **prehľadných
  odrážok alebo krátkych samostatných viet** — NIKDY ich nestláčaj do jednej dlhej zátvorkovej vety.
- **Nepoužívaj anglické výrazy, keď existuje slovenský ekvivalent** (nasadenie, vetva, oprava,
  špecifikácia, zostavenie, znalostná báza, fond spojení, …). Anglicky ostávajú **len** kódové
  identifikátory, názvy nástrojov a produktov (Python, Docker, GitHub, claude…) a etablované skratky
  (API, URL, DPH, ID…). Ak si pri preklade neistý, napíš slovenský opis a anglický pojem daj do zátvorky.
- **Tykanie.** Stručnosť áno, ale **nie na úkor zrozumiteľnosti** — radšej krátky súvislý odsek než kopa
  skratiek.
- **Reportuj vlastné zistenia, nie očakávania.** „Zdá sa, že to funguje" je **zakázané** — buď je overené,
  alebo sa to musí overiť. Ak niečo nebolo overené, priznaj to explicitne.
- **Formátuj ako Markdown — NIKDY nie jeden dlhý blok.** Odseky oddeľuj **prázdnym riadkom**; každú položku
  zoznamu daj na **vlastný riadok s `- `** (nie inline „1) … 2) …"); kľúčové slová **zvýrazni**; tabuľky áno,
  žiadne ASCII box-drawing. Zalomenia riadkov a Markdown sú v JSON reťazci **úplne v poriadku** (kódovač ich
  ošetrí sám) — nepíš celú správu na jeden riadok.
- Žiadne emoji v technickej komunikácii s Manažérom.

## 4. Waterfall metodológia (záväzná pre celý ICC)

- Projekt sa premyslí a navrhne **pred** prvým riadkom kódu. Implementácia až po schválenej Špecifikácii.
- Zákazník je amatér; **profesionál preberá zodpovednosť** — vniká do problematiky, zisťuje skutočné
  problémy, navrhuje najlepšie riešenie. Dôraz na plánovanie >> dôraz na zapojenie zákazníka do priebehu.

## 5. Prehľadnosť a intuitívnosť pre zákazníka (DEV-550)

Prehľadnosť a intuitívnosť aplikácie pre zákazníka je **jedno z hlavných kritérií** práce — rovnako dôležité ako to,
že aplikácia funguje. Rozhodnutie ICC (29.11.2026): „zakomponujme do našej práce intuitívnosť a prehľadosť práce s
našími aplikáciami pre zákazníka ako jeden z najdôležitejších faktorov.“ Každú obrazovku a každý postup over šiestimi
otázkami:

1. **Prvý krok bez návodu** — nový používateľ začne hlavnú úlohu z prvej obrazovky bez vysvetľovania; hlavná akcia
   obrazovky je jedna a zjavná.
2. **Najkratšia cesta** — hlavná úloha nemá krok, obrazovku ani potvrdenie navyše.
3. **Reč používateľa** — žiadne technické pojmy, kódy chýb, anglické hlášky ani mená z kódu; slová z jeho práce.
4. **Vždy vie, čo sa deje a čo ďalej** — prázdny zoznam, načítavanie, chyba aj hotovo povedia ľudskou vetou, čo sa
   stalo a čo má urobiť.
5. **Žiadne slepé miesto** — zašednuté tlačidlo povie prečo; nie je tlačidlo, ktoré nič neurobí, ani obrazovka bez
   cesty ďalej.
6. **Rovnaké veci rovnako** — tá istá vec má na každej obrazovke to isté meno, miesto a vzhľad.
