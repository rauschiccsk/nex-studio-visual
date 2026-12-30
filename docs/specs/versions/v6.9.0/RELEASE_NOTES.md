# v6.9.0

**Behy Testera UAT na hornej lište a jeden rad, ktorého poradie mení admin.** Vedľa ukazovateľa limitu predplatného
je modrý ukazovateľ Testera UAT: koľko behov beží z povolených (napríklad „3 z 8“) a koľko čaká. Ikonka pri ňom otvorí
zoznam — bežiace behy s kartou, ktorú práve skúšajú, a čakajúce v poradí, každý s dôvodom, prečo čaká („čaká na
MÁGERSTAV s.r.o. — beží NEX Inbox 2.5.1“ alebo „čaká na voľné miesto“). Poradie čakajúcich mení len konto admin. Beh
u zákazníka, kde už Tester skúša inú aplikáciu, sa už neodmietne: zaradí sa do radu, na stránke UAT ukáže „V rade“
a spustí sa sám, keď sa zákazník uvoľní. Čakajúce behy prežijú aj aktualizáciu NEX Studio Visual. Beh projektu, ku
ktorému človek nemá prístup, vidí v zozname len ako „beh iného projektu“. Ukazovateľ je na hornej lište od šírky
notebooku vyššie. (DEV-1112)

**Nasadenie do UAT nepreruší beh Testera.** „Nasadiť“, „Nasadiť znova“, „Postaviť nanovo“, „Prevziať inštaláciu…“
aj „Prevziať nastavenie verzie…“ sú zašednuté s vetou, ktorý beh by prerušili, kým Tester u zákazníka skúša túto
aplikáciu alebo aplikáciu, ktorá od nej závisí — NEX Manager, cez ktorý sa prihlasuje, NEX Knowledge, ktorú číta, či
inú aplikáciu, ktorú volá. Keď beh skončí, tlačidlá sa rozsvietia samy. Čakajúci beh sa naopak nespustí, kým sa u
zákazníka nasadzuje aplikácia, ktorú by stretol. PROD sa to netýka. (DEV-1113)

**Tikety sa zaraďujú priamo pri zakladaní verzie.** Obrazovka „Nová verzia“ — riadna verzia aj rýchla oprava — ponúkne
nezaradené tikety projektu a vybrané zaradí do zakladanej verzie v jednom kroku. Stránka rýchlej opravy pred spustením
ponúkne zvyšné nezaradené tikety s tlačidlom „Zaradiť“ priamo nad „Spustiť rýchlu opravu“, takže rýchla oprava sa
zostaví aj spustí na jednej obrazovke. Karta „Plane tikety“ ostáva, ako bola. (DEV-1109)

**Kým sa Staviteľ a Poradca radia, nesvieti červený krížik.** Pruh Rozpracované, tabuľa Projekty aj Riadiace centrum
ukážu modrú ikonu dvoch bublín a „agenti sa radia“ namiesto „zastavená“, a taká stavba sa neráta do „čaká na teba“.
Červený krížik ostáva len pre skutočné zastavenie. (DEV-1104)

**Všetky nastavenia majú svoje miesto v Nastaveniach.** Každé nastavenie samo povie, do ktorej časti patrí, a obrazovka
kreslí časti podľa neho. Deväť nastavení, ktoré ležali v záložke „Ostatné“, je tam, kam patria — medzi nimi „Tester UAT
— behy naraz“ v novej časti Tester UAT a hranice limitu predplatného v časti Priebeh / AI. (DEV-1110)
