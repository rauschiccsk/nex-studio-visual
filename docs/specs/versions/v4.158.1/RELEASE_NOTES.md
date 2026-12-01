# v4.158.1

**Staviteľ nehlási zmenu databázy ako chybu NEX Studio Visual.** Keď v projekte zmení databázu (napríklad na verziu
s rozšírením pre vyhľadávanie podľa významu), vie, že ju dostane až v ďalšom kroku stavby: zmenu zapíše, v hlásení
povie, ktoré skúšky ju overia neskôr, a stavba pokračuje. Predtým to hlásil ako chybu NEX Studio Visual a stavba zbytočne stála.
