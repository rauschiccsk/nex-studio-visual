# v4.48.0

**Horná lišta pomenuje každú stránku NEX Studio Visual.** Na stránkach Ako začať, Poradca a Vizuál ukazovala len
„NEX Studio Visual“, takže nebolo vidno, kde si. Teraz píše ich meno rovnako ako ľavý panel. Kontrola v NEX Studio Visual berie zoznam
stránok priamo zo smerovača, takže nová stránka už bez mena neostane.

**Rýchla oprava dostane číslo podľa verzie, ktorú má zákazník.** Doteraz si brala číslo od najvyššej verzie
projektu, aj keď sa ešte stavala. Pri NEX Manager, kde sa stavia 1.3.0 a na PROD beží 1.2.2, by oprava chyby z PROD
dostala číslo 1.3.1 namiesto 1.2.3 — a verzia 1.3.0 by potom nemala voľné číslo pre vlastnú opravu. Teraz sa číslo
odvodí od poslednej hotovej verzie. Keď je číslo obsadené nedokončenou opravou, NEX Studio Visual povie ktorou a nič nezaloží.

**Zmazanie projektu zastaví aj jeho náhľad Vizuálu.** NEX Studio Visual pri zmazaní projektu uprace UAT, Znalostnú bázu aj
priečinok projektu, ale náhľad Vizuálu nechalo bežať — frontend zmazaného projektu bol ďalej dostupný na adrese
náhľadu. Teraz sa zastaví a odstráni spolu s ostatným.

**Čo NEX Studio Visual zapíše do Znalostnej bázy, dostane sa na GitHub.** Schválená štruktúra databázy sa doteraz uložila len
na ANDROSe a kópia Znalostnej bázy na MAGERi ju nevidela; blok portov nového projektu, zmazanie priečinka projektu
a dokument vytvorený, upravený či zmazaný na stránke Znalostnej bázy sa neuložili do gitu vôbec. Teraz NEX Studio Visual každý
taký zápis uloží samostatným commitom, v ktorom sú len jeho súbory — cudzia rozrobená práca v Znalostnej báze ostane
nedotknutá — a odošle ho na GitHub. Keď sa to nepodarí, povie to vetou správa po schválení schémy, upozornenie pri
založení projektu aj stránka Znalostnej bázy; čo sa nepodarilo odoslať, skúša NEX Studio Visual znova samo každých päť minút.
Keď má GitHub novšie zmeny, NEX Studio Visual nič nezlučuje ani neprepisuje a ohlási to.
