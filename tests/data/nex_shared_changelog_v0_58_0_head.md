# Changelog — nex-shared

Zdieľaný FE dizajn-kit + utility pre ICC aplikácie. Každá verzia zodpovedá jednému git tagu
(`vX.Y.Z`). Aplikácie si nex-shared pripínajú na konkrétnu verziu a povyšujú sa opt-in
(NEX Studio auto-notify pri založení novej verzie aplikácie).

**Značky pri zmenách** — číta ich aj auto-notify prompt v NEX Studiu a vykresľuje ako odznaky:

| Značka | Význam |
|---|---|
| `[vzhľad]` | Mení vzhľad aplikácie → po povýšení treba **vizuálny re-check** (uvidíš ho v náhľade Vizuál). |
| `[API]` | **Nekompatibilná** zmena komponentu/propu → povýšenie môže vyžadovať úpravu v aplikácii. |
| `[nové]` | Nový komponent alebo voliteľná schopnosť (aditívne, nič nerozbije). |
| `[oprava]` | Oprava chyby. |

> **Pravidlo:** žiadna nová verzia (bump `package.json` + tag) bez záznamu v tomto súbore.
> Vynucuje to CI (`.github/workflows/changelog.yml`) — chýbajúca sekcia pre aktuálnu verziu = FAIL.

**Odsek pre Manažéra** (DEV-1330) — záznam verzie začína hneď pod nadpisom `## vX.Y.Z` tromi riadkami, ktoré NEX Studio
ukáže Manažérovi pri ponuke povýšenia namiesto technického záznamu:

```
Pre Manažéra: 1–3 vety po slovensky — čo si po povýšení všimnú ľudia, ktorí aplikáciu používajú
Mení správanie: áno | nie
Aplikácia doplní: čo musí aplikácia sama pridať či zmeniť | nič
```

`áno`, keď ľudia uvidia či zažijú niečo iné (nová funkcia, iná obrazovka, iný text, iné správanie; pri pochybnosti
`áno`); `nie` pri vnútornej oprave, skúškach, stavbe či možnosti, ktorá bez aplikácie nič nezmení. Každý údaj na jednom
riadku, bez mien z kódu — bez spätných úvodzoviek, značiek `[…]`, ciest s lomkou, mien s podčiarkovníkom či veľkým
písmenom vnútri slova; technický záznam so značkami nasleduje po prázdnom riadku. Stráži to
`scripts/check-changelog-manager-notes.mjs` v CI pre verziu v `package.json` a každú verziu novšiu ako v0.19.0.

---

## v0.58.0
Pre Manažéra: Aplikácia môže pri sivom tlačidle Uložiť povedať vlastný dôvod, prečo sa ešte nedá uložiť, napríklad „Vyplňte meno.“ Bez toho sa nič nemení.
Mení správanie: nie
Aplikácia doplní: nič

- `[nové]` **Sivé „Uložiť“ povie dôvod, ktorý dá aplikácia** (DEV-1296). `SaveBar` má vlastnosť `blockedReason`:
  aplikácia ňou povie, prečo sa zatiaľ nedá uložiť („Vyplňte meno.“), a sivé Uložiť to pri nabehnutí myšou povie namiesto
  vety knižnice „Zatiaľ ste nič nezmenili.“ alebo „Najprv opravte pole s chybou.“. Bez nej sa nič nemení. Doteraz veta
  knižnice na tlačidle prebila dôvod, ktorý aplikácia dávala okolo neho — NEX HelpDesk mal v okne nového klienta
  s prázdnym menom pri Uložiť „Zatiaľ ste nič nezmenili.“, hoci nad tlačidlami stálo „Vyplňte meno.“.

## v0.57.0
Pre Manažéra: Potvrdenie vymazania používateľa a zrušenia relácie má červené tlačidlo ako každé iné vymazanie v aplikácii a kým server neodpovie, tlačidlá povedia „Pracujem…“. Zašednuté Uložiť a Zrušiť povedia pri nabehnutí myšou, prečo sa nedajú použiť.
Mení správanie: áno
Aplikácia doplní: nič

- `[vzhľad]` **Potvrdenie vymazania v Používateľoch a zrušenia relácie má tlačidlá knižnice** (DEV-1280). Potvrdzujúce
  tlačidlo je červené podľa témy ako každé iné vymazanie v aplikácii, druhé je bežné tlačidlo: v Používateľoch
  „Naozaj vymazať?“ — „Vymazať“ a „Zrušiť“, v Reláciách „Zrušiť reláciu?“ — „Áno“ a „Nie“. Doteraz si ich panely
  kreslili samy, malé a priehľadné, a v NEX Manageri vyzerali inak ako okno vymazania modulu. Kým odpoveď servera
  nepríde, obe tlačidlá čakajú a povedia „Pracujem…“.
- `[nové]` **`ConfirmInline`** — potvrdenie v riadku tabuľky (otázka, červené potvrdenie, druhé tlačidlo) pre aplikácie,
  ktoré potrebujú to isté vo vlastnej tabuľke.
- `[oprava]` **Zašednuté „Uložiť“ a „Zrušiť“ povedia prečo** (DEV-861). Pod formulárom (`SaveBar`) a pri nastavení
  v Systéme povedia pri nabehnutí myšou „Zatiaľ ste nič nezmenili.“, počas ukladania „Ukladám…“; nastavenie, ktorého
  ponuka sa nedá načítať, povie to. Zašednuté tlačidlo nastavenia v Systéme už nemení farbu pod myšou.

