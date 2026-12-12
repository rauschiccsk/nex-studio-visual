---
name: sablona-aplikacie
description: Projekt na šablóne aplikácie (nex-app-kit) — kam pridať obrazovku, položku menu, nastavenie, cestu servera, tabuľku, rolu agenta, krok Sprievodcu a odpovede náhľadu bez zmeny rámu. Použi pri každej obrazovke či funkcii takého projektu.
---

# Šablóna aplikácie — pridávam len svoje

Rám (ľavý panel, prihlásenie, Ako začať či Ako urobiť so Sprievodcom, Aktualizácie, Nastavenia, štandardné rozhranie servera, tabuľky `kit_*`)
je z balíka nex-app-kit. Aplikácia ho **používa**, nemení. Čo sa smie meniť, je len v krokoch nižšie; všetko ostatné
vo `frontend/src/App.tsx`, `frontend/src/main.tsx`, `frontend/src/preview/`, `backend/app/kit.py`, `backend/app/main.py`
a `docker-compose.yml` ostáva v tvare z kostry.

## Obrazovka a jej položka v ľavom paneli
1. Stránka `frontend/src/pages/AreasPage.tsx` z `nex-shared` (`<Page title subtitle actions>`, `DataTable`).
2. Cesta vnútri `<TemplateApp>` v `frontend/src/App.tsx`:
   `<TemplateApp manifest={manifest} …><Route path="/areas" element={<AreasPage />} /></TemplateApp>`
3. Položka v `frontend/app.manifest.json`: `"nav": [{ "label": "Oblasti", "path": "/areas", "icon": "🗂️" }]` —
   názov do 22 znakov, `adminOnly: true` pre obrazovku len pre správcu. Cesty `/`, `/getting-started`, `/updates`,
   `/settings` patria šablóne. Zlý manifest zastaví štart a každú chybu povie vetou — oprav všetky naraz.
4. Počet pri položke: `defineApp(data, { counts: { "/areas": useAreaCount } })` vo `frontend/src/app.ts`.
   Kto položku vidí: `visible: { "/statutory": useIsStatutory }` — ukáže sa, len keď háčik povie áno. `"/"` je Prehľad
   (nex-app-kit od v0.12.0): kto ho nevidí, nemá ho v ľavom paneli a začína na prvej položke, ktorú vidí. Údaje
   skrytej obrazovky chráni aj tak server.
5. Stránka volá server klientom z `nex-shared`:
   `createApiClient({ baseUrl: "", apiPrefix: "/api/v1", getToken: () => null })` — relácia je cookie, ide sama.
6. Obrazovka dostane krok Sprievodcu (sekcia nižšie) — aspoň jeden, a každá jej dôležitá akcia svoj.
7. Úprava a mazanie v riadku tabuľky (štandard ICC, DEV-641; `nex-shared` od v0.46.0, `nex-app-kit` od v0.29.0) —
   ceruzka a kôš ako v Používateľoch, ostatné akcie riadku krátky text:
   ```tsx
   import { RowDeleteButton, RowEditButton } from "nex-shared";

   <RowEditButton onClick={() => onEdit(area)} />
   <RowDeleteButton disabled={!!why} title={why} onClick={() => onDelete(area)} />
   ```
   Popis „Upraviť“ / „Vymazať“ dávajú tlačidlá samy v jazyku aplikácie; `label` ho spresní („Vymazať modul“).
   Textový odkaz „Upraviť“ či „Vymazať“ ani vlastnú ikonu nekresli — Audítor ho vráti.
   (NEX Manager 1.9.0, 05.12.2026, Moduly s textovými odkazmi — Manažér: „úpravy a mazanie vždy dávame ako malé
   ikony. Chcem mať jednotný dizajn, preto všade chcem mať rovnako“.)

## Krok Sprievodcu (nex-app-kit od 0.24.0)
Sprievodca vedie človeka k cieľu len cez kroky katalógu vo `frontend/src/guide.ts`; kliká vždy človek. Kroky vychádzajú
z časti „Ciele používateľov“ Špecifikácie.
1. Krok do katalógu — texty sú kľúče textov aplikácie (`src/locales`), `id` malé písmená, číslice, bodky:
   ```ts
   import type { GuideCatalog } from "nex-app-kit";
   import { api } from "./api";

   export const guide: GuideCatalog = {
     steps: [
       {
         id: "area.create",
         title: "guide.area.create.title",    // „Založiť oblasť“
         hint: "guide.area.create.hint",      // jedna veta: „Kliknite Nová oblasť, zadajte názov a uložte.“
         screen: "guide.area.create.screen",  // „Oblasti“
         path: () => "/areas",
         isDone: async () => (await api.areas()).length > 0,
       },
       {
         id: "area.upload",
         title: "guide.area.upload.title",
         hint: "guide.area.upload.hint",
         screen: "guide.area.upload.screen",
         subject: "area",                     // krok na jednom objekte — Sprievodca vyberie ktorom
         requires: ["area.create"],
         path: (id) => `/areas/${id}`,
         isAvailable: async (id) => Boolean(id),
         isDone: async (id) => (await api.areaFiles(id!)).length > 0,
       },
     ],
     subjects: { area: { list: async () => (await api.areas()).map((a) => ({ id: a.id, label: a.name })) } },
   };
   ```
2. Tlačidlo kroku na obrazovke: `<Button {...guideTarget("area.create")}>` (`guideTarget` z `nex-app-kit`); iný prvok
   než `id` kroku menuje `target: "<data-guide>"`.
3. `path` píš priamo ako text (`() => "/areas"`, `` (id) => `/areas/${id}` ``) — kontrola ho inak nevidí. `isDone`
   a `isAvailable` sa pýtajú rozhrania aplikácie (nie stavu obrazovky) a odpovedajú do 5 s.
   Meno kroku píš doslovne — `id: "area.create"` v objekte kroku, alebo prvým argumentom pomocnej funkcie
   `step("area.create", { … })`; meno skladané za behu (`` step(`${kind}.open`, …) ``) kontrola neprečíta (DEV-545).
4. Sprievodcu volí založenie projektu: kľúč `guide` v `frontend/app.manifest.json` nepíšeš ani nemeníš.

**Kontrola katalógu (pred Overením, keď aplikácia Sprievodcu má)** — každý problém jednou vetou, oprav všetky naraz:
`frontend/src/guide.ts` je a vydáva `guide`; `app.ts` ho dáva v `defineApp`; katalóg má aspoň jeden krok a žiadne `id`
dvakrát; každý krok má tlačidlo s `guideTarget` (alebo `data-guide`) vo `frontend/src` a adresu ako text; žiadne
tlačidlo neukazuje na krok, ktorý katalóg nemá; každá obrazovka z ľavého panela (`nav`) má krok, ktorého adresa je
ona alebo pod ňou.

## Vlastné nastavenie (Nastavenia → Systém)
1. `backend/app/kit.py`: `SETTINGS = [SettingDefinition(key="search_limit", default="20", value_type="int",
   label="Počet výsledkov", description="Koľko výsledkov ukáže hľadanie.", min=1, max=100)]`.
2. Kategória v manifeste: `"settings": { "categories": [{ "id": "search", "label": "Hľadanie", "description": "…",
   "prefixes": ["search_"] }] }`.
3. Čítanie: `kit.settings.get_int("search_limit")` (aj `get_str`, `get_float`, `get_bool`) — hodnotu natvrdo nepíš.

## Cesta servera a tabuľka
1. Router v `backend/app/routes/areas.py`; prihlásený `user = Depends(kit.current_user)`, len správca
   `Depends(kit.require_admin)`. Zapojenie v `backend/app/main.py`: `app.include_router(areas.router, prefix="/api/v1")`.
2. Model v `backend/app/models.py` na `app.db.Base`; človeka odkazuješ `ForeignKey("kit_users.id")`.
3. Migrácia: nový súbor v `backend/alembic/versions/` (`revision`, `down_revision` = predchádzajúca migrácia
   aplikácie, prvá má `None`). Tabuľky šablóny sa migrujú samy pred tvojimi a majú vlastný záznam verzie
   (`kit_alembic_version`) — `alembic/env.py` nemeň.
4. Skúšky v `backend/tests/` na Postgrese — `conftest.py` postaví schému cez `alembic upgrade head` do
   `TEST_DATABASE_URL`; ako ich spustiť, hovorí zručnosť `backend-tests`.

## Farba textu podľa úlohy (štandard ICC, DEV-642; `nex-shared` od v0.47.0, `nex-app-kit` od v0.30.0)
Text sa farbí podľa toho, čo je. V téme Šedé vyzerá ako doteraz, v témach Tlmené a Ostré má každý druh vlastnú farbu:

| trieda | text |
|---|---|
| `text-role-name` | názov — zákazník, projekt, osoba |
| `text-role-version` | verzia |
| `text-role-time` | dátum a čas |
| `text-role-code` | cesta, identifikátor, kód |
| `text-role-number` | počet, suma |
| `text-role-heading` | nadpis stĺpca (`DataTable` ho dáva sám) |
| `text-role-link` | odkaz a akcia v texte |

```tsx
<td className="text-role-name">{customer.name}</td>
<td className="font-mono text-role-version">{row.version}</td>
<td className="text-role-time">{formatDateTime(row.deployed_at)}</td>
```
Stav (hotovo, chyba, varovanie, beží) ostáva pármi `--color-state-*`, bežný text `--color-text-*`. Tému si osoba vyberá
v hornej lište vedľa prepínača režimu a v Nastavenia → Moje konto — rám to robí sám; vlastný výber témy ani farby
nestavaj. Manažér 06.12.2026: „v našich aplikáciach toršku živšie farby, dajú totiž prehľadnešiu obrazzovku“. Audítor
text týchto druhov sfarbený sivou alebo vlastnou farbou vráti.

## Veľké sťahovanie v obraze servera (DEV-646)
Model, dátový balík či knižnica v pevnej verzii (PyTorch) sa nemenia so zoznamom závislostí aplikácie. V
`backend/Dockerfile` preto stoja každé vo vlastnom kroku PRED `COPY pyproject.toml` — zmena závislostí ich potom znova
nesťahuje a stavba vezme hotový krok z pamäte stavby:
```dockerfile
# Pinned and unchanged by the app's dependency list — kept in the build cache across versions.
RUN pip install --index-url https://download.pytorch.org/whl/cpu "torch==2.15.0"
COPY model/ /opt/model-fetch/
RUN pip install "<knižnica, ktorou sa model sťahuje>==<pevná verzia>" \
    && python /opt/model-fetch/fetch_model.py /opt/models/<model> && rm -rf /opt/model-fetch
# The app's own dependencies — a change here rebuilds only this step and the ones after it.
COPY pyproject.toml ./
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']))" \
      > /tmp/requirements.txt && pip install -r /tmp/requirements.txt && rm /tmp/requirements.txt
```
Sťahovanie modelu tak potrebuje len knižnicu, ktorú si nainštaluje sám, nie závislosti aplikácie. Orthodox Hermenia
2.1.0, 06.12.2026: verzia zmenila len `pyproject.toml`, a keďže model (2,29 GB) aj PyTorch (1,6 GB) stáli za ním,
stavba ich sťahovala znova a ostré nasadenie na pomalej linke prekročilo strop 45 minút. Audítor poradie kontroluje.

## Práca na pozadí (nex-app-kit od 0.27.0; DEV-630)
Práca, ktorá beží dlhšie ako pár sekúnd, sa ukazuje prvkom kitu — vlastný ukazovateľ priebehu nestavaj.
1. Úloha na pozadí priebežne zapisuje, koľko má hotové a z koľkých (napr. `progress_done` / `progress_total` riadku
   úlohy), len čo vie, koľko jej toho čaká; pri AI aj čo minula.
2. Server vráti prácu pri veci, na ktorej beží, v tvare `nex_app_kit.BackgroundWork`:
   `BackgroundWork(kind="import", state="running", done=95, total=250, started_at=job.started_at)` — stav `queued`,
   `running`, `paused`, `failed` (s `error_code`) alebo `done`; žiadna práca = `null`.
3. Obrazovka, kde človek prácu spustil, aj Prehľad:
   `useRefreshWhileWorking([item.work], reload)` a
   `<BackgroundWork label={t("app.import.work")} work={item.work} spent={…} reason={…} next={…} actions={…} />`.
   Tlačidlo, ktoré prácu spúšťa, sa počas behu neponúka.
4. Náhľad Vizuálu ukáže prácu aj v stave `running` (odpoveď MSW s `state: "running"`, `done`, `total`,
   `started_at`), aby ju Manažér posúdil skôr, než sa programuje.
5. Skúška: obrazovka počas behu povie, že práca beží a koľko je hotové; po skončení ďalší krok.

## Agent aplikácie (len aplikácia s AI)
Roly v manifeste: `"ai": { "roles": [{ "id": "assistant", "label": "Asistent" }] }` — každá dostane model a úsilie
v Nastavenia → Agenti. Server ich číta `kit.agent_choice("assistant")`; model natvrdo nepíš.

**Otázka do AI len cez `kit.ask` (nex-app-kit od 0.36.0; DEV-707, DEV-713).** Parametre ako `claude.ask` (rodina z
`kit.agent_choice`, `system`, `schema`, čas). Pred odoslaním nahradí chránené údaje značkami (`[OSOBA-0012]`) a odpoveď
vráti s hodnotami; tabuľka značiek ostáva v databáze aplikácie.
1. Stĺpce s menami ľudí, firiem a adresami vymenuj v manifeste:
   `"protected": [{ "table": "suppliers", "column": "name", "kind": "company" }]` (druhy `person`, `company`,
   `address`, `email`, `phone`, `iban`, `birth_number`, `ico`, `dic`, `ic_dph`). Hodnoty, ktoré stĺpcom nie sú, daj
   pri volaní: `kit.ask(..., known={"person": mena})`. Rodné číslo, IBAN, e-mail, telefón, IČO, DIČ a heslá šablóna
   pozná sama.
2. Strážca zastaví otázku s údajom, ktorý ostal (`ClaudeFailure` s kódom `protected_data_left`) — obrazovka povie jeho
   vetu (`failure.sentence(jazyk)`), nikdy ticho.
3. Bez ochrany len s pravdivým dôvodom v kóde: `kit.ask(..., unprotected="obraz faktúry sa zameniť nedá")`; obrázok
   inak nejde. `nex_app_kit.claude.ask` priamo, `claude -p` ani vlastné volanie nepíš — Audítor to hodnotí FAIL.
4. Vlastná kontrola údajov (pred uložením, prehľad): `nex_app_kit.protected.kinds(text, known)` — druhy a počty.

## Náhľad Vizuálu
`frontend/src/preview/handlers.ts`: `export const handlers = [...previewHandlers({ manifest }), ...vlastné]` — rám
(prihlásenie, Nastavenia, Aktualizácie, Ako začať) odpovedá sám. Doplníš len vlastné cesty, napr.
`http.get("*/api/v1/areas", () => HttpResponse.json([{ id: 1, name: "Stavebné povolenia" }]))`.

## Aktualizácie
Poznámky verzie píšeš do `docs/specs/versions/v<číslo>/RELEASE_NOTES.md` a stránka Aktualizácie ich ukáže sama.
**Dátum vydania v `docs/specs/versions/release-dates.json` zapisuje NEX Studio Visual** — deň každej verzie projektu, ktorú má
zaznamenanú ako overenú alebo hotovú (deň, keď to bola prvý raz), aj starších a aj po prevode. Súbor nepíš ani
neopravuj; čo v ňom NEX Studio Visual nájde inak, prepíše.

## Prevod existujúceho projektu (položka Prípravy „Prechod na šablónu aplikácie“)
NEX Studio Visual pri prevode zapísalo manifest a nex-app-kit na obe strany; obrazovky, cesty a tabuľky projektu ostali vo vlastnom
ráme. Verzia ich presunie — kroky vyššie platia aj tu, navyše:
1. Frontend: `frontend/src/app.ts` s `defineApp(data)` z manifestu; `App.tsx` vykreslí `<TemplateApp>` (`overview` =
   úvodná obrazovka projektu) a obrazovky projektu ako `<Route>` vnútri; položky jeho menu prejdú do `nav`.
   `src/index.css` importuje `nex-app-kit/frame.css` (vzor: `@import "tailwindcss"; @import "nex-shared/tokens.css";
   @import "nex-app-kit/frame.css";`). Vlastný `AppShell`, `Sidebar`, `Header`, prihlásenie, stránky Aktualizácií
   a Nastavení aj ich cesty zmaž; v `preview/handlers.ts` zmaž odpovede pre prihlásenie a rám.
2. Server: `backend/app/kit.py` s `AppKit(...)` (manifest `load_manifest`, pri spustení z NEX Managera
   `ManagerLink.from_env()`), v `main.py` `kit.install(app)`; vlastné cesty `/launch`, `/session`, `/auth/*`,
   `/release-notes`, `/getting-started`, používateľov, relácií a nastavení zmaž, prihláseného dáva `kit.current_user`.
3. Databáza: `alembic/env.py` volá najprv `upgrade_database(connection)` z `nex_app_kit`, potom migrácie aplikácie.
   Novou migráciou zmaž vlastné tabuľky relácií, spúšťacích lístkov, správcov a nastavení; stĺpce, ktoré ukazujú na
   človeka, prepni na `kit_users.id`. Projekt bez nasadenej inštalácie nemá ostré údaje — nič sa neprenáša.
4. Obraz servera, obraz skúšok, ktorý púšťa CI (`Dockerfile.test`, služba `test` v compose), a compose dostanú manifest
   a `docs` ako v kostre (`COPY --from=frontend app.manifest.json`, `APP_MANIFEST_PATH`, `APP_DOCS_DIR`) — bez manifestu
   šablóna nenaštartuje a skúšky v CI padnú, hoci v repozitári prejdú. `.env.example` nesie, čo šablóna číta
   (`# @public-url` `PUBLIC_URL`, `ADMIN_INITIAL_PASSWORD` alebo premenné `MANAGER_*`).
Hotové je, keď kontrola rámu pred Overením nič nenájde (nižšie).

## Kontrola rámu (pred Overením)
NEX Studio Visual ju spustí pred Overením a každý problém povie jednou vetou — oprav všetky naraz. Pýta sa len na toto:
1. `frontend/app.manifest.json` je platný JSON a jeho `template` je šablóna projektu.
2. Niektorý súbor vo `frontend/src` importuje `TemplateApp` z `nex-app-kit` a vykreslí `<TemplateApp`.
3. Komponenty rámu z nex-shared: `AgentsPanel`, `AppShell`, `Header`, `LoginForm`, `MyAccountPanel`, `NavItem`,
   `ReleaseNotes`, `SessionsPanel`, `SettingsShell`, `Sidebar`, `SystemSettingsPanel`, `UsersPanel` — nijaký súbor vo
   `frontend/src` ich neimportuje (`import type` neprekáža).
4. Stránky rámu: `/`, `/login`, `/getting-started`, `/updates`, `/settings` — nemajú vlastnú `<Route path>`, pri
   `/settings` ani stránka pod ňou. Iné cesty (`/admin`, `/admin/settings`) sú tvoje.
5. Niektorý súbor v `backend/app` volá `AppKit(…)` menom (`from nex_app_kit import AppKit`) a niektorý `….install(app)`.
   Kde — na úrovni modulu alebo vo funkcii, napríklad `build_kit` — je jedno.
6. Úseky ciest servera šablóny: `agent-settings`, `auth`, `getting-started`, `launch`, `release-notes`, `session`,
   `sessions`, `system-settings`, `user-layout`, `users` — žiadny vlastný dekorátor cesty ani `prefix` v `APIRouter`
   či `include_router` nezačína pod `/api/v1` takým úsekom.

## Jazyky (aplikácia hovorí inak než len po slovensky)
Platí, keď pravidlá agenta majú časť „Aplikácia hovorí jazykmi projektu“ — jazyky určil Manažér v NEX Studio Visual. Rám šablóny
ich pozná od nex-app-kit 0.14.1 (staršiu šablónu povýši Manažér v nastaveniach projektu, ty nie).
1. Manifest `frontend/app.manifest.json`: `"languages": ["hu", "sk"]` — presne jazyky projektu, hlavný prvý.
2. Katalóg pre každý jazyk vo `frontend/src/locales/`. Hlavný (napr. `hu.ts`) je zdroj kľúčov:
   ```ts
   import type { Message } from "nex-shared";

   export const hu = {
     "app.nav.areas": "Területek",
     "app.areas.count": { one: "{count} terület", other: "{count} terület" },
   } satisfies Record<string, Message>;

   export type AppMessageKey = keyof typeof hu;
   ```
   Každý ďalší (napr. `sk.ts`) má tie isté kľúče — chýbajúci preklad sa ani nezostaví:
   ```ts
   import type { Message } from "nex-shared";

   import type { AppMessageKey } from "./hu";

   export const sk: Record<AppMessageKey, Message> = {
     "app.nav.areas": "Oblasti",
     "app.areas.count": { one: "{count} oblasť", few: "{count} oblasti", other: "{count} oblastí" },
   };
   ```
3. `frontend/src/locales/index.ts` spojí všetky jazyky: `export const messages: AppMessages = { hu, sk };`
   a `frontend/src/app.ts` ich dá rámu: `defineApp(data, { messages })`.
4. Obrazovka: `const t = useKitT();` z `nex-app-kit`, potom `t("app.areas.title")`, `t("app.areas.count", { count })`
   — tvar množného čísla vyberie hodnota `count`; `label` položky v manifeste je kľúč (`"label": "app.nav.areas"`).
   Dátum a čas `formatDateTime` z `nex-shared`.
5. Stráž `frontend/src/test/texts.test.ts` (zo šablóny) a `npm run check:texts` vypíšu každý text napísaný v kóde
   — súbor, riadok a text. Projekt bez nich (starší ako kostra 0.14.1) ich dostane v tvare z kostry šablóny.
6. Projekt, ktorý jazyky práve dostal: kroky 1–4 a každý text obrazoviek presunieš z kódu do katalógov — kľúč
   `app.<obrazovka>.<význam>`, preklady do všetkých katalógov naraz.
7. Hlášky servera aplikácie (nex-app-kit od 0.16.0): katalóg pre každý jazyk v `backend/app/locales/<jazyk>.json`, kľúče
   `app.server.<význam>`, hlavný jazyk je zdroj kľúčov, hodnoty v `{…}` rovnaké vo všetkých jazykoch:
   ```json
   {"app.server.areaTaken": "Oblasť „{name}“ už existuje."}
   ```
   `backend/app/kit.py` ich dá šablóne (`server_messages=load_server_messages(…)` — kostra to má) a odmietnutie je
   `raise KitError(409, "APP-AREA-TAKEN", "app.server.areaTaken", params={"name": name})`. Vlastnú výnimku aplikácia
   povie `tr(request_language(request), kľúč, hodnoty)` (oboje z `nex_app_kit`). Katalóg, ktorý nesedí s hlavným,
   aplikáciu nespustí — veta pri štarte povie, čo chýba. Projekt bez priečinka `backend/app/locales` (starší než kostra
   0.16.0) ho dostane v tvare kostry.
8. Poznámky k vydaniu a Ako začať (od 0.16.0): hlavný jazyk v `RELEASE_NOTES.md` a `docs/AKO_ZACAT.md`, každý ďalší vedľa
   nich — `RELEASE_NOTES.hu.md`, `docs/AKO_ZACAT.en.md`. Kde preklad chýba, človek dostane hlavný súbor.
9. Jazyk človeka mení človek v Moje konto a správca v Používateľoch; jazyk stránky (`lang`) nastavuje rám — od 0.16.0
   na to aplikácia nič vlastné nestavia.

NEX Studio Visual pri Overení zmeria: jazyky manifestu = jazyky projektu, katalóg pre každý jazyk, žiadnemu katalógu nechýba kľúč
hlavného a nemá kľúč navyše, žiadny text v kóde, nex-app-kit aspoň 0.14.1. Každý nález povie vetou — oprav všetky naraz.

## Komu inštalácia slúži
Rám (nex-app-kit od v0.13.0) sám ukáže meno zákazníka a prostredie, ktoré NEX Studio Visual zapíše pri nasadení
(`NEX_CUSTOMER_NAME`, `NEX_ENVIRONMENT`): názov okna, ľavý panel, kartu prihlásenia a pás UAT. Do aplikácie meno
zákazníka ani UAT nepíšem a nič z toho nedeklarujem v `docker-compose.yml` ani `.env.example`.

## Čo nerobím
Vlastný `Sidebar`/`AppShell`, prihlásenie, stránku Aktualizácií či Nastavení, cesty `/auth/*`, `/launch`, `/session`,
`/installation`, `/users`, `/sessions`, tabuľku používateľov, kópiu súborov nex-app-kit ani úpravu v `node_modules`. Chýba niečo v ráme?
Napíš to Manažérovi (`kind=question`) — nová schopnosť rámu je nová verzia nex-app-kit, nie úprava v projekte.
