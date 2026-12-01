# v4.35.0 — tri veci, ktoré ťa oberali o čas

## Overenie prestalo robiť z jedného problému sedem opráv

Keď Audítor pred vydaním niečo našiel, opísal to niekoľkými vetami — a stavba z **každej vety**
spravila samostatnú opravnú úlohu. Aj z tých, ktoré boli pochvalou. Na poslednej drobnej oprave
NEX Managera to znamenalo sedem kôl overenia a vyše dvoch hodín čakania nad zmenou dvoch viet.

Odteraz je hlásenie Audítora **jedno zadanie**. Agent dostane všetko, čo Audítor napísal, a sám
rozhodne, čo z toho je oprava. Rozdeliť prácu na viac úloh sa dá ďalej — ale len tam, kde to
naozaj sú samostatné chyby.

## Poznámku k vydaniu, ktorú si napísal sám, ti už nikto neprepíše

Keď si poznámku prepísal vlastným textom, NEX Studio Visual ju o pár minút vrátilo na svoj strojový
polotovar. Dôvod bol nemilý: v poznámke ostával neviditeľný podpis „toto vygenerovalo NEX Studio Visual",
a stačilo, aby tam bol — obsah sa už nikto nepýtal. Pritom ten podpis sľuboval presne opak.

Teraz si podpis pamätá, ako text vyzeral, keď ho zapisoval. **Stačí do textu siahnuť a je tvoj** —
mazať nič netreba.

## Nasadenie sa po obnovení stránky nestratí

Po nasadení si videl zelené „Nasadené". Po F5 bolo preč, akoby sa nič nestalo — a vedľa svietilo
plnofarebné **Nasadiť** pri verzii, ktorá už na UAT bežala.

Teraz pod verziou stojí, **kedy** sa naposledy nasadila, aj čo pri tom aplikácia hlásila (vrátane
upozornení, ktoré predtým prebehli raz a zmizli). A keď vyberieš verziu, ktorá už tam je, tlačidlo
sa volá **Nasadiť znova** a stlmí sa. Nezmizne — prestavať aplikáciu po zásahu je legitímne — len
prestane vyzerať ako ďalší krok, ktorý si ešte neurobil.
