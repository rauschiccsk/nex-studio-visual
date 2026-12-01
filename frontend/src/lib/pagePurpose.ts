// DEV-562, DEV-563 — what each function of the cockpit is for, in one sentence, kept in one place: the left menu says it
// when the mouse rests on an item, the top bar beside the page's name. Director 30.11.2026: „Chcem, aby z prvého pohľadu
// bola jasná na čo vlastne môže slúžiť daná funkcia.“ (placement: „Súhlasím“).

export const PURPOSE = {
  overview: "Čo sa deje vo všetkých projektoch a čo čaká na teba.",
  gettingStarted: "Krátky návod, ako s NEX Studio Visual pracovať od prvého kroku.",
  notes: "Tvoje rýchle poznámky, kým ich neroztriedíš.",
  installations: "Všetky inštalácie aplikácií u zákazníkov — skúšobné aj ostré na jednom mieste.",
  guide: "Prevedie ťa krok za krokom od prvého nápadu až po ostrú prevádzku — nový projekt alebo úprava existujúceho.",
  designer: "Navrhne s tebou nový projekt alebo zmenu existujúceho projektu a napíše zadanie.",
  projects: "Zoznam projektov — vyber, na ktorom chceš pracovať.",
  newProject: "Založenie nového projektu — meno, typ a zákazník.",
  versions: "Verzie vybraného projektu — ktorá sa stavia, ktorá je hotová a nasadená.",
  planeTickets: "Tikety vybraného projektu v Plane — čo treba urobiť a v ktorej verzii.",
  controlCenter: "Stavba verzie — rozhovor Staviteľa a Poradcu, tvoje rozhodnutia a schválenia.",
  advisor: "Spýtaj sa Poradcu na čokoľvek o vybranom projekte — poradí, nič nemení.",
  documents: "Dokumenty vybranej verzie — špecifikácia, návrh a ďalšie.",
  repository: "Zdrojový kód vybraného projektu — vetvy a behy kontrol na GitHube.",
  nsCode: "Kód vybraného projektu v editore priamo v prehliadači.",
  customers: "Zákazníci vybraného projektu a ich nastavenia.",
  uat: "Skúšobné prostredie zákazníka — nasadenie verzie na skúšku a jej akceptácia.",
  prod: "Ostrá prevádzka u zákazníka — nasadenie akceptovanej verzie.",
  costs: "Koľko stála práca na vybranom projekte — agenti aj ľudia.",
  billing: "Fakturácia vybraného projektu podľa dodaného kódu.",
  knowledge: "Znalostná báza ICC — štandardy, postupy a dokumentácia projektov.",
  credentials: "Prístupové údaje projektov, bezpečne uložené.",
  updates: "Čo je nové v NEX Studio Visual.",
  settings: "Nastavenia NEX Studio Visual, agentov a kont.",
} as const;

type PurposeKey = keyof typeof PURPOSE;

/** The pages the router serves by their own address. */
const BY_PATH: Record<string, PurposeKey> = {
  "/": "overview",
  "/getting-started": "gettingStarted",
  "/notes": "notes",
  "/instalacie": "installations",
  "/sprievodca": "guide",
  "/projektant": "designer",
  "/projects": "projects",
  "/projects/new": "newProject",
  "/riadiace-centrum": "controlCenter",
  "/poradca": "advisor",
  "/specifikacia": "documents",
  "/repozitar": "repository",
  "/ns-code": "nsCode",
  "/zakaznici": "customers",
  "/uat": "uat",
  "/prod": "prod",
  "/kb": "knowledge",
  "/credentials": "credentials",
  "/updates": "updates",
  "/settings": "settings",
};

/** The sentence of the page at ``pathname`` — ``null`` for a page that is not a function of its own (the login). */
export function purposeFor(pathname: string): string | null {
  const exact = BY_PATH[pathname];
  if (exact) return PURPOSE[exact];
  if (pathname.startsWith("/projektant/")) return PURPOSE.designer;
  if (pathname.startsWith("/projects/")) {
    if (pathname.endsWith("/plane-tikety")) return PURPOSE.planeTickets;
    if (pathname.endsWith("/metrics")) return PURPOSE.costs;
    if (pathname.endsWith("/billing")) return PURPOSE.billing;
    return PURPOSE.versions;
  }
  return null;
}
