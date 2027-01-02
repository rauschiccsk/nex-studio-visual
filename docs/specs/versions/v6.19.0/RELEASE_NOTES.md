# v6.19.0

**Tester UAT si nevezme prístup vlastného konta natrvalo.** Niektoré karty potrebujú, aby Testerovo konto o prístup
prišlo — napríklad ho vyradia z vedenia, aby v ňom ostal jediný schválený člen. Doteraz to Tester urobil a prístup
nevrátil. Aplikácia jeho konto potom už nepustila a beh o pár kariet neskôr skončil vetou „Tester sa do aplikácie
nedostane“ s tiketom pre Manažéra, hoci aplikácia bola v poriadku — v Orthodox Register 0.4.0 po 46 zo 103 kariet.
Teraz Tester po každej karte overí, že sa do aplikácie dostanú obe jeho kontá; každá karta sa tým predĺži o čas dvoch
prihlásení. Keď karta jeho konto o prístup pripraví, Tester ho správcovským kontom hneď vráti a pokračuje ďalšou
kartou. To isté urobí aj na začiatku behu, keď konto prístup nemá už vtedy. Pravidlá Testera mu navyše hovoria, že
prístup, ktorý karta potrebuje vziať, vráti hneď po skúške. (DEV-1385)

**Keď sa prístup vrátiť nedá, beh skončí vetou, ktorá menuje kartu, a chyba ide dodávateľovi NEX Studio Visual.**
Manažér v takom prípade tiket nedostane, lebo v aplikácii nemá čo opraviť. Karta, ktorá zlyhala po tom, čo Testerovi
vzala prístup, nie je „Nefunguje“ aplikácie a nezaloží tiket „Nefunguje v UAT“. Keď sa Tester počas behu prestane
dostávať do aplikácie aj správcovským kontom, veta o tom menuje kartu, po ktorej sa to stalo. (DEV-1385)

**Karta, ktorú Tester zatiaľ vyskúšať nevie pre chybu NEX Studio Visual, už nie je „Pre človeka“.** Na stránke UAT má
vlastný stav „Na opravu v NEX Studio Visual“ a po otvorení hovorí „Tester UAT ju zatiaľ vyskúšať nevie — na opravu
v novej verzii NEX Studio Visual“. Platí to pre každú kartu, ktorú Tester nevie urobiť svojím nástrojom alebo pre chybu
NEX Studio Visual, aj pre výsledky predošlých behov. Veta o behu ich počíta zvlášť od kariet pre človeka a kým Tester
vracia prístup svojmu kontu, hovorí „Návrat prístupu kontu Testera — potom Tester pokračuje v kartách.“ (DEV-1385)
