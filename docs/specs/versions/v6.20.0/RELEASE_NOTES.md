# v6.20.0

**Tester UAT si vráti prístup vlastného konta programom aplikácie.** Keď karta Testerovi vzala prístup, Tester najprv
znova spustí program aplikácie, ktorý na začiatku behu jeho kontá pripravil, a až keď to nepomôže, vracia prístup
správcovským kontom. V Orthodox Register 0.4.0 správca pridal Testera znova do vedenia, no členstvo čakalo na schválenie
vedením, a beh skončil po 39 zo 103 kariet. Program aplikácie urobí konto platným tak, ako ho robí pri nasadení.
(DEV-1390)

**Tester vloží heslo svojho konta aj do formulára, ktorý sám nevyplní.** Prihlásenie na web aplikácie (e-mail vyplní
sám, heslo nový nástroj), prihlásenie náhradným kontom s heslom správcu či iné pole na heslo už nie sú karty, ktoré
Tester nevie urobiť. Heslo nevidí: prehliadač ho vloží len do poľa, ktoré písané skrýva, a z každej ďalšej odpovede ho
skryje. (DEV-1381, DEV-1382, DEV-1383, DEV-1391)

**Tester má telefón s prstom.** Okno konta vie otvoriť ako telefón (390 × 844) s dotykom namiesto myši a ťukať v ňom —
napríklad na „+N“ v mesačnom kalendári či na riadok webu v telefóne. Dotyk už nie je dôvod zapísať kartu ako kartu pre
zariadenie; tou ostáva len skutočná vec mimo prehliadača (iPhone so Safari, tlačiareň, papier). (DEV-1379)

**Tester si vytlačí stiahnutý súbor.** PDF vytlačí, ako je, a dokument (ODT, DOCX, ODS, XLSX) najprv cez LibreOffice,
ako ho tlačí človek. Uvidí písma, ktoré súbor žiada, písma výtlačku a strany ako obrázky, takže kartu o súbore na tlač
(písmo, vzhľad, znaky bez štvorčekov) posúdi sám. Písmo, ktoré na stroji Testera nie je, LibreOffice nahradí podobným;
o písme dokumentu rozhoduje, čo súbor žiada. Papier zo skutočnej tlačiarne zákazníka Tester neuvidí. Tlač beží
v oplotenom prehliadači Testera bez siete. (DEV-1392)

**Karta s chybou NEX Studio Visual povie, v ktorej verzii sa opraví, a zmení sa sama, keď tá verzia beží.** Tiket chyby
dostane pri začatí práce štítok „Verzia: NEX Studio Visual X.Y.Z“, rovnaký, aký majú tikety verzií aplikácií.
NEX Studio Visual si ho každých 10 minút prečíta. Karta na stránke UAT potom hovorí „Oprava vyjde v NEX Studio Visual
X.Y.Z.“ Keď NEX Studio Visual tú verziu spustí, karta má vlastný stav „Opravené v NEX Studio Visual“ s vetou „spusti
Testera znova, kartu už vyskúša“ a štítok sa zmaže, ako pri nasadení aplikácie do PROD. (DEV-1395)

**Dedo sa o chybe NEX Studio Visual dozvie hneď.** Keď sa z karty Testera stane tiket pre Deda, jeho zvonček zazvoní
rovnako ako pri otázke agenta: s číslom tiketu, aplikáciou a verziou. Inštalácia, ktorá chyby posiela dodávateľovi inak,
sa nemení. (DEV-1388)
