# v5.45.1

**Nasadenie do existujúcej inštalácie prevezme aj to, čo nová verzia z aplikácie odstránila.** Keď nová verzia
aplikácie zruší niektorú službu (napríklad pomocnú službu, ktorú už nepotrebuje), NEX Studio Visual ju pri nasadení
z inštalácie odstráni a zruší aj čakanie ostatných služieb na ňu. Keď nová verzia presunie službu do inej siete
alebo sieť zruší, inštalácia to prevezme. Doteraz v inštalácii ostávala zrušená služba aj so starým spôsobom stavby
a nasadenie aj skúška nasadenia zlyhali, lebo priečinok, z ktorého sa služba stavala, projekt už nemal. Kontajnery
zrušených služieb sa odstránia pred spustením novej verzie a prázdne siete po ňom. Dáta (úložiská) ostávajú.
Nasadenie každú takú zmenu vymenuje pri zákazníkovi.

Platí to pre inštalácie, ktoré zapísalo NEX Studio Visual. Inštalácia s vlastnými menami služieb (prevzatá) ostáva,
ako je, a nasadenie povie prečo. Keď NEX Studio Visual nevie zistiť, na ktorej verzii inštalácia beží, nič neodstráni
a povie to.
