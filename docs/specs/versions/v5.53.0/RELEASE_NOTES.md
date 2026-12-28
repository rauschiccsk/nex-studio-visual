# v5.53.0

**Karta inštalácie povie, v čom sa inštalácia líši od svojej verzie, a ponúkne prevziať jej nastavenie.** Od verzie
5.52.0 opätovné nasadenie prevezme, čo nová verzia zmenila v službe, ktorú inštalácia ponecháva. Inštalácia povýšená
skôr však mohla ostať so starým tvarom služby pod novým číslom verzie — NEX Archive v UAT spúšťala krok, ktorý
pripravuje priečinok archívu, príkazom predchádzajúcej verzie — a žiadne ďalšie nasadenie to neopraví, lebo projekt sa
medzi verziou inštalácie a nasadzovanou verziou nezmenil. Teraz karta inštalácie na stránke UAT aj PROD porovná
inštaláciu s tým, ako NEX Studio Visual zapisuje verziu, na ktorej beží, a ukáže pri každej službe, čo má inak:
spúšťací príkaz, premenné — len menom, nikdy hodnotou — a pripojené priečinky. Tlačidlo „Prevziať nastavenie verzie…“
otvorí náhľad toho, čo sa v inštalácii zmení, a po „Prevziať a reštartovať“ to zapíše tým istým kódom ako opätovné
nasadenie a inštaláciu reštartuje; na PROD náhľad povie, že ostrá aplikácia bude chvíľu nedostupná. Prevzatie je
nasadenie verzie, na ktorej inštalácia beží, takže platia všetky jeho brány — v PROD aj akceptácia v UAT — a záznam
nasadenia povie, čo sa prevzalo. Premenná, ktorú inštalácia drží vo svojom súbore `.env`, ostane odkazom na vlastnú
hodnotu, dáta ani prihlasovacie údaje sa nemenia. Keď sa inštalácia od náhľadu zmenila, nič sa neprevezme. Ručne
písanú inštaláciu karta neporovnáva a verzia, ktorej značka v gite chýba, sa povie jednou vetou.

**Odpoveď Deda dostane agent aj v ďalšom rozhovore o tom istom projekte.** Doteraz išla odpoveď Deda agentovi len
v rozhovore, kde sa agent pýtal. Keď Manažér ďalej pokračoval v novom rozhovore o projekte, odpoveď v tom pôvodnom
čakala na ťah, ktorý už neprišiel: Poradca sa pri jednom projekte na tú istú vec pýtal Deda znova o štyri hodiny
neskôr. Teraz odpoveď, ktorú agent ešte nedostal, otvorí jeho ďalší ťah v ktoromkoľvek rozhovore toho istého Manažéra
o tom istom projekte — raz, nie v každom rozhovore. Rozhovor iného Manažéra ani iného projektu ju nedostane. V novom
rozhovore je pri odpovedi vidieť krok „Pokračujem s odpoveďou Deda — z rozhovoru „…““, takže Manažér vie, odkiaľ
odpoveď prišla.

**Kontrola na GitHube, ktorú zastavil jej vlastný časový limit, je neúspech, nie zrušený beh.** GitHub hlási beh,
ktorý prekročil časový limit svojho postupu, ako „zrušený“ — rovnako ako beh, ktorý niekto zrušil rukou — a NEX
Studio Visual zrušený beh nerátal. Pri jednom projekte tak skúška pred vydaním bežala celých 150 minút svojho limitu,
nedobehla, a kontrola po Programovaní napriek tomu ohlásila, že kontroly na GitHube prešli. Auditor potom tú istú
skúšku spustil vo Verifikácii u seba, takmer dve hodiny na ňu čakal a jeho vlastný limit ho zastavil bez verdiktu.
Teraz sa pri zrušenom behu NEX Studio Visual pozrie, či niektorá jeho úloha bežala celý svoj limit zo súboru postupu;
ak áno, beh je neúspešný a veta povie, ktorý postup zastavil časový limit a aký. Kontrola po Programovaní tak vráti
prácu Staviteľovi, aby skúšku zmestil do jej času. Beh zrušený skôr — rukou alebo novším odoslaním — ostáva, ako bol.
Rovnako to čítajú prehľad stavby, Poradca aj „Spustiť kontroly znova“.

**Keď technický tím stavbu uvoľní, pruh to povie presne.** Pruh nad stavbou doteraz po uvoľnení tvrdil, že tím
chybu opravil, aj keď stavbu len uvoľnil a dôvod bol inde. Teraz hovorí „Technický tím stavbu uvoľnil — stavba môže
pokračovať“, pod tým, že Staviteľ po stlačení „Pokračovať“ nadviaže tam, kde prestal, a dôvod je označený ako
„Dôvod uvoľnenia“. Rovnako to hovorí aj ďalší krok stavby.

**Rozhovor vo fáze Vizuál povie, keď živý náhľad nebeží.** Keď náhľad zlyhal, bol zastavený alebo chýbal, rozhovor
doteraz hlásil, že náhľad sa ešte pripravuje, a Manažér čakal na niečo, čo samo nepríde. Teraz povie, že živý náhľad
teraz nebeží a že ho Manažér spustí znova v pruhu „Živý náhľad“; odkaz a zoznam toho, čo v náhľade skontrolovať, sa
ukážu, až keď náhľad naozaj beží.

**Odkaz na Vizuál pred zmenou povie „pripravený“, len keď náhľad naozaj odpovedá.** Pri oznámení odkazu na Vizuál
mimo prvého návrhu sa doteraz nekontrolovalo, či náhľad beží. Teraz sa NEX Studio Visual pred oznámením náhľadu
spýta, v akom stave náhľad je, a povie to rovnako ako pri prvom návrhu: „Vizuál je pripravený“ len nad náhľadom,
ktorý odpovedá; inak že sa ešte pripravoval, hlásil chybu alebo nebežal — s tlačidlom, ktorým ho Manažér spustí
znova — alebo že sa jeho stav nepodarilo zistiť.

**Súbory, ktoré majú dve mená v tom istom projekte, sa pri príprave ťahu odovzdajú bez poplachu.** Pred ťahom
v izolovanom prostredí NEX Studio Visual odovzdá súbory projektu používateľovi izolovaného prostredia a súbor
s viacerými menami na disku odmietne, lebo druhé meno môže viesť na súbor mimo projektu. Lenže niektoré balíky
(napríklad esbuild) inštalujú ten istý program pod dvoma menami priamo v projekte, a tak každý ťah zapísal chybu do
záznamu — za desať dní 565 riadkov, medzi ktorými by sa skutočný prípad stratil. Teraz sa odmietne a nahlási len
súbor, ktorého niektoré meno leží mimo projektu; súbor so všetkými menami v projekte sa odovzdá ako každý iný.
