# v4.98.1

**Oprava: Programovanie dostane aj databázu s rozšírením pgvector.** Projekt, ktorý vyhľadáva podľa významu, potrebuje
PostgreSQL s rozšírením pgvector. NEX Studio Visual pri programovaní spúšťalo z bezpečnostných dôvodov len oficiálny obraz
PostgreSQL a takýto projekt zastavilo na prvej úlohe s databázou ako chybu NEX Studio Visual. Teraz spustí aj oficiálny obraz
`pgvector/pgvector` — postavený na tom istom PostgreSQL, len s rozšírením navyše. Iné obrazy databázy NEX Studio Visual ďalej
nespustí a pri odmietnutí povie, ktorý obraz to bol.
