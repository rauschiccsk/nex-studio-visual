# v4.44.0

**Čo si v UAT vyskúšal, si NEX Studio Visual pamätá.** Pri každej zmene v paneli „Čo otestovať vo verzii“ ju odškrtneš ako
„Vyskúšané“ a hore vidíš „Otestované 3 z 5“. Pri viacerých zákazníkoch si vyberieš, u koho skúšaš. NEX Studio Visual si to
pamätá na serveri, takže to platí aj na inom počítači. Keď zmena nefunguje, klikneš na „Nefunguje“, napíšeš, čo sa
stalo, a „Pripraviť rýchlu opravu“ ťa prenesie do okna Rýchla oprava s hotovým zadaním. Spustíš ho sám, ako každú
rýchlu opravu. Pri „Akceptovať“ ti NEX Studio Visual povie, koľko je otestované a čo ostalo, a zapíše to k akceptácii.

**Každá úloha má na faktúre svoju kategóriu a každá kategória svoju zľavu.** Pri každej úlohe v Pláne úloh vyberieš,
či je to požiadavka zákazníka, oprava chyby v kóde, ktorý sme už dodali, alebo dar — pozornosť ICC. Nastaviť ju môžeš
aj naraz celej funkcii alebo celku. AI Agent kategóriu navrhne už pri plánovaní a úloha bez nej sa ráta podľa verzie.
Rýchla oprava chyby sa ráta ako oprava, všetko ostatné ako požiadavka. Súpis dodávky teraz rozdelí dodaný kód podľa
toho, ktorá úloha ho napísala. Každý riadok ukáže plnú hodnotu, zľavu a sumu, takže zákazník vidí, čo dostal ako
záručnú opravu alebo ako dar. Predvolené zľavy sú v Nastaveniach: oprava chyby 100 % (záručná oprava), dar 100 %,
požiadavka 0 %. Pre jednu verziu ich zmeníš priamo v súpise a NEX Studio Visual si zapamätá, kto a kedy ich menil. Vydaný súpis
sa už nemení — nové kategórie a zľavy platia až v súpise, ktorý ho nahradí.

**Ľavý panel je hustejší a šírku panelov si nastavíš sám.** Záložky v ľavom paneli sú nižšie a nadpis nad
Nastaveniami nahradila čiara. Logo a pätička sú v jednom riadku, takže na bežnej obrazovke počítača sa celý panel
zmestí bez posúvania a ostane miesto na ďalšie záložky. Prepínač „Pri počítači / Preč“ je zelená bodka alebo mesiac
vedľa tvojho mena. Pravý okraj ľavého panela a ľavý okraj Plánu úloh sa dajú potiahnuť myšou alebo posunúť šípkami.
Dvojklik vráti predvolenú šírku. Šírky aj zbalený ľavý panel si NEX Studio Visual pamätá pri tvojom účte, takže ich máš rovnaké
na každom počítači a každý používateľ má vlastné. Na mobile a tablete sa nemení nič.

**Nová záložka Poznámky — rýchle poznámky, kým ich nevyriešiš.** V ľavom paneli hore je záložka Poznámky. Poznámka je
obyčajný text a jej názvom je prvý riadok. Ukladá sa sama počas písania a pod textom vidíš, kedy sa uložila. Poznámky
vidíš len ty, nikto iný, ani správca, ani agent, ani Poradca. Máš ich na každom počítači aj na mobile. Keď poznámku
medzitým zmeníš na inom zariadení, NEX Studio Visual tvoj text potichu neprepíše: ukáže ti oba a vyberieš, ktorý ostane.
„Vyriešené“ presunie poznámku medzi vyriešené, odkiaľ sa dá vrátiť; natrvalo ju zmažeš len výslovne. „Do Zásobníka“
z nej spraví požiadavku REQ vo vybranom projekte (prvý riadok je názov, zvyšok popis) a poznámka na ňu odkáže.

**Kód každej hotovej úlohy je hneď na GitHube a kontroly na ňom bežia počas celej stavby.** Doteraz NEX Studio Visual odoslalo
hlavnú vetvu projektu na GitHub až po úspešnej Verifikácii. Kontroly na GitHube tak dodávaný kód videli až na konci
a GitHub ukazoval niečo iné ako NEX Studio Visual. Teraz ju NEX Studio Visual odošle po každej hotovej úlohe. Keď sa odoslanie nepodarí,
napíše ti to v rozhovore aj s dôvodom a kód odošle spolu s ďalšou úlohou. Riadok Zostavenie namiesto „zatiaľ nevieme“
povie, že kód na GitHube ešte nie je a koľko commitov čaká na odoslanie. AI Agent hlavnú vetvu sám neodosiela; na
GitHub posiela len bočné vetvy, keď potrebuje dokázať, že skúška vie zlyhať.

**Nová záložka Repozitár — behy kontrol projektu bez otvárania GitHubu.** V ľavom paneli pod Dokumentmi je záložka
Repozitár. Ukáže behy kontrol (CI) vybraného projektu tak ako GitHub: stav slovami (Prešlo, Zlyhalo, Beží, Čaká,
Zrušené), predmet commitu, číslo behu, vetvu, kto ho spustil, kedy a ako dlho bežal. Pri zlyhanom behu vidíš aj krok,
ktorý zlyhal. Pri behoch spustených ručne, kde GitHub píše len „CI“, ukáže predmet commitu, ktorý sa kontroloval.
Číslo úlohy v commite je tlačidlo: otvorí Plán úloh danej verzie, rozbalí úlohu a zvýrazní ju. Commit, ktorý beží
u zákazníka, má značku „na PROD“ alebo „na UAT“ s menom zákazníka a verziou. Behy filtruješ podľa stavu, vetvy
a človeka a môžeš v nich hľadať. Záložka sa obnovuje sama každých 30 sekúnd. NEX Studio Visual sa GitHubu pýta raz za všetkých,
nech je otvorených okien koľkokoľvek. Záložka behy len ukazuje, nespúšťa ani nezastavuje ich.

**Keď zlyhajú kontroly hlavnej vetvy projektu, príde ti to na Telegram — raz.** NEX Studio Visual každú minútu pozrie behy
kontrol na hlavnej vetve každého projektu. Keď beh zlyhá, adresát projektu dostane na Telegram správu s menom projektu,
kontrolou, commitom, krokom, ktorý zlyhal, a odkazom priamo na záložku Repozitár toho projektu. Keď je vetva znovu
zelená, príde jedna správa „znovu zelené“. Tú istú správu nedostaneš dvakrát, ani po reštarte NEX Studio Visual. Staré zlyhania
spred zapnutia ťa nezasypú, NEX Studio Visual hlási len to, čo sa stane odteraz. Kým je hlavná vetva vybraného projektu červená,
záložka Repozitár má v ľavom paneli červenú bodku.

**Nová záložka NS Code — zdrojový kód projektu ako vo VS Code, len na čítanie.** V ľavom paneli pod Repozitárom je
záložka NS Code. Vľavo je strom priečinkov a súborov vybraného projektu s ikonami podľa typu súboru, vpravo editor
z VS Code: zvýraznená syntax, čísla riadkov, vodiace čiary odsadenia, zbaľovanie blokov, náhľad celého súboru
na pravom okraji, hľadanie v súbore (Ctrl+F) a skok na riadok (Ctrl+G). Otvorené súbory sú v záložkách a nad textom
je cesta k súboru. Súbor podľa mena otvoríš cez „Otvoriť súbor“ alebo Ctrl+P, text v celom projekte nájdeš poľom
„Hľadať v kóde“ a klik na nájdený riadok otvorí súbor presne na ňom. Adresa nesie súbor aj riadok, takže sa dá
poslať ako odkaz. NS Code ukazuje len súbory, ktoré sú v gite alebo ktoré by git pridal. Ignorované súbory
(napríklad node_modules), súbory s tajomstvami (.env, kľúče, certifikáty) ani súkromné súbory priložené agentovi
neukáže a server ich odmietne vydať aj na priamu žiadosť. Vzor .env.example ukáže, lebo obsahuje len mená nastavení,
nie hodnoty. Editor sa načíta až pri otvorení prvého súboru, z vlastného servera NEX Studio Visual.

**NS Code ukáže, čo agent mení.** Súbor zmenený od posledného commitu má v strome aj na záložke značku M, nový súbor
značku U, ako vo VS Code, a priečinok, v ktorom je zmena, má bodku. Počas stavby sa strom aj otvorený súbor obnovujú
samy každých 10 sekúnd. NEX Studio Visual znova načíta len súbor, ktorý sa naozaj zmenil. Pri otvorenom súbore vidíš, kedy sa
naposledy zmenil a ktorý commit to bol. Ak commit nesie číslo úlohy, tlačidlo úlohy otvorí Plán úloh priamo na nej.
Tlačidlo „S posledným commitom“ ukáže súbor vedľa seba s tým, čo je v gite. Tlačidlo „So začiatkom verzie“ ho porovná
so stavom, z ktorého vybraná verzia vychádza, rovnako ako ho ráta súpis dodávky. Nový súbor povie, že predtým
neexistoval.

**Súbor menovaný v odpovedi Poradcu alebo v správe agenta je odkaz do NS Code.** Keď Poradca alebo agent v Riadiacom
centre napíše cestu k súboru projektu, napríklad backend/main.py alebo backend/main.py:129, je to odkaz. Klik otvorí
NS Code na tom súbore a riadku. Platí to v texte aj v blokoch kódu. Tlačidlo Kopírovať pri bloku kódu skopíruje
pôvodný text bez odkazov. Odkazom sa stane len súbor, ktorý v projekte naozaj je a NS Code ho ukazuje. Súbor
s tajomstvom, ignorovaný súbor ani neexistujúca cesta odkazom nebude.

**Kontrola na GitHube, ktorú NEX Studio Visual dáva novým projektom, už nemôže zmazať databázu inej inštalácie.** Kontroly (CI)
nových projektov bežia na serveri, kde bežia aj inštalácie zákazníkov. Doteraz bežali pod menom projektu. Keby na
serveri bežalo niečo pod rovnakým menom, upratovanie po skúškach by zmazalo jeho databázu. Teraz má každý beh
kontroly vlastné meno, takže sa ani dva behy naraz navzájom nedotknú. Na konci beh po sebe upratá všetko, čo vytvoril,
aj keď niektorá kontrola zlyhala.

**Testovacia inštalácia po reštarte servera nabehne sama, rovnako ako ostrá.** Doteraz dostávala testovacia
inštalácia nastavenie „bez automatického štartu". Po reštarte servera preto ostala vypnutá a museli ju zapnúť ručne.
Teraz sa po reštarte vráti všetko, čo bežalo. Inštalácia, ktorú niekto zámerne zastavil, ostane zastavená. Bez
automatického štartu ostanú len kroky, ktoré sa spustia raz a skončia, napríklad migrácia databázy. To platí aj
pre ostrú inštaláciu.
