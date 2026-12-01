# v4.53.3

**Opravená kontrola už nebráni nasadeniu.** Keď kontrola (CI) jedného postupu zlyhala a neskoršia kontrola toho
istého postupu na tom istom kóde prešla, NEX Studio Visual si pamätalo zlyhanie a nasadenie blokovalo. Teraz platí posledný
výsledok každého postupu a pri zelenej NEX Studio Visual povie, ktorú staršiu chybu novšia kontrola prekonala. Zrušená kontrola
starú chybu neprekoná — o kóde nič nehovorí.
