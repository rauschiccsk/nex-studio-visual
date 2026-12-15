# Changelog — nex-app-kit

Rám aplikácií ICC podľa šablóny. Každá verzia zodpovedá jednej značke v gite (`vX.Y.Z`); aplikácie si nex-app-kit
pripínajú na konkrétnu verziu. Značky pri zmenách ako v nex-shared: `[vzhľad]`, `[API]`, `[nové]`, `[oprava]`.

> **Pravidlo:** žiadna nová verzia (zmena `package.json` + značka) bez záznamu v tomto súbore — stráži to CI.

---

## v0.36.0
- `[nové]` **Otázka do AI chráni údaje — chránené údaje nahradí značkami, odpoveď vráti s hodnotami** (DEV-707).
  Director po školení o bezpečnosti AI agentov: „…aby zabezpečiť to, že pri použití externých AI agentov neboli odoslané
  chránené údaje. … Pri anonymizácii všetky takto chránené údaje sú len na jednom mieste (v jednej tabuľke) formou
  unikátneho ID a samotný text.“ Server: `kit.ask(...)` (parametre ako `claude.ask`) pred odoslaním nahradí mená a firmy
  zo stĺpcov, ktoré manifest menuje v `protected`, hodnoty od kódu (`known`) a všetko, čo sa pozná podľa tvaru (rodné
  číslo s kontrolou, IBAN s kontrolnými číslicami, e-mail, telefón, IČO, DIČ, IČ DPH, heslo, kľúč, token) značkami ako
  `[OSOBA-0012]`; tabuľka značiek `kit_pseudonyms` (migrácia `kit_0007`) ostáva v databáze aplikácie. Odpoveď — text aj
  štruktúrované údaje — príde s hodnotami, `answer.protected` povie počty podľa druhu. Údaj, ktorý po nahradení ostal,
  otázku zastaví (`protected_data_left`, veta sk/hu/en). Bez ochrany len s dôvodom v kóde (`unprotected="…"`), obrázok
  len tak. `nex_app_kit.protected.find` a `kinds` dajú aplikácii druhy a počty pre vlastnú kontrolu (NEX Knowledge
  DEV-739). KONTRAKT.md, časť „Otázka do AI chráni údaje“.

## v0.35.0
- `[nové]` **Sprievodca sa volí pri založení projektu, ako AI** (DEV-737). Director: „Budeme mať aj aplikácie bez
  sprievodcu. … Čí aplikácia bude mať Sprievodcu alebo nie sa rozhodne pri založení projektu, podobne ako to, že
  aplikácia nepoužíva alebo používa AI.“ Kostra šablóny (`scaffold/render.py`) prijme voliteľnú hodnotu `guide`:
  `false` založí aplikáciu bez Sprievodcu a manifest povie `"guide": false`; `true` alebo bez hodnoty je Sprievodca
  zapnutý ako doteraz. NEX Studio Visual hodnotu dáva z poľa „Aplikácia má Sprievodcu“ na stránke Nový projekt.

## v0.34.0
- `[vzhľad]` **Práca na pozadí vyzerá živá — zelený pruh s percentami, výrazný krúžok, čas po sekundách** (DEV-730).
  Director pri skúške na vzorke v NEX Inboxe (14 čítaní, asi dve minúty každé): „…krúžok … stojí a vyzará akoby sa nič
  nerobili … indikátor by som chcel zelenou farbou a s percentami ako už máme vo viacerých miestach“. `BackgroundWork`
  kreslí pruh priebehu z nex-shared (`ProgressBar` v0.53.0 — ten istý ako NEX Studio Visual): „Hotové 4 z 14“ a percentá,
  zelená výplň, pri chybe červená; bežiaca práca nikdy neukáže 100 % pred koncom. Krúžok je zelený a výrazný, čas beží po
  sekundách („beží 9 min 12 s“) a riadok povie, ktorý krok práve beží („teraz 5. z 14“). Texty po slovensky, maďarsky
  a anglicky. Šablóna a jej kostra pripínajú nex-shared v0.53.0 — aplikácia ho dostane pri povýšení šablóny spolu so
  zelenou farbou zmenených nastavení (nex-shared DEV-726).

## v0.33.0
- `[nové]` **Rozhovor s agentom — premenovať a zmazať všade** (DEV-698). Director pri NEX Finance: „…nedá sa
  premenovať alebo zrušiť rozhovor. Chcel by som, aby sme to urobili tak, že všade kde bude rozhovor tieto funkcie budú
  automaticky pridané.“ Frontend: `ConversationList` (Moje rozhovory, Nový rozhovor, ceruzka premenuje, kôš sa ešte raz
  opýta a zmaže) a `ChatMessage` (správa človeka a agenta). Server: `conversation_routes(kit, Model, owner="user_id")`
  dá `PATCH /{id}` s novým názvom a `DELETE /{id}` nad vlastným modelom rozhovorov aplikácie — len pre toho, komu
  rozhovor patrí; cudzí aj neexistujúci rozhovor je 404. Texty po slovensky, maďarsky a anglicky.
- `[vzhľad]` **Správa v rozhovore nemá farbu tlačidla** (DEV-700). Šablóna a jej kostra pripínajú nex-shared v0.52.0
  s farbami správ rozhovoru; `ChatMessage` ich používa. Director: „Prompt ktorý som zadal má takú istú farbu ako
  tlačidlo, je to mätúce.“
- `[oprava]` **Odmietnutá požiadavka na Claude sa nevydáva za výpadok** (DEV-697). Schému odpovede, ktorú API Claude
  odmietne (400 — napríklad `oneOf` na vrchu), `ask` zastaví ešte pred volaním s menom chyby; odpoveď 400 má vlastný
  kód `request_refused` a hlášku „Claude odmietol požiadavku aplikácie — je to chyba aplikácie a opakovanie nepomôže.“
  namiesto „Claude teraz nie je dostupný“. Každý neúspešný ťah zapíše `logger.warning` s kódom a dôvodom.
- `[oprava]` **Aplikácia sa otvára v jednej svojej karte** (DEV-702). Rám (`TemplateApp`, `WebApp`) pustí odkaz na
  okno, ktoré ju otvorilo (`window.opener`) — ďalší klik v kokpite tak nájde tú istú kartu aplikácie, nie novú.

## v0.32.1
- `[oprava]` Verzia servera (`server/pyproject.toml`) nesie číslo verzie ako frontend — v0.32.0 ju nezvýšila a skúška
  verzie v CI zlyhala. Správanie sa nemení; použi v0.32.1.

## v0.32.0
- `[vzhľad]` **Témy sú Šedé a Ostré — Tlmené zaniká** (DEV-686). Šablóna a jej kostra (scaffold) pripínajú
  nex-shared v0.51.0: ponuka témy má Šedé a Ostré; kto mal Tlmené (aj staré „ziva“), má Šedé. Director: „Nastavenie
  Tlmené je zle čitateľné, prosím vyhodiť nevidím v tom zmysel. Zostane Šedé a Ostré“. Aplikácia, ktorá má vo vlastnom
  kóde farby pre `data-theme="tlmene"`, ich pri povýšení môže zmazať.

## v0.31.2
- `[oprava]` Komentáre servera, ktoré v0.31.0 menovali nové mená tém, sa zmestia do dĺžky riadku — kontrola štýlu
  servera v CI pri v0.31.0 a v0.31.1 zlyhala (2× E501). Správanie sa nemení; použi v0.31.2.

## v0.31.1
- `[oprava]` `[vzhľad]` nex-shared **v0.48.1** v šablóne aj v jej kostre: téma Ostré nemýli farbou — kód je výrazná
  neutrálna farba (zelený sa čítal ako úspech), chyba čisto červená (koralová splývala s purpurovou verziou), tmavé pásy
  stavov sú sýtejšie a varovanie vo svetlej podobe výraznejšie (DEV-657).

## v0.31.0
- `[nové]` `[vzhľad]` nex-shared **v0.48.0** v šablóne aj v jej kostre: témy sa volajú **Šedé** (doterajšia Základná),
  **Tlmené** (doterajšia Živá) a pribudla **Ostré** — sýte farby ako v Claude Code, v tmavej podobe čierne plochy
  a biely text, vo svetlej čierny text na bielom, stavy ako plné farebné pásy (DEV-656, DEV-657). Director 07.12.2026:
  „názvy budú: "Šedé", "Tlmené", "Ostré"“. Kto mal vybranú Základnú alebo Živú, má Šedé alebo Tlmené — uložené slovo
  `zakladna` a `ziva` sa číta ako nová téma, server ho prijíma ďalej.

## v0.30.1
- `[oprava]` `[vzhľad]` nex-shared **v0.47.1** v šablóne aj v jej kostre: téma Živá nemýli farbou — vlastný odtieň má len
  názov, verzia a odkaz, ďaleko od farieb stavov; dátum, číslo, kód a nadpis vynikajú neutrálnou farbou; pásy stavov
  sú jemnejšie (DEV-643).
- `[oprava]` Na telefóne horná lišta výber témy neukazuje — miesto patrí menu miesta; téma sa vyberá v Moje konto.

## v0.30.0
- `[nové]` `[vzhľad]` **Téma farieb popri svetlom a tmavom režime** (DEV-642). Director 06.12.2026: „chcel by som mať aj
  v kokpite ale aj v našich aplikáciach toršku živšie farby … nechcem zahodiť túto farebnú kombináciu čo máme, len by
  som chcel pridať ako ďaľšie nastavenie (theme)“ a „aby okrem v Nastaveniach bolo možné vybrať theme aj vedľa režimu
  hore“. Každá aplikácia na šablóne ponúka tému v hornej lište vedľa prepínača režimu aj v Nastavenia → Moje konto (aj
  aplikácia spúšťaná z NEX Managera). Téma sa ukladá s rozložením obrazovky osoby (`kit_user_layouts.theme`, migrácia
  `kit_0006`, `PUT /user-layout` s `theme`), takže platí na každom počítači; server berie slovo témy, zoznam tém je
  v nex-shared. Kto nič nevyberie, má „Základnú“ — doterajšie farby.
- `[nové]` nex-shared **v0.47.0** v šablóne aj v jej kostre: `ThemePicker`, `THEMES`, `applyTheme` a triedy farby textu
  podľa úlohy (`text-role-name`, `-version`, `-time`, `-code`, `-number`, `-heading`, `-link`). Svetlý a tmavý sa
  odteraz volajú režim („Prepnúť na svetlý režim“).

## v0.29.0
- `[nové]` `[vzhľad]` **Úprava a mazanie v riadku tabuľky sú v každej aplikácii ceruzka a kôš** (DEV-641). Director
  05.12.2026 pri Moduloch NEX Managera 1.9.0, kde boli textové odkazy: „úpravy a mazanie vždy dávame ako malé ikony.
  Chcem mať jednotný dizajn, preto všade chcem mať rovnako“. Kit aj kostra stoja na nex-shared v0.46.0, ktorá ponúka
  `RowEditButton` a `RowDeleteButton` — tie isté ikony, aké majú Používatelia (tie ich teraz používajú tiež a ikony
  majú navyše meno pre čítačku obrazovky). Aplikácia ich berie priamo z `nex-shared`; ostatné akcie riadku ostávajú
  krátkym textom. S nex-shared prichádzajú aj v0.45.0 (položka ponuky povie, na čo slúži) a v0.45.1 (formulár stojí
  na telefóne v jednom stĺpci).

## v0.28.0
- `[zmena]` **Vymazať sa nedá len účet `admin` — každého iného človeka správca vymaže, aj iného správcu** (DEV-638).
  Director 05.12.2026: „jediný účet, ktorý sa nebude dať mazať je "admin" ostatné áno“. Dovtedy šablóna nevymazala
  nikoho s rolou Správca (DEV-439) a pri preklepe v mene správcu nebolo cesty späť. Kôš v Používateľoch sa neukáže pri
  účte `admin` ani pri vlastnom účte; server ich odmietne (`KIT-ADMIN` „Účet admin sa nemaže — môžeš zmeniť jeho
  údaje.“, `KIT-SELF` „Vlastný účet nevymažeš — urobí to iný správca.“). Na koho ukazujú záznamy aplikácie, ten sa ako
  doteraz nevymaže (`KIT-USER-IN-USE`). Nová konštanta `ADMIN_USERNAME`.

## v0.27.0
- `[nové]` **Práca na pozadí je v každej aplikácii vidieť rovnako jasne.** Nový prvok `BackgroundWork` ukáže prácu,
  ktorá beží na pozadí: pohyblivý znak, kým beží alebo čaká, koľko je hotové z koľkých (pruh), ako dlho beží a koľko
  asi zostáva (z doterajšieho tempa), čo minula (`spent`, pri AI) a ako skončila — prerušená, zlyhaná s dôvodom
  a ďalším krokom aplikácie, hotová s ďalším krokom. Hodiny sa hýbu samy; texty v slovenčine, maďarčine aj angličtine.
  `useRefreshWhileWorking([práca], obnov)` sa pýta servera každé 3 sekundy, kým práca beží alebo čaká, a potom
  prestane. Server dá prácu v jednom tvare `nex_app_kit.BackgroundWork` (`kind`, `state`, `done`, `total`,
  `started_at`, `error_code`) — KONTRAKT.md, „Práca na pozadí“; tabuľku strážia skúšky frontendu aj servera.
  05.12.2026 Orthodox Hermenia: párovanie etalónu bežalo 19 minút so 181 volaniami Clauda a obrazovka ukazovala len
  „Párovanie“ a „100 / 100“. (DEV-630)

  **Pri povýšení:** prvok a tvar prídu s kitom; aplikácia ich zapojí sama — úloha na pozadí zapisuje `done`
  a `total`, server vráti `BackgroundWork` pri veci, na ktorej práca beží, obrazovka aj Prehľad ju ukážu prvkom
  `BackgroundWork` a tlačidlo, ktoré prácu spúšťa, sa počas behu neponúka.

## v0.26.0
- `[nové]` **Skúšky servera bežia súbežne v 8 častiach a zelený beh dokazuje, že prebehla každá skúška.** NEX Inbox
  2.0.0 čakal pred každým commitom 22 minút na 3 340 skúšok, ktoré bežali jedna po druhej na jednom jadre z 80.
  Server kitu má doplnok pytest, ktorý sa sám načíta v každej aplikácii na šablóne:
  - pri súbežnom behu dostane každá časť vlastnú databázu skúšok — každá premenná `…TEST_DATABASE_URL` menuje
    `<databáza>_gw<n>` ešte pred `conftest.py` aplikácie, takže si časti navzájom nevymažú tabuľky;
  - beh, ktorý skončí zeleno, musí spustiť každú zozbieranú skúšku; keď niektorá neprebehla (spadnutá časť, doplnok,
    ktorý ju potichu vyradil), beh je červený a povie, ktoré chýbajú.

  Kostra `nsv-standard` púšťa skúšky v 8 častiach (`pytest-xdist`, `addopts = "-n 8"` v `backend/pyproject.toml`) —
  počet zmeraný pre NEX Studio Visual na ANDROSe, nie „auto“; `-n 0` púšťa jednu po druhej. Ten istý príkaz `pytest`
  spúšťa Staviteľ aj `Dockerfile.test`. Skúšky ostávajú tie isté, v tej istej chvíli a na Postgrese. (DEV-613)

  **Pri povýšení:** poistky prídu s kitom samy. Súbežný beh aplikácia zapne v `backend/pyproject.toml` ako kostra —
  `pytest-xdist` do závislostí `dev` a `addopts = "-n 8"`; jej `conftest.py` musí vedieť založiť chýbajúcu databázu
  skúšok (kostra: `_ensure_database`).

## v0.25.1
- `[oprava]` **Rozhovor Sprievodcu je čitateľný aj v tmavom režime.** Bubliny „Ako urobiť“ brali farby
  `--color-accent-subtle` a `--color-surface-muted`, ktoré téma nex-shared nemá, a ich svetlé náhradné farby ostali aj
  v tmavom režime pod svetlým textom (biele na bielom, Orthodox Hermenia 2.0.0). Bublina človeka je teraz v
  informačnej farbe témy, bublina Sprievodcu na zvýšenom povrchu s okrajom; aj zvýraznenie kroku, tabuľka a odkaz späť
  berú len farby témy. Stráž `test/theme-colours.test.ts`: každá farba kitu aj kostry existuje v téme nex-shared a
  nemá náhradnú farbu; pozadia rozhovoru majú tmavú podobu. (DEV-555)

## v0.25.0
- `[nové]` **Okno spustené z NEX Managera si pamätá, kde ho človek nechal.** Rám pri štarte zapne pamäť okna
  (nex-shared `rememberLaunchWindow`) každej aplikácii — poloha a veľkosť; okno nechané na celú obrazovku sa
  roztiahne na celú dostupnú plochu. Len v okne, ktoré otvoril NEX Manager; karta prehliadača ani náhľad Vizuálu sa
  nehýbu. Kit aj kostra na nex-shared v0.44.1 (druhé volanie v aplikácii nič nezdvojí). (DEV-341)
- `[vzhľad]` **Web má ponuku zo šablóny.** Rám webu `WebApp` kreslí ten istý rám ako administrácia: ľavý panel s
  „Úvod“ a položkami z manifestu webu (`nav`), na telefóne za tlačidlom ponuky; hore miesto, meno konta a „Odhlásiť
  sa“; `KitPage` má cestu späť aj na webe. Kostra webu stráži, že každá obrazovka webu má položku v ponuke
  (`web/src/test/menu.test.ts`). Web, ktorý si ponuku postavil sám (Orthodox Register — WebNav), ju pri povýšení
  odstráni. (DEV-525)
- `[oprava]` Skúška Sprievodcu „dlhé státie na kroku“ meria až po označení tlačidla kroku — bez pretekov s
  vykreslením obrazovky. (DEV-535)

## v0.24.1
- `[zmena]` **Katalóg krokov Sprievodcu má v kostre vlastný súbor** `frontend/src/guide.ts` (`export const guide:
  GuideCatalog`, so vzorom kroku); `app.ts` ho dáva rámu. Tam ho hľadá aj kontrola kokpitu pred Overením. (DEV-536)

## v0.24.0
- `[nové]` **Sprievodca.** Aplikácia na šablóne má Sprievodcu, kým manifest nepovie `"guide": false`, a ukáže ho, keď
  jej katalóg má aspoň jeden krok (bez krokov ostáva „Ako začať“ s písanou príručkou). „Ako začať“ je potom
  „Ako urobiť“: človek napíše, čo chce urobiť, Sprievodca pozrie stav aplikácie, opýta sa, krátko povie kroky
  a ponúkne vedenie krok za krokom — otvorí obrazovku kroku, zvýrazní tlačidlo, povie vetu a sám pokračuje, keď je
  krok hotový; kliká vždy človek. Otvorí sa aj z hornej lišty na každej obrazovke a vedenie prežije prechod medzi
  obrazovkami aj obnovenie stránky. Cestu skladá Claude len z katalógu krokov, ktorý dáva aplikácia
  (`defineApp(…, { guide })`, `guideTarget`); chybný katalóg zastaví aplikáciu pri štarte. Spätná väzba — chýbajúci
  krok, blúdenie, tlačidlo mimo obrazovky, nespoznaný hotový krok, prerušené vedenie, hodnotenie, nápad, poznámka
  Sprievodcu — je v Nastaveniach → Sprievodca pre správcu. Server: tabuľky `kit_guide_sessions`, `kit_guide_events`
  (migrácia `kit_0005`), cesty `/guide/*` (KONTRAKT.md → Sprievodca). Na nex-shared v0.44.0 (záložka „Sprievodca“).
  Director 28.11.2026: „…aby človek ktorý nikdy nevidel a ani nevie načo slúži sadol si k naším aplikáciám a začal
  používať.“ (DEV-535)

## v0.23.0
- `[nové]` **Aplikácia môže mať web.** Okrem administrácie (`frontend/`, prihlásenie menom) môže mať aplikácia na
  šablóne aj web (`web/`) na tom istom serveri — manifest `"web": true`, len s vlastným heslom. Web má vlastné kontá:
  prihlasujú sa e-mailom, ktorý je medzi kontami webu jedinečný, a nezávisia od kont administrácie (tam môže byť jeden
  e-mail na viacerých kontách). Registrácia je žiadosť: správca ju v administrácii (Nastavenia → Kontá webu) schváli
  alebo zamietne a aktívne konto môže vypnúť a znova zapnúť. Server: tabuľky `kit_web_accounts` a `kit_web_sessions`
  (migrácia `kit_0004`), cesty `/web/auth/*` a `/web-accounts` (KONTRAKT.md → Web), vlastné cookie relácie webu.
  Knižnica: `WebApp` — rám webu s prihlásením e-mailom, žiadosťou o registráciu a hornou lištou — a `useWebAccount`;
  náhľad Vizuálu odpovedá aj za web. Kostra: `web/` vznikne z vyplneného `frontend/` s rámom webu a vlastným
  manifestom a textami, `docker-compose.yml` dostane službu `web`; `render.py --add-web` dá web aj projektu, ktorý už
  na šablóne je, bez zmeny ostatného. Na nex-shared v0.43.0 (záložka „Kontá webu“). Orthodox Register 26.11.2026 —
  kňazi vo webe, správca v administrácii (DEV-523).

## v0.22.0
- `[vzhľad]` **Každý formulár ukladá rovnako.** Kit aj kostra sú na `nex-shared` v0.42.1: pod formulárom sú Zrušiť a
  Uložiť, obe aktívne len pri zmene (`SaveBar`, `hasChanges`); Zrušiť zahodí zmeny, v okne ho zavrie. Pri tlačidle sa
  „Uložené“ už nepíše — `announceSaved()` ukáže „✓ Uložené“ zelenou vpravo hore a rám aplikácie mu dáva miesto.
  Nastavenia šablóny (Systém, Agenti, Moje konto, Používatelia) tak ukladajú už teraz. NEX HelpDesk 26.11.2026
  ukazoval „Uložené.“ pri tlačidle aj po zmene, ktorá uložená nebola (DEV-520). Existujúca aplikácia to dostane vo
  svojej ďalšej verzii, keď Manažér povýši nex-shared; vlastnú lištu formulára nahradí `SaveBar`.

## v0.21.0
- `[vzhľad]` **Nová aplikácia má polia so šírkou podľa údaja.** Kostra aj kit sú na `nex-shared` v0.41.2: pole a výber
  už nie sú roztiahnuté cez celú obrazovku — čas je úzky, dátum, číslo a telefón o niečo širšie, bežné pole vyplní
  svoj stĺpec najviac do rozumnej šírky a výber je široký ako jeho možnosti, na telefóne vyplní svoje miesto; dlhý
  text dostane `width="full"`. NEX HelpDesk 26.11.2026 mal čas „08:00“ cez celú obrazovku a druhý čas za jej okrajom
  (DEV-518). Existujúca aplikácia to dostane vo svojej ďalšej verzii, keď Manažér povýši nex-shared.

## v0.20.0
- `[nové]` **Šípka späť na predchádzajúcu obrazovku a tesné riadky pre každú aplikáciu.** `KitPage` je obrazovka
  aplikácie: keď na ňu človek prišiel z inej, nad nadpisom má „← názov predchádzajúcej obrazovky“ a vráti sa ním aj
  s filtrom a záložkou, postupne cez viac krokov; položka ľavého panela začína novú cestu (`KitBackLink`, pamäť cesty
  v karte prehliadača). `KitTable` je DataTable z nex-shared s tesnými riadkami — tlačidlá a polia v bunke riadok
  nenaťahujú — a `KitFields` zoznam pole–hodnota hlavičky dokladu. Kostra nového projektu stavia Prehľad cez
  `KitPage`. Doteraz si to každý projekt staval sám, až keď to Manažér vo Vizuáli vypýtal — NEX DualBook 0.1.0
  26.11.2026 (DEV-517). Existujúca aplikácia prejde na tieto časti vo svojej ďalšej verzii.

## v0.19.1
- `[oprava]` **Aplikácia prijme veľký súbor.** Webový server kostry (`frontend/nginx.conf`) prijme súbor až do 2000 MB a
  veľké nahrávanie dostane čas dôjsť k serveru; o skutočnom limite rozhoduje nastavenie aplikácie, ktoré väčší súbor
  odmietne vetou. Doteraz kostra veľkosť neuvádzala, platil predvolený 1 MB nginx a každý väčší súbor skončil holou
  chybou 413 — Orthodox Hermenia 22.11.2026 neprijala ani jedno PDF etalónu (DEV-495). CI šablóny teraz pošle 2 MB cez
  skutočný webový server vyplnenej aplikácie. Existujúca aplikácia to dostane úpravou svojho `frontend/nginx.conf`
  podľa kostry.

## v0.19.0
- `[oprava]` **Každá nová verzia aplikácie vezme najnovší Claude Code.** Kostra aplikácie s AI inštaluje Node.js vpredu
  obrazu servera a samotný Claude Code až za kódom a dokumentmi aplikácie — nová verzia (aj zmena kódu) tú vrstvu
  postaví znova. Doteraz stál hneď na začiatku a jeho vrstva ostávala v pamäti stavby: Orthodox Hermenia postavená
  21.11.2026 mala Claude Code zo začiatku novembra a rodina „opus“ v nej spúšťala starší Opus 4.8 (DEV-490).
  Existujúca aplikácia to dostane úpravou svojho `backend/Dockerfile` podľa kostry.
- `[oprava]` **Model, ktorý naozaj odpovedal.** `answer.model` je model zvolenej rodiny — Claude Code vedľa neho uvádza
  aj pomocný model a šablóna doteraz brala prvý uvedený, takže protokol pri úlohe na Sonnete či Opuse hlásil Haiku.
- `[oprava]` **Žiadna tichá náhrada modelu.** Keď Claude Code zvolenú rodinu nepozná a odpovie iným modelom, volanie
  zlyhá kódom `model_unavailable` s vetou pre človeka (sk, hu, en) — aplikácia spustí presne model z Nastavení, alebo
  povie, že to nejde.

## v0.18.0
- `[nové]` **Claude cez predplatné pre každú aplikáciu s AI.** Šablóna dodá spoločný prístup ku Claudovi
  (`nex_app_kit.claude`): Claude Code s ročným kódom predplatného Claude (`CLAUDE_CODE_OAUTH_TOKEN`) — rodina modelu,
  štruktúrovaný výstup podľa schémy, obrázky na vstupe, časový strop, presný model a spotreba z výsledku behu, chyby
  s vetou v jazyku človeka (kód chýba, kód odmietnutý, limit predplatného, strop, nedostupné) a overenie spojenia.
  Orthodox Hermenia si prístup napísala sama, knižnicou `anthropic` s kľúčom API, proti štandardu ICC „len predplatné
  Claude“ — ročný kód z karty zákazníka bol odmietnutý a v PROD nefungovalo nič, čo potrebuje AI. Aplikácia už vlastný
  prístup nepíše (DEV-460).
- `[nové]` **Kostra aplikácie s AI** má Claude Code v obraze servera a v `.env.example` povinné tajomstvo zákazníka
  „Ročný kód predplatného Claude (claude setup-token)“.
- `[API]` **Agenti si vyberajú aj rodinu Fable** (`GET /agent-settings/models`: fable, opus, sonnet, haiku).

## v0.17.0
- `[oprava]` **Správca si v Používateľoch zmení meno aj heslo.** V Orthodox Hermenia správca menil svoje meno, prehliadač
  mu do prázdneho poľa hesla vložil uložené heslo a uloženie skončilo hláškou „Svoje heslo si zmeň v Moje konto.“ Pole
  hesla prehliadač sám nevyplní (nex-shared v0.40.0) a správca smie zmeniť heslo komukoľvek, aj sebe: inému je to
  inicializačné heslo, ktoré si pri prihlásení zmení, sebe riadne heslo — jeho ostatné prehliadače sa prihlásia znovu.
- `[nové]` **Oko pri hesle ukáže, čo človek práve píše.** V Moje konto a pri prvom vlastnom hesle pre každého; v
  Používateľoch len pri vlastnom účte správcu — inému správca len zadá nové inicializačné heslo. Uložené heslo sa
  zobraziť nedá, preto tam oko nie je.
- `[API]` **Moje konto a prvé vlastné heslo sa nepýtajú na súčasné heslo.** `POST /auth/change-password` ho nežiada
  (`current_password` staršieho rámu sa ignoruje); heslo, ktoré človek má, znovu nevyberie.
- `[API]` **Správcu nemožno vymazať, ani seba** (`KIT-ADMIN`). Používatelia mu vymazanie neponúkajú, len zmenu údajov;
  vo vlastnom riadku sa neponúka ani deaktivácia. Kto má odísť, dostane najprv inú rolu (DEV-439).

## v0.16.4
- `[oprava]` **Nová aplikácia dostane overené verzie balíkov.** Kostra šablóny nemala zámok balíkov frontendu, takže
  aplikácia si pri založení brala najnovšie verzie z toho dňa. 18.11.2026 tak dostala Rollup 4.68.6, vydaný v to ráno,
  ktorý v obraze frontendu (node:22-alpine) neprečíta react-dom/client.js — frontend novej aplikácie sa nepostavil a
  CI v0.16.3 bolo červené. Kostra teraz nesie `frontend/package-lock.json` s verziami, s ktorými prešli kontroly
  šablóny (`scaffold/lock.py`, verzie k zvolenému dňu); pri vyplnení sa doplní len nex-app-kit, ostatné verzie ostanú
  — stráži to CI (`scaffold/check_lock.py`). Verzie sa povyšujú vedome pri vydaní šablóny. Nesie aj opravu v0.16.3
  (úprava človeka bez e-mailu) (DEV-428, DEV-422).

## v0.16.3
- `[oprava]` **Správca zmení človeka, ktorý nemá e-mail.** Server šablóny pri každej úprave človeka vyžadoval e-mail, takže
  človeku bez neho (založenému skôr, než bol povinný, alebo NEX Managerom) správca nezmenil jazyk, rolu ani meno, kým mu
  e-mail nedoplnil. Úprava takého človeka e-mail nevyžaduje; zadaný e-mail sa overuje ako doteraz, kto e-mail má, nestratí
  ho, a nový človek ho potrebuje. Formulár Používateľov to dovolí od nex-shared v0.39.1 (DEV-422).

## v0.16.2
- `[oprava]` **Náhľad Vizuálu hovorí názvy nastavení šablóny v jazyku človeka.** Od v0.14.0 nesú nastavenia šablóny
  (odhlásenie po nečinnosti, najdlhšie prihlásenie) kľúče, ktoré do jazyka človeka prekladá server. Náhľad server
  nemá a v Nastavenia → Systém ukazoval holé kľúče (`kit.setting.idle.label`) v každom jazyku. Teraz ich povie z tých
  istých katalógov ako server a rovnako ustúpi: jazyk človeka, hlavný jazyk aplikácie, slovenčina. Skutočná aplikácia
  ich hovorila správne aj predtým (DEV-421).

## v0.16.1
- `[oprava]` **Ako začať v každom jazyku aj v obraze aplikácie.** Server kostry kopíroval do obrazu len
  `docs/AKO_ZACAT.md`, takže `AKO_ZACAT.<jazyk>.md` sa k človeku v inom jazyku nedostal, hoci ho šablóna od v0.16.0
  vie povedať. Kostra teraz kopíruje `AKO_ZACAT*.md`. Aplikácia založená na staršej kostre si riadok v
  `backend/Dockerfile` upraví sama (DEV-418).

## v0.16.0
- `[nové]` **Správca mení jazyk človeka v Používateľoch.** Pri každom človeku je jeho jazyk a v úprave človeka voľba jazyka
  (nex-shared v0.39.0); server ho prijme pri úprave aj založení človeka (`language`) a jazyk, ktorým aplikácia nehovorí,
  odmietne. Človek, ktorý si jazyk nevybral, ďalej nasleduje jazyk inštalácie (DEV-415).
- `[nové]` **Vlastné hlášky servera aplikácie v jazyku človeka.** Aplikácia dá šablóne katalógy svojich viet
  (`backend/app/locales/<jazyk>.json`, `load_server_messages`, `AppKit(server_messages=…)`); odmietnutie s kľúčom `app.…`
  server povie v jazyku, ktorý žiada požiadavka. Katalóg, ktorý nesedí s hlavným jazykom (chýbajúci jazyk či veta, iné
  hodnoty v `{…}`, kľúč mimo `app.`), aplikáciu nespustí. Kostra novej aplikácie má prázdny katalóg pre každý jazyk.
- `[nové]` **Aktualizácie a Ako začať v jazyku človeka.** Vedľa `RELEASE_NOTES.md` a `AKO_ZACAT.md` súbor jazyka
  (`RELEASE_NOTES.hu.md`, `AKO_ZACAT.en.md`); kde chýba, ukáže sa hlavný.
- `[nové]` **Stránka hovorí svojím jazykom.** Rám nastaví `lang` na `<html>` podľa jazyka obrazoviek (aj na prihlásení)
  — prehliadač neponúka preklad zo slovenčiny, čítačka obrazovky číta správnou výslovnosťou.
- Šablóna stojí na nex-shared v0.39.0.

## v0.15.2
- `[oprava]` **Skúška vyplnenej aplikácie prejde aj kontrolou štýlu.** Oprava z v0.15.1 pridala do skúšky aplikácie import
  v poradí, ktoré kontrola štýlu aplikácie (ruff) odmietne — CI novej aplikácie by padlo na štýle. Import je v správnom
  bloku; kontrola štýlu prejde na aplikácii s prihlásením heslom aj cez NEX Manager. Verziu 0.15.1 nepoužívať (DEV-398).

## v0.15.1
- `[oprava]` **Skúška vyplnenej aplikácie čaká hlášku v hlavnom jazyku aplikácie.** Kostra dávala aplikácii skúšku
  servera, ktorá pri spustení bez prepojenia s NEX Managerom čakala slovenskú vetu. Aplikácia s iným hlavným jazykom
  (napríklad maďarčinou) odpovedá — správne — vo svojom hlavnom jazyku, a jej vlastná skúška preto padla hneď po založení.
  Skúška teraz porovná vetu katalógu šablóny v hlavnom jazyku aplikácie. CI šablóny vypĺňa kostru s maďarčinou ako hlavným
  jazykom, takže to odteraz stráži (DEV-398).

## v0.15.0
- `[nové]` **Angličtina ako tretí jazyk šablóny.** Rám (ľavý panel, prihlásenie, Nastavenia, Moje konto, chybové stránky,
  pás UAT), hlášky servera šablóny aj názvy jej nastavení hovoria aj po anglicky (`src/locales/en.ts`,
  `server/src/nex_app_kit/locales/en.json`). Manifest aj kostra poznajú jazyk `en`; nová aplikácia s angličtinou dostane
  aj anglický katalóg svojich textov. Šablóna stojí na nex-shared v0.38.0, ktorá hovorí po anglicky. Aplikácia, ktorá
  angličtinu neponúka, sa nemení (DEV-398).

## v0.14.1
- `[oprava]` **Serverový balík nesie katalógy svojich hlášok.** Vo verzii 0.14.0 chýbali v nainštalovanom balíku súbory
  `locales/sk.json` a `locales/hu.json`, takže server aplikácie na šablóne 0.14.0 sa nespustil (vlastné skúšky balíka
  bežia zo zdrojového stromu a chybu nevideli). Verziu 0.14.0 nepoužívaj — 0.14.1 je tá istá funkcia s úplným balíkom.
  Nová skúška `test_every_file_the_package_reads_is_packaged.py` nepustí súbor balíka, ktorý sa nepribalí. (DEV-394)

## v0.14.0
- `[nové]` **Aplikácia hovorí s každým v jeho jazyku — slovenčina a maďarčina.** Rám šablóny (ľavý panel, horná lišta,
  prihlásenie, zmena hesla, Nastavenia, Ako začať, Aktualizácie, pás UAT, chybové stránky) berie texty z katalógov
  jazykov (`src/locales`, nad katalógmi nex-shared ≥ 0.37.0). Aplikácia v manifeste povie, akými jazykmi hovorí
  (`"languages": ["hu", "sk"]`, hlavný prvý; bez neho len slovenčina) a svoje vlastné texty dá do tých istých katalógov
  (`defineApp(data, { messages })`; položka ľavého panela môže byť kľúč). Každý používateľ si jazyk zvolí v „Moje konto“
  (`PUT /auth/language`, jazyk ostáva pri ňom — `kit_users.language`, migrácia `kit_0003`); kto si nevybral, dostane
  jazyk inštalácie (`NEX_LANGUAGE`, zapisuje ho kokpit), už na prihlásení. Aplikácia spúšťaná z NEX Managera prevezme
  jazyk, ktorý Manager pošle pri spustení. Server píše hlášky v jazyku, ktorý mu klient povie (`Accept-Language`),
  stránka chyby pri spustení v jazyku prehliadača, systémové nastavenia šablóny tiež. Text, ktorý aplikácia nepreloží
  do všetkých svojich jazykov, ju zastaví pri štarte s menom textu a jazyka. Nový príkaz `nex-check-texts src`
  (a `nex-app-kit/check-texts`) nájde text napísaný natvrdo mimo katalógu; kostra ho púšťa vo svojich skúškach
  v aplikácii s viacerými jazykmi. Aplikácia, ktorá hovorí len po slovensky, sa správa ako doteraz. (DEV-394)

## v0.13.0
- `[nové]` **Aplikácia ukáže, komu inštalácia slúži.** Kokpit (od 4.138.0) pri každom nasadení zapíše backendu
  inštalácie meno zákazníka a prostredie (`NEX_CUSTOMER_NAME`, `NEX_ENVIRONMENT`) a rám ich ukáže: názov okna
  „<aplikácia> — <zákazník> (UAT)“, meno zákazníka hore v ľavom paneli aj na karte prihlásenia, a UAT dostane nad každou
  stránkou výrazný pás „Skúšobné prostredie (UAT) — <zákazník>“ (na karte prihlásenia značku), aby sa skúšobná
  inštalácia nezamenila s ostrou. Nainštalovaná aplikácia sa pomenuje tými istými slovami — server vydá jej popis pre
  túto inštaláciu (`GET /installation/manifest.webmanifest`) a rám naň presmeruje odkaz v hlavičke stránky, takže ikona
  na ploche, lišta aj Alt+Tab povedia, čia je. Nové cesty `GET /installation` a `GET /installation/manifest.webmanifest`
  (vždy, aj bez prihlásenia). Aplikácia nemusí nič meniť okrem verzie šablóny; mimo kokpitu vyzerá ako doteraz.
  (DEV-377)

## v0.12.0
- `[nové]` **Prehľad len pre niektorých.** Aplikácia môže položku Prehľad v ľavom paneli skryť pred ľuďmi, ktorí ju
  nemajú vidieť — tým istým spôsobom ako svoje položky: `defineApp(data, { visible: { "/": useSeesOverview } })`.
  Prehľad sa ukáže, len keď háčik povie áno; kým to nevie, je skrytý. Kto Prehľad nevidí, nedostane ho ani ako prvú
  obrazovku: rám ho pošle na prvú vlastnú položku aplikácie, ktorú vidí (bez vlastnej podmienky, správcovská len
  správcovi), inak na Ako začať. Aplikácia bez podmienky sa správa ako doteraz. Údaje Prehľadu musí aplikácia aj tak
  chrániť na svojom serveri. Prvé použitie: NEX Finance, kde Operátor Prehľad pre vedenie nevidí. (DEV-368)

## v0.11.2
- `[oprava]` **Stráž spoločných úložísk nehádá.** Stráž kostry `src/test/shared-copies.test.ts` (`sharedCopies.ts`)
  hľadala úložiská, ktoré načítajú údaje zo servera, podľa spôsobu načítania — a úložisko, ktoré načíta cez vlastnú
  pomocnú funkciu, prehliadla. Teraz platí ako v kokpite: každé spoločné úložisko (zustand, aj `zustand/vanilla`
  s `createStore`) sa prihlási k zmenám servera (`onServerChange`), alebo v svojom súbore jedným riadkom povie, prečo
  nemusí — `Copy of server data: none — …` či `Copy of server data: changed only by this store — …` (KONTRAKT.md,
  „Údaje na viacerých obrazovkách“). Funkcia stráže sa volá `storesThatDoNotFollowTheServer`; aplikácia, ktorá má kópiu
  stráže, prevezme oba súbory zo šablóny a úložiskám bez prihlásenia dopíše riadok s dôvodom. (DEV-316)

## v0.11.1
- `[oprava]` **Kód z kostry je celý po anglicky.** Poznámky, docstringy a mená skúšok, ktoré kostra zapíše do každej
  aplikácie, boli na 75 riadkoch po slovensky (nginx.conf, náhľad „Vizuál“, `index.html`, `icon.svg`, stráž
  `shared-copies.test.ts` …) a kontrola jazyka kokpitu ich chytila až vtedy, keď ich agent skopíroval: 05.11.2026 stála
  na nich rýchla oprava NEX Managera 1.5.4. Text, ktorý aplikácia ukazuje človeku, ostáva po slovensky; meno obrazovky
  či citát stojí v úvodzovkách na jednom riadku, meno aplikácie v komentári `docker-compose.yml` tiež. Nová skúška
  `scaffold/tests/test_language.py` vyplní kostru ako kokpit (pre obe prihlásenia) a zlyhá na slovenskej poznámke
  v ktoromkoľvek súbore; súbor druhu, ktorý nevie čítať, je tiež chyba. (DEV-313)

## v0.11.0
- `[nové]` **Zmena prihláseného človeka sa ukáže všade naraz.** Rám sa prihlási k zmenám servera (`onServerChange`
  z nex-shared v0.33.0) a po každej zmene prihláseného človeka — v Moje konto, v Používateľoch alebo na vlastnej
  obrazovke aplikácie — obnoví Moje konto, ľavý panel aj „Prihlásený ako“ bez obnovenia stránky; panel Moje konto
  sleduje aktuálne údaje. 05.11.2026 NEX Manager: e-mail zmenený v Používateľoch, Moje konto ukazovalo starý. (DEV-311)
- `[nové]` **Pravidlo a stráž pre každú aplikáciu.** KONTRAKT.md, „Údaje na viacerých obrazovkách“: spoločné úložisko,
  ktoré načíta údaje zo servera, sa prihlási k zmenám a obnoví sa samo. Kostra nesie stráž
  `src/test/shared-copies.test.ts` (`sharedCopies.ts`): úložisko bez prihlásenia je chyba skúšok. Director 05.11.2026:
  „… prosím raz a navždy zabezpečiť, aby nič také už viackrát sa nestalo ani v kokpite ani v našich aplikáciách.“
- `[API]` Šablóna a kostra stoja na nex-shared v0.33.0.

## v0.10.0
- `[API]` **Jeden e-mail pri viacerých účtoch.** E-mail človeka už nie je jedinečný: migrácia `kit_0002` zruší obmedzenie
  `uq_kit_users_email` a odmietnutie `KIT-EMAIL-TAKEN` („Tento e-mail už používa iný používateľ.“) zaniklo v Moje konto aj
  v Používateľoch. Prihlasovacie meno ostáva jedinečné. Kto má dva účty (napríklad správcu a bežný), má pri oboch svoj
  e-mail — aj v aplikácii spustenej z NEX Managera, ktorá e-mail preberá. Pravidlo jedinečnosti nikto nezadal: prišlo
  z prvého návrhu NEX Managera (jún 2026) a šablóna ho prevzala. Director 05.11.2026: „chcem aby emailová adresa bola
  moja pri obidvoch.“ (DEV-310)

## v0.9.1
- `[oprava]` **„Moje konto“ povie, prečo server odmietol.** Šablóna a kostra stoja na nex-shared v0.32.0: keď server
  uloženie údajov alebo zmenu hesla odmietne vlastnou vetou („Tento e-mail už používa iný používateľ.“, „Súčasné heslo
  je nesprávne.“), panel ju ukáže namiesto „Uloženie zlyhalo. Skús to znova.“ 05.11.2026 to v NEX Manageri 1.5.1
  zatajilo, že zadaný e-mail má iný účet. Bez vety servera ostáva všeobecná veta. (DEV-309)

## v0.9.0
- `[nové]` **Verzia aplikácie z poznámok k vydaniu.** `nex_app_kit.docs.newest_version(docs_dir)` vráti najnovšiu
  verziu, ktorá má poznámky (`v1.2.0/RELEASE_NOTES.md` → `1.2.0`). Kostra (`scaffold/nsv-standard`) berie verziu servera
  z `APP_VERSION`, ktorú dodá kokpit pri nasadení, inak z najnovších poznámok — už nie z čísla v kóde; predpis služieb
  nechá `APP_VERSION` prázdne. Prvé PROD, ktoré poznámky premenuje na 1.0.0, tak nemá v aplikácii čo hľadať a meniť.
  04.11.2026 mala NEX Knowledge „0.2.1“ zapísané na piatich miestach a po premenovaní na 1.0.0 jej hlavná vetva
  sčervenala. (DEV-307)

## v0.8.0
- `[API]` **Heslo bez obmedzenia dĺžky.** Server odmietne len prázdne heslo (`KIT-PASSWORD-EMPTY`); kódy
  `KIT-PASSWORD-SHORT` a `KIT-PASSWORD-LONG` zanikli. Heslo dlhšie ako 72 bajtov (najviac, čo bcrypt číta) sa pred
  bcryptom zhustí cez SHA-256, takže sa ráta celé; kratšie ide do bcryptu ako doteraz, odtlačky z NEX Managera a kokpitu
  platia ďalej. `PASSWORD_MIN_LENGTH` = 1 na serveri aj vo frontende, obrazovka zmeny hesla nepíše „aspoň 8 znakov“.
  Pravidlo Directora: „Dĺžku, zložitosť ani tvar hesla neobmedzujem a nenavrhujem — o hesle rozhoduje Director; nástroj
  odmietne nanajvýš prázdne heslo.“ (DEV-296)
- `[API]` Šablóna a kostra stoja na nex-shared v0.31.0.

## v0.7.0
- `[nové]` **Tlačidlo aplikácie v riadku človeka v Nastaveniach → Používatelia** (`defineApp(data, { userActions })`).
  Všetko o ľuďoch ostáva v tejto jednej záložke: NEX Manager z nej otvorí okno „Prístupy“ (skupiny, aplikácie a história
  človeka) namiesto druhej obrazovky s ľuďmi v ľavom paneli. Čo uvidí ten, kto ľudí spravovať nesmie, rozhodne aplikácia.
  Director 03.11.2026: „Všetko má byť len v nastaveniach v záložke používatelia.“ (DEV-293)
- `[API]` Šablóna stojí na nex-shared v0.30.0 (`UsersPanel rowActions`); kostra tiež.

## v0.6.0
- `[nové]` **Náhľad Vizuálu ukáže v Nastaveniach → Používatelia ukážkových ľudí aplikácie**
  (`previewHandlers({ manifest, user, users })`). Prihlásený človek je medzi nimi vždy — ten s rovnakým `id`, inak
  pribudne na začiatok; chýbajúce polia sa doplnia a úprava človeka zachová, čo nemení. Bez `users` ostáva náhľad,
  ako bol. V náhľade NEX Managera 1.5.0 ukazovali Nastavenia dvoch ľudí a „Ľudia a prístupy“ ôsmich (DEV-292).

## v0.5.0
- `[nové]` **Aplikácia sa dozvie, keď šablóna človeku ukončí prihlásenie** (`AppKit(on_account_change=…)`,
  `AccountEvent`): odhlásenie, zmena vlastného hesla, nové heslo od správcu, vypnutie účtu, zrušenie relácie
  v Reláciách a zmazanie používateľa — v tej istej transakcii ako úkon, takže zápis aplikácie stojí a padá s ním.
  Uplynutie času ani nepotvrdenie z NEX Managera úkon nie je. NEX Manager na šablóne tak naďalej odhlási človeka aj
  v aplikáciách spustených z neho (DEV-290).
- `[API]` `Sessions.end_all` prijme `event=`; bez neho končí relácie ako doteraz a aplikácii nič nehlási. Nová
  `Sessions.revoke` pre zrušenie jednej relácie (DEV-290).
- `[oprava]` `package-lock.json` nesie číslo verzie balíka (stálo na 0.3.0).

## v0.4.0
- `[nové]` **Položka ľavého panela len pre niektorých ľudí** (`defineApp(data, { visible: { "/statutory": useIsStatutory } })`).
  Háčik aplikácie rozhodne; položka sa ukáže, až keď povie áno. NEX Knowledge tak drží Uchovávanie len pre konateľov
  (DEV-257).
- `[nové]` **Systémové nastavenie s výberom z ponuky aplikácie** (`SettingDefinition(choices=…)`, nex-shared v0.29.0).
  Server pošle ponuku pri zozname nastavení, hodnotu mimo nej odmietne a keď sa ponuka nedá načítať, povie to
  (`503 KIT-UNAVAILABLE`) (DEV-257).
- `[nové]` **Aplikácia sa dozvie o zmene nastavenia** (`AppKit(on_setting_change=…)`) v tej istej transakcii — zápis do
  jej denníka stojí a padá so zmenou (DEV-257).
- `[API]` Riadok systémového nastavenia nesie pole `choices` (KONTRAKT.md); šablóna stojí na nex-shared v0.29.0.

## v0.3.0
- `[nové]` **Kostra šablóny** (`scaffold/nsv-standard/`, `scaffold/render.py`): frontend s rámom a náhľadom Vizuálu,
  `app.manifest.json`, server na AppKit (FastAPI, SQLAlchemy, Alembic — tabuľky šablóny pred tabuľkami aplikácie,
  skúšky na Postgrese), docker-compose (db, migrate, backend, frontend, test), blok `.env.example` podľa spôsobu
  prihlásenia a `docs/AKO_ZACAT.md`. Kokpit ju vyplní pri zakladaní projektu; CI ju vyplní každým commitom, postaví
  a pustí jej skúšky (DEV-253).
- `[nové]` **Odpovede pre náhľad Vizuálu** (`nex-app-kit/preview`, `previewHandlers`): rám sa v náhľade bez servera
  otvorí prihlásený, s celým ľavým panelom a Nastaveniami; agent píše odpovede len pre vlastné obrazovky (DEV-253).
- `[nové]` **Migrácie šablóny zvnútra migrácií aplikácie** (`upgrade_database`) — jeden príkaz `alembic upgrade head`
  pripraví tabuľky šablóny aj aplikácie (DEV-253).
- `[nové]` Aplikácia spúšťaná z NEX Managera naštartuje aj bez prepojenia; spustenie vtedy povie, že prepojenie chýba.
  Stav servera odpovedá aj na `/health` (sondy kokpitu a Docker) (DEV-253).
- `[oprava]` Nastavenia prihlásenia šablóny sú opísané raz (`kit_settings.json`) pre server aj náhľad (DEV-253).

## v0.2.0
- `[nové]` **Server šablóny** (`server/`, Python balík `nex_app_kit`): celé štandardné rozhranie z KONTRAKT.md —
  prihlásenie vlastným heslom aj spustením z NEX Managera, moje konto, používatelia, relácie, systémové nastavenia,
  agenti, aktualizácie, Ako začať a rozloženie obrazovky; vlastné tabuľky `kit_` a migrácie (DEV-252).
- `[nové]` **Relácia v databáze** pre oba spôsoby prihlásenia: cookie, ku ktorej sa JavaScript nedostane; odhlásenie
  po nečinnosti a najneskôr po najdlhšej dobe (systémové nastavenia v kategórii Prihlásenie); zrušená relácia
  prestane platiť hneď; požiadavka z cudzej stránky je odmietnutá (DEV-252).
- `[API]` **Rám sám zistí, kto je prihlásený** (`TemplateApp` bez `user` a `onLogout`): ukáže prihlásenie, vetu
  o NEX Manageri, povinnú zmenu hesla alebo výpadok servera; odhlásenie robí rám. Klient (`client`) je voliteľný
  (DEV-252).
- `[nové]` **Manifest je súbor `app.manifest.json`**, ktorý čítajú frontend (`defineApp(data, { counts })`)
  aj server (`load_manifest`); spoločné pravidlá majú spoločné skúšobné prípady (DEV-252).
- `[nové]` Zmluva doplnila prihlásenie, odhlásenie a spustenie z NEX Managera a pravidlá relácie; pripnutý
  nex-shared v0.28.0 (Relácie bez stĺpca „tv“ a s vetou, čo znamená zrušenie) (DEV-252).

## v0.1.0
- `[nové]` **Manifest aplikácie** (`defineApp`): šablóna, názov, iniciály, spôsob prihlásenia, AI a roly agentov,
  voliteľné moduly, vlastné položky ľavého panela, kategórie systémových nastavení. Zlá hodnota zastaví štart s vetou,
  čo je zle (DEV-251).
- `[nové]` **Šablóna „NSV štandard“** z kokpitu: ľavý panel, horná lišta, Ako začať, Aktualizácie, Nastavenia
  (`TemplateApp`); šírka a zbalenie ľavého panela pamätané pre každého na serveri; svetlá/tmavá téma pre každého;
  stránka, ktorá spadne, to povie a rám ostane (DEV-251).
- `[nové]` **Štandardné rozhranie servera** (`createStandardApi`, `STANDARD_ENDPOINTS`, KONTRAKT.md): cesty, kedy
  ich aplikácia má, roly a oprávnenia (DEV-251).
- `[nové]` **Spoločný štýl rámu** (`nex-app-kit/frame.css`): písmo kokpitu (13/15 px, hrúbka 450) a výška stránky.
