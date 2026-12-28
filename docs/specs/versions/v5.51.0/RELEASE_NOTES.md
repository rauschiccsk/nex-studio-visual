# v5.51.0

**Oprava červenej hlavnej vetvy sa overí ešte v úlohe.** Keď úloha začne na hlavnej vetve, ktorej kontroly na GitHube
zlyhali, Staviteľ ich najprv opraví. Doteraz sa o výsledku dozvedel až z ďalšieho behu na hlavnej vetve — a kontrola,
ktorá beží len na GitHube (napríklad skúška vydania), sa tak opravovala naslepo, jedno kolo za druhým. Teraz
NEX Studio Visual po odovzdaní úlohy spustí zlyhané kontroly na GitHube priamo na commite Staviteľa, na dočasnej
vedľajšej vetve.
Keď prejdú, úloha sa skončí; keď stále padajú, Staviteľ dostane hneď v tej istej úlohe, ktorá kontrola padá, v ktorej
časti a riadky zo záznamu jej behu, a opravuje ďalej — najviac toľkokrát, koľko pokusov úloha má (5); keď kontrola
neprejde ani potom, úloha sa zastaví a rozhodne Manažér, ako pri každej úlohe, ktorá neprešla. Manažér v rozhovore
vidí, že overenie beží a ako dopadlo. Keď sa overiť nedá (kontrola sa nespustila, nedobehla do 45 minút), úloha sa
skončí ako doteraz a rozhodne beh na hlavnej vetve. Vedľajšia vetva sa po overení vždy zmaže.

**V dohode vráti NEX Studio Visual červené kontroly Staviteľovi samo.** Keď Staviteľ a Poradca pracujú v dohode a
kontroly na GitHube po Programovaní zlyhajú, NEX Studio Visual vráti prácu Staviteľovi na opravu samo — tak, ako keby
Manažér stlačil „Vrátiť Staviteľovi na opravu“. Zelené kontroly už doteraz spúšťali overenie samy; červené čakali na
klik, ktorý nič nerozhodoval. Opráv za sebou je najviac toľko, koľko kôl dohody povoľuje nastavenie (predvolene 5);
keď kontroly neprejdú ani potom, rozhodne Manažér a veta mu to povie. Návrat, ktorý stlačí Manažér sám, a zelené
kontroly počítajú opravy odznova.

**Červené kontroly menujú každý zlyhaný postup.** Keď na jednom commite zlyhá viac postupov na GitHube (napríklad CI aj
skúška vydania), veta v rozhovore aj zadanie opravy pre Staviteľa ich menujú všetky — doteraz menovali len prvý a o
druhom sa Staviteľ dozvedel až o kolo neskôr.

**Skúšky pri nasadení ostanú aj po nasadení.** Panel „Skúšky pri nasadení“ na stránke PROD doteraz zmizol hneď, ako
Manažér stlačil „Nasadiť“ — a výsledok zmeny, ktorú možno overiť až v PROD, sa už nedal zapísať. Teraz panel ostane
pri verziách, ktoré nasadenie práve prinieslo, kým výsledok každej takej zmeny Manažér nezapíše tlačidlom „Funguje“
alebo „Nefunguje“.
