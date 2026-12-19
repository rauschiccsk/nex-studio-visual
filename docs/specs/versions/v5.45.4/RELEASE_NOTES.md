# v5.45.4

**Kontrola katalógu Sprievodcu pred Overením nepokladá pomocnú funkciu za kroky bez mena.**
Aplikácia môže kroky Sprievodcu skladať pomocnou funkciou, napríklad `step("search.find", { … })`. Kontrola katalógu
pred Overením pokladala za krok každý objekt so slovom `isDone`, teda aj typ parametra pomocnej funkcie, rozbalenie jej
parametra a objekt, ktorý funkcia vracia. Verifikáciu tak zastavila s nálezom „krok Sprievodcu … nemá meno“, hoci
aplikácia bola v poriadku a karta radila Staviteľovi opravovať, čo opravu nepotrebovalo. Krok, ktorý pomocná funkcia
dostala s pravidlom `doneWhen` namiesto `isDone`, zas kontrola nevidela vôbec a nekontrolovala jeho tlačidlo ani
obrazovku.

Odteraz kontrola pozná pomocnú funkciu katalógu, ktorá kroky skladá: jej vlastný zápis za krok nepokladá a každý
objekt, ktorý jej katalóg odovzdá, kontroluje ako krok — s `isDone` aj s `doneWhen`. Katalógy ostatných aplikácií
kontrola číta rovnako ako doteraz.
