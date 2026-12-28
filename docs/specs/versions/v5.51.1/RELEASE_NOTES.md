# v5.51.1

**Staviteľ dostane zo záznamu behu skutočnú príčinu.** Keď oprava červenej hlavnej vetvy na GitHube stále padá,
Staviteľ dostane riadky zo záznamu behu kontroly. Doteraz to bolo posledných 40 riadkov, ktoré vyzerali ako chyba —
a keď za príčinou nasledoval dlhý výpis záznamov kontajnerov s tou istou hláškou, príčinu vytlačil: pri skúške
vydania jedného projektu Staviteľ v troch pokusoch dostal len opakovanú hlášku servera a vetu skúšky, ktorá zlyhala,
nevidel. Teraz sa riadky, ktoré sa líšia len číslami, zlúčia do jedného s počtom opakovaní a riadky, v ktorých skúška
hlási výsledok (zlyhané tvrdenie, zlyhaná skúška), sú vo výbere vždy. Dve zlyhané skúšky, ktorých mená sa líšia len
číslom, ostanú každá zvlášť.
