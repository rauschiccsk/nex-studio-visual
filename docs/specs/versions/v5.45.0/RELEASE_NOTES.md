# v5.45.0

**Aplikácia otvorená z NEX Studio Visual ostáva v jednej karte.** Keď Manažér otvorí aplikáciu v UAT druhýkrát,
NEX Studio Visual pošle novú adresu do karty, ktorú aplikácia už má, a kartu vytiahne dopredu. Prehliadač Chromium
totiž odmietal nahrať novú adresu do karty aplikácie a každé druhé otvorenie otvorilo novú kartu. Platí pre aplikácie
na šablóne nex-app-kit 0.40.0 a novšej. Aplikácia na staršej šablóne sa otvorí v novej karte ako doteraz.

**Karta, ktorú Manažér rozhoduje pre väzbu na inú kartu, má tlačidlo „Schváliť“.** Keď Poradca v dohode so Staviteľom
nechá Manažérovi kartu len preto, že súvisí s inou kartou, ktorú rozhoduje Manažér, karta teraz ukáže „Schváliť“
a pri nej vetu, s ktorou kartou súvisí. Doteraz mala tlačidlo len karta, pri ktorej Poradca napísal vlastný dôvod.
Zoznam kariet pre Manažéra v ozname a karty na obrazovke sa počítajú rovnako.

**Kontrola návodu na skúšku v UAT pozná nápisy, ktoré kreslí šablóna aplikácie.** Overenie zastavovalo karty
s nápismi „Ako urobiť“ či „Prehľad“, hoci na obrazovke sú. Kontrola teraz číta texty šablóny tak, ako ich ukazuje
obrazovka. Pozná aj tlačidlá „OK“ a „Zrušiť“ v potvrdzovacom okne prehliadača (ak ho aplikácia používa) a šípku späť
nad nadpisom stránky („← <predošlá obrazovka>“).

**Stránky „Nová verzia“ a „Nový projekt“ využívajú šírku obrazovky.** Ponuka povýšenia knižníc so zápismi zmien
aj formulár zadania už nie sú v úzkom stĺpci uprostred obrazovky. Kontroly šírky stránok teraz zachytia aj úzky
stĺpec v strede stránky, nielen široký.

**Staviteľ smie zmazať súbor projektu z gitu.** Keď zadanie verzie súbor odstraňuje (napríklad písmo, ktoré
aplikácia už nepoužíva), Staviteľ ho zmaže sám a stavba sa už pri tom nezastaví. Zákaz odoslania na GitHub a zahodenia
neuloženej práce ostáva.
