# v6.13.1

**Karta, ktorá čaká na neskoršiu udalosť, už nepomýli ostatné karty.** Keď Tester UAT kartu odloží (napríklad do
nočného behu) a v aplikácii nechá niečo zmenené, každá ďalšia karta toho istého behu sa to dozvie: ktorá karta, čo
drží a kedy sa vráti. Karta, ktorá potrebuje pôvodný stav, sa odloží za ten čas a nehlási chýbajúcu prípravu. Doteraz
v NEX Legal Watch karta s vypnutými zdrojmi čakala na nočnú kontrolu a ďalšia karta medzitým zapísala „Nie je zapnutý
žiadny zdroj“ ako chýbajúcu prípravu v UAT. (DEV-1288)

**Tester UAT po karte vráti aj osobné údaje svojich kont.** Okrem nastavení aplikácie vráti po každej karte aj to, čo
karta zmenila v osobných údajoch Testerových kont — napríklad „Moje nastavenia“. NEX Studio Visual si ich v aplikácii
nájde sám: sú to tabuľky, ktorých kľúč nesie konto. Výsledok karty povie, ktoré tabuľky vrátil. Doteraz v Chat Desk
ostala v Moje nastaveniach Testerovho konta vymyslená adresa Plane z predošlej skúšky a karty o Plane na nej
zlyhávali. (DEV-1289)

**Skúšobná banka UAT hlási svoje zdravie sama.** Kontajner skúšobnej banky preberal kontrolu zdravia backendu NEX
Studio Visual, ktorý v ňom nebeží, a preto sa hlásil ako nezdravý, hoci banka fungovala. Teraz sa kontrola pýta
priamo banky. (DEV-1073)
