# v5.48.0

**Konto UAT testera smie v UAT nasadzovať.** Na stránke UAT vidí tester rovnako ako Manažér stĺpec „Nasadiť verziu“
a tlačidlá „Nasadiť“, „Nasadiť znova“ a „Postaviť nanovo“. Do PROD nenasadzuje — server také nasadenie odmietne vetou
„Konto UAT testera nasadzuje len do UAT — PROD nasadzuje Manažér.“ Akceptovanie verzie, ktoré otvára PROD,
a prevzatie inštalácie ostávajú Manažérovi.

**Tester mení nastavenia zákazníka pre UAT.** Pri každom zákazníkovi na stránke UAT má tlačidlo „Nastavenia UAT…“.
V okne zmení hodnoty nastavení, ktoré aplikácia od zákazníka žiada, a „Uložiť pre UAT“ ich zapíše; inštalácia UAT ich
dostane pri ďalšom nasadení. PROD si ponechá doterajšie hodnoty: keď nastavenie vlastnú hodnotu pre PROD nemalo,
NEX Studio Visual mu ju pred zmenou zapíše — doterajšiu, alebo prázdnu, ak nastavenie dovtedy nemalo hodnotu
(v PROD potom ostáva vypnuté). Manažér ju uvidí na karte zákazníka ako vlastnú hodnotu pre PROD.
Tajné kódy, inicializačné heslo, hodnoty pre PROD a ostatné údaje zákazníka mení len Manažér — okno tajné kódy
len pomenuje so stavom a server iný zápis odmietne.

**Kto čo zmenil, je zapísané.** Nasadenie sa zapisuje pod kontom, ktoré ho spustilo; zmena nastavení pre UAT sa
zapíše do záznamu NEX Studio Visual s kontom a menami zmenených nastavení, nikdy s ich hodnotami.
