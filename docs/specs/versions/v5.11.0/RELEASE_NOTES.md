# v5.11.0

**Riadiace centrum ukazuje len to, čo práve pomáha.** Nad rozhovorom ubudli tri riadky, ktoré zaberali miesto a nič
nové nepovedali:
- riadok fáz („✓ Príprava › ✓ Návrh › … › ○ Verifikácia“) sa neukáže, keď stavbu vedie lišta Sprievodcu — tie isté
  kroky ukazuje ona;
- riadok „Kde sme skončili“ je preč; poznámka, ktorú napíšeš pri pozastavení stavby, ostáva a Prehľad ukáže poslednú;
- riadok „Zostavenie“ sa ukáže až od Verifikácie, keď stav kontrol na GitHube rozhoduje o bráne a o nasadení. Počas
  Programovania kontroly bežia takmer stále a nedalo sa s tým nič urobiť.

**Lišta Sprievodcu prežije aktualizáciu NEX Studio Visual.** Pri krátkom výpadku, napríklad keď sa
NEX Studio Visual aktualizuje, lišta na cestu nezabudne a o pár sekúnd sa spýta znova. Zmizne, len keď je cesta
naozaj ukončená.

**Pozastavená stavba ostane pozastavená aj po aktualizácii.** Keď si stavbu dal pozastaviť a NEX Studio Visual sa
medzitým aktualizovalo, tvoju žiadosť zabudlo a pustilo Staviteľa na ďalšiu úlohu. Teraz počas rozrobenej
úlohy povie „Pozastavujem“, po nej stavba zastane a pokračuje, až keď stlačíš „Pokračovať v stavbe“.
