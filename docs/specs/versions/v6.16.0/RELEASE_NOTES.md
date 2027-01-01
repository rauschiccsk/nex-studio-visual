# v6.16.0

**Sprievodca je jediná cesta od založenia verzie po PROD.** Každá verzia má svoju cestu Sprievodcu hneď od založenia,
nie je to voľba. Lišta nad obrazovkou vždy povie, kto je na rade a čo urobiť, a ďalší krok je jedno tlačidlo. Verzie,
ktoré ešte nie sú v PROD, dostali svoju cestu tiež. (DEV-1331)

**Po Testerovi UAT vieš, ako pokračovať.** Každá karta, ktorá neprešla, sa zaradí do jednej z piatich skupín: chyba
aplikácie, chýbajúca príprava, skúška pre človeka, vec mimo aplikácie alebo chyba NEX Studio Visual. Pri karte na
stránke UAT je skupina, veta prečo a jeden krok. Nad kartami je jedna veta, čím začať, a tú istú povie Sprievodca.
Chyby aplikácie a chýbajúcu prípravu opraví nová verzia: tlačidlo otvorí obrazovku Nová verzia s ich tiketmi už
označenými. Kartu, ktorú posúdil agent, potvrdíš, alebo vyberieš inú skupinu a napíšeš prečo. Svoju vlastnú
chybu nahlási NEX Studio Visual svojmu dodávateľovi samo a karta akceptáciu nebrzdí, vyskúšaš ju sám. Tester UAT pri
každej karte, ktorá neprešla, povie druh dôvodu a zapamätá si kroky, ktoré mu jeho stráž nedovolila. (DEV-1331)

**Vyskúša sa v PROD.** Kartu, ktorá sa v UAT vyskúšať nedá pre vec mimo aplikácie, a len takú, smie Manažér pred
akceptáciou označiť „Vyskúša sa v PROD“, vždy s dôvodom. Karta potom akceptáciu nebrzdí, presunie sa medzi skúšky
pri nasadení na stránke PROD a keď tam nefunguje, vznikne tiket „Nefunguje v PROD“. Nefunkčné karty a karty
s chýbajúcou prípravou akceptáciu brzdia ďalej. (DEV-1331)

**Po akceptácii Sprievodca vedie až do PROD.** Povie, čo musí byť v PROD skôr (napríklad prepojená aplikácia), ktoré
inštalácie treba potom nasadiť znova a ktoré zmeny sa skúšajú pri nasadení, až po „Hotovo — verzia je v PROD“.
(DEV-1331)
