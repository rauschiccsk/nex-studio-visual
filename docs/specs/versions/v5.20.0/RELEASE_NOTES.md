# v5.20.0

**Téma farieb popri svetlom a tmavom režime.** Vpravo hore vedľa prepínača svetlého a tmavého režimu si vyberieš tému:
„Základná“ sú doterajšie farby, „Živá“ dáva každému druhu textu vlastnú farbu — názvu, verzii, dátumu a času, ceste
či kódu, číslu a nadpisu stĺpca — a stavom výraznejšiu farbu, ako v Claude Code. Rovnaký výber je v Nastavenia → Moje
konto. Téma sa ukladá do tvojho konta, takže platí na každom počítači. Svetlý a tmavý režim ostali presne, ako boli.

**Témy dostanú aj aplikácie.** Každá aplikácia na šablóne ponúkne tému v hornej lište aj v Moje konto. Staviteľ farbí
text podľa toho, čo je, a Audítor aplikáciu, ktorá to nedodrží, vráti. Existujúce aplikácie to dostanú pri svojej
najbližšej verzii.

**Nasadenie ukazuje priebeh.** Počas nasadenia na UAT či PROD je pruh s odhadom, koľko ešte zostáva, a zoznam krokov:
hotové s časom, práve bežiaci a čakajúce. Pri stavaní obrazov vidno, koľko obrazov a krokov je hotových. Keď krok trvá
dlhšie ako zvyčajne alebo sa blíži strop 45 minút, obrazovka to povie. Odhad sa učí z predošlých nasadení tej istej
aplikácie na ten istý stroj. Za dátumom a časom posledného nasadenia stojí, ako dlho trvalo.

**Kratší riadok nasadenia.** Dlhá veta o zálohe databázy už nestojí v riadku zvlášť — je v „Celé hlásenie nasadenia“.

**Veľké sťahovanie pri stavbe aplikácie len raz.** Staviteľ dáva model či knižnicu v pevnej verzii do vlastného kroku
pred zoznamom závislostí, takže zmena závislostí ich znova nesťahuje. Audítor poradie kontroluje.
