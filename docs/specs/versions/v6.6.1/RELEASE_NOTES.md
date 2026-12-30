# v6.6.1

**Výsledok Testera sa zapíše aj pri karte, ktorú si odložil v staršej verzii.** Karta prenesená zo staršej verzie sa
skúša znova, lebo nová verzia ju mohla zmeniť. Odloženie zo staršej verzie je pri nej len história, rovnako ako jej
predošlý výsledok. Výsledok Testera alebo testera sa teraz zapíše na jeho miesto a karta už neostane natrvalo
„Neotestovaná“. Odloženie zapísané po príchode novej verzie platí ďalej a Tester ho neprepíše. (DEV-1097)

**Nahradená karta nasleduje kartu, ktorá ju nahradila.** Keď novšia verzia nahradí kartu staršej verzie a nová karta
u zákazníka funguje, stará karta je hotová: zo stránky UAT zmizne a Akceptovanie ani pás ju nerátajú. Kým nová karta
zelená nie je, stará čaká a povie číslo novej karty na stránke a že zmizne, keď bude nová zelená. (DEV-1098)
