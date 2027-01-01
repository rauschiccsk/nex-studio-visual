# Changelog — nex-app-kit

Rám aplikácií ICC podľa šablóny. Každá verzia zodpovedá jednej značke v gite (`vX.Y.Z`); aplikácie si nex-app-kit
pripínajú na konkrétnu verziu. Značky pri zmenách ako v nex-shared: `[vzhľad]`, `[API]`, `[nové]`, `[oprava]`.

> **Pravidlo:** žiadna nová verzia (zmena `package.json` + značka) bez záznamu v tomto súbore — stráži to CI.
> Záznam začína pod nadpisom tromi riadkami pre Manažéra — `Pre Manažéra:`, `Mení správanie: áno|nie`,
> `Aplikácia doplní: …|nič` — po slovensky a bez mien z kódu (DEV-1330, README → Vývoj); stráži to tiež CI.

---

## v0.43.0
Pre Manažéra: Sprievodca vie vysvetliť, čo znamená pojem v aplikácii, a prehľad Sprievodcu ukáže prejdené kroky. V odpovediach ľuďom už nepíše interné mená krokov.
Mení správanie: áno
Aplikácia doplní: vlastné pojmy pre Sprievodcu

Skúška UAT NEX Knowledge 1.6.4 ICC (31.12.2026, karty DEV-881 a DEV-885) našla, že Sprievodca nevie vysvetliť pojem,
do odpovede napísal interné meno kroku a prehľad má prázdny stĺpec Krok.
- `[nové]` `[API]` **Sprievodca vysvetlí pojem aplikácie** (DEV-1312). Na „Čo znamená stupeň Interné?“ vedel len
  povedať, že krok chýba, a zapísal „Chýba krok v katalógu“. Katalóg má nové `terms` — funkciu, ktorá vráti pojmy
  aplikácie s významom a zavolá sa pri každej otázke (zákazník pojmy mení). Odpoveď `explain` vysvetlí pojem bez
  tlačidla vedenia a bez zápisu chýbajúceho kroku; rozhovor skončí stavom „vysvetlený pojem“ (migrácia `kit_0010`)
  a prehľad ich počíta. Úvodná veta Sprievodcu hovorí, že sa dá spýtať aj na význam.
- `[oprava]` **Claude kroky pozná len číslom a názvom.** Dostával interné mená krokov a jedno napísal človeku do vety
  („…stupeň dôvernosti (rules.level)…“). Server mu ich už nepošle ani v katalógu, ani v dôvode odmietnutej cesty;
  Claude vracia cestu číslami krokov.
- `[oprava]` **Stĺpec Krok v Nastaveniach → Sprievodca nie je prázdny.** Dosiahnutý cieľ v ňom menuje kroky, ktoré
  vedenie prešlo, chýbajúci krok vetu, čo chýba, a odmietnutá cesta krok, na ktorom sa zastavila.
- `[oprava]` Manifest pojmy katalógu zachová (spracúval len kroky a objekty) a pojmy, ktoré nie sú funkcia, zastavia
  aplikáciu pri štarte ako ostatné chyby katalógu.
Aplikácie so Sprievodcom to dostanú povýšením šablóny; pojmy si doplnia vo `frontend/src/guide.ts`.

## v0.42.3
Pre Manažéra: Správca v Nastaveniach na záložke Sprievodca vidí každé vedenie zvlášť: kedy bolo, aký mal človek cieľ, ktorými krokmi prešiel, ako skončilo, jeho hodnotenie a čo by mu pomohlo.
Mení správanie: áno
Aplikácia doplní: nič

Skúška UAT NEX DualBook ICC (28.12.2026, karta 0.2.0 „Nastavenia → Sprievodca u správcu“) našla, že správca nevidí
jednotlivé vedenia.
- `[oprava]` **Nastavenia → Sprievodca ukáže každé vedenie zvlášť** (DEV-965). Server posielal vedenia s cieľom,
  krokmi, hodnotením a vetou, čo by človeku pomohlo, už od zavedenia záložky, no záložka kreslila len súčty a udalosti
  — hodnotenie 👎 s komentárom správca nevidel nikde. Teraz má záložka tabuľku „Vedenia“: kedy, cieľ, kroky ich
  názvami, ako vedenie skončilo (pri prerušení číslo kroku a dôvod, ktorý človek klikol), hodnotenie 👍/👎 a „Čo by
  pomohlo“; pod ňou ostávajú „Udalosti“ ako doteraz. Všetko v jazyku správcu (sk, en, hu), bez kódov servera.
  Aplikácie so Sprievodcom to dostanú povýšením šablóny.

## v0.42.2
Skúška UAT NEX Inbox 2.3.0 MÁGERSTAV našla v detaile faktúry IBAN, ktorý sa prekrýva so susedným poľom.
- `[oprava]` `[vzhľad]` **Zoznam pole – hodnota (`KitFields`) má stĺpce podľa miesta, kde stojí, nie podľa okna**
  (DEV-859). Počet stĺpcov určovala šírka okna (`sm:grid-cols-2 xl:grid-cols-3`), takže zoznam v karte široký pol okna
  mal tri stĺpce po šestine okna: v NEX Inboxe IBAN prečnieval cez „Variabilný symbol“ pri 1400 aj 1920 px a ID
  faktúry sa lámalo. Teraz stĺpce určuje šírka miesta (dopyt na kontajner `@container`): dva stĺpce od 42rem, tri od
  64rem, najviac tri ako doteraz; zoznam cez celú stránku vyzerá ako predtým. Hodnota dlhšia než stĺpec sa zalomí vo
  svojom poli a nikdy neprekryje susedné. Aplikácie s `KitFields` (NEX Inbox, NEX DualBook, NEX Finance, NEX Archive,
  NEX HelpDesk, NEX Knowledge, NEX Manager, NEX Team Calendar) to dostanú povýšením šablóny.

