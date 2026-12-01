# v4.45.3

**Inštalácia aplikácie dostane aj súbory, ktoré jej projekt pripája, a cesty na serveri sa už nepomýlia s cestami
v aplikácii.** Career Asistent na UAT padal hneď po nasadení: NEX Studio Visual mu neprenieslo prázdny súbor, s ktorým
aplikácia beží bez vlastného certifikátu, a do nastavení inštalácie prevzalo cestu, ktorá platí len vo vnútri
aplikácie. Teraz NEX Studio Visual súbor z projektu do inštalácie prenesie a takú cestu do nastavení nepreberie. Inštalácii,
ktorú chyba už pokazila, to pri ďalšom nasadení opraví a v hlásení nasadenia povie, čo opravilo. Priečinky s dátami
inštalácie, napríklad originály faktúr, sa nemenia.
