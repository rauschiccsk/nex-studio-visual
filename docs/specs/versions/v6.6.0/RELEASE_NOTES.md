# v6.6.0

**Záložky projektov v hornom páse sa dajú presúvať.** Záložku chytíš myšou a pustíš na inú záložku: na ľavej
polovici padne pred ňu, na pravej za ňu. Počas ťahania ukazuje miesto pruh v medzere. Presúvať sa dá aj klávesnicou:
na záložke vybranej klávesom Tab ju Ctrl+Shift+šípka posunie o miesto doľava alebo doprava. NEX Studio Visual si
poradie pamätá pre konto, takže je rovnaké v každom okne, na každom počítači aj po novom prihlásení. Kým nič
nepresunieš, platí poradie, v akom verzie vznikli. Nový projekt pribudne na koniec. Projekt, ktorý odíde do PROD
a vráti sa s novou verziou, dostane svoje predošlé miesto. Klik projekt otvorí ako doteraz, ťahanie ho neotvorí.
(DEV-1090)

**Vybraný projekt je v páse zreteľne vyfarbený.** Záložka projektu, s ktorým práve pracuješ, má plné pozadie vo farbe
zvýraznenia a biele písmo, vo svetlom aj tmavom režime a v každej farebnej téme. Označí ju vybraný projekt, aj keď je
na stránke vybraná iná jeho verzia. Keď je záložka mimo viditeľnej časti pásu, pás sa k nej posunie. (DEV-1091)

**Počet otestovaných kariet v páse sedí so stránkou UAT aj počas behu Testera.** Karta, ktorú beh Testera ešte len
skúsi, sa v páse neráta ako otestovaná, aj keď má výsledok z predošlého behu. Stránka UAT ju ukazuje ako „Čaká“
a pás teraz ráta rovnako. (DEV-1092)

**Tester si pred odložením karty pripraví všetko a kartu smie odložiť znova.** Kým kartu odloží na neskoršiu udalosť,
napríklad na ďalšie spustenie rozvrhu, pripraví v aplikácii všetko, čo sa má pri nej ukázať. Keď sa niečo ukáže až
pri ďalšej udalosti, smie kartu pri dokončení odložiť znova, najviac trikrát na kartu. Každé dokončenie dostane
všetko, čo Tester v predošlých častiach karty urobil a zistil. Stránka UAT aj panel behu povedia, koľký raz je karta
odložená. Nastavenia aplikácie sa vrátia až po poslednom dokončení karty, pri zastavení behu hneď. (DEV-1094)
