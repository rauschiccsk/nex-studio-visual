# v5.49.0

**Tiket, ktorý verzia nerieši, sa dá vyradiť až do nasadenia do PROD.** Na záložke „Plane tikety“ stojí tlačidlo
„Vyradiť z verzie“ pri každom tikete verzie, ktorá ešte nie je nasadená na PROD. Platí to v Príprave aj po nej,
počas stavby aj vo verzii, ktorá už je postavená. Doteraz sa tiket dal vyradiť, len kým ho Staviteľ nedostal. Keď
Príprava navrhla presunúť tiket do ďalšej verzie, vyradiť sa už nedal a po nasadení verzie do PROD by ho
NEX Studio Visual uzavrel ako vyriešený. Vyradený tiket sa vráti do Todo s komentárom, kto ho z ktorej verzie
vyradil, a po nasadení verzie do PROD sa neuzavrie. Stavbu vyradenie nezastaví ani nezmení — čo Staviteľ robí, určuje
Špecifikácia.

**Tiket verzie, ktorá už je nasadená na PROD, ostáva vo verzii** — aj keď ho Plane pri nasadení neuzavrel a čaká,
že ho uzavrie ďalšie nasadenie. Tlačidlo pri ňom nie je a NEX Studio Visual vyradenie odmietne vetou „Verzia … je už
nasadená na PROD — tiket … sa z nej vyradiť nedá.“ Nasadenie do UAT ani neúspešné nasadenie do PROD vyradeniu nebránia.

**Zaradiť tiket do verzie sa dá ako doteraz** — len do verzie, ktorá ešte nezačala, alebo je v Príprave.
