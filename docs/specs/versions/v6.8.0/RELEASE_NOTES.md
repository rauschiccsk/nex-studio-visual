# v6.8.0

**Riadky sú na mobile rovnako nízke ako na počítači.** Záložky ľavého panela, zbalené karty skúšky v UAT a riadky
zoznamov mali na počítači len potrebnú výšku, ale na mobile a tablete ich pravidlo pre dotyk naťahovalo na 44 px.
Najmenšia veľkosť tlačidla pod prstom je teraz 24 px — minimum podľa pravidiel prístupnosti webu (WCAG 2.2, úroveň AA)
—, takže riadok má na mobile rovnakú výšku ako na počítači a stále sa dá spoľahlivo trafiť. S knižnicou nex-shared
0.56.0 prišlo aj to, že zašednuté tlačidlo pri nabehnutí myšou povie, prečo sa nedá použiť. (DEV-1102)
