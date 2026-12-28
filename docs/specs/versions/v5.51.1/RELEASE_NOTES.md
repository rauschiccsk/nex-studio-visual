# v5.51.1

**Staviteľ dostane zo záznamu behu skutočnú príčinu.** Keď oprava červenej hlavnej vetvy na GitHube stále padá,
Staviteľ dostane riadky zo záznamu behu kontroly. Doteraz to bolo posledných 40 riadkov, ktoré vyzerali ako chyba —
a keď za príčinou nasledoval dlhý výpis záznamov kontajnerov s tou istou hláškou, príčinu vytlačil: pri skúške
vydania jedného projektu Staviteľ v troch pokusoch dostal len opakovanú hlášku servera a vetu skúšky, ktorá zlyhala,
nevidel. Teraz sa riadky, ktoré sa líšia len číslami, zlúčia do jedného s počtom opakovaní a riadky, v ktorých skúška
hlási výsledok (zlyhané tvrdenie, zlyhaná skúška), sú vo výbere vždy. Dve zlyhané skúšky, ktorých mená sa líšia len
číslom, ostanú každá zvlášť.

**Overenie opravy čaká tak dlho, ako smie bežať samotná kontrola.** Doteraz čakalo pevne 45 minút, hoci skúška
vydania projektu má na GitHube dovolených 150 minút — vzdalo sa, kým ešte bežala. Teraz čaká toľko, koľko kontrole
dovoľuje jej vlastné nastavenie na GitHube, a k tomu 15 minút na voľný bežec; 45 minút ostáva len vtedy, keď sa
nastavenie kontroly nedá prečítať. **Kontrola, na ktorú sa už nečaká, sa na GitHube zruší.** Doteraz bežala ďalej,
držala jeden z bežcov projektu a kontroly hlavnej vetvy čakali za ňou v rade.
