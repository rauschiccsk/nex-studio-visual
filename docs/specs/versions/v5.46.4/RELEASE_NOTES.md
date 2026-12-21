# v5.46.4

**Otázka Poradcovi ani zastavenie stavby už nemôžu na chvíľu zastaviť NEX Studio Visual pre všetkých.**
Kým Poradca dostane otázku od človeka alebo zastavenie od Staviteľa, NEX Studio Visual si overí, či Poradca môže bežať,
a medzi iným sa spýta Dockera, či je na stroji kontajner Poradcu. Bežne to trvá zlomok sekundy, no keby Docker
neodpovedal, NEX Studio Visual by až 5 sekúnd neodpovedal nikomu. Odteraz sa pýta bokom a medzitým odpovedá každému
ďalej. Keď odpoveď nepríde ani do 10 sekúnd, Poradca nebeží a Manažér sa dozvie prečo. Stráž, ktorá také miesta hľadá,
odteraz prehľadá celý program, nielen tie jeho časti, ktoré samy spúšťajú iné programy. Krátke otázky na git v miestnom
repozitári, ktoré trvajú tisíciny sekundy, naďalej dovolí.
