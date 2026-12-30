# v6.7.0

**Riadiace centrum povie, ktorú verziu ukazuje.** Na vrchu rozhovoru stojí meno projektu a číslo verzie, napríklad
„Verzia NEX Finance 0.7.1“. Keď projekt práve stojí na inej verzii — na tej, ku ktorej vedie jeho záložka v hornom
páse —, Riadiace centrum to povie vetou s jej číslom a krokom, napríklad „Projekt práve stojí na verzii 0.7.2 —
Verifikácia · agent pracuje.“, a tlačidlo „Otvoriť 0.7.2“ ju otvorí. Tlačidlá ukazovanej verzie ostávajú, aj „Prejsť na
nasadenie“ hotovej verzie, a každé okno si ďalej pamätá vlastnú verziu. (DEV-1100)

**Počas čakania na kontroly vidno stav každého behu.** Kým verzia čaká na kontroly na GitHube, Riadiace centrum ukáže
pod vetou o čakaní behy commitu, na ktorý sa čaká — tie isté karty ako Repozitár: stav (Beží, Prešlo, Zlyhalo), postup
s číslom, ako dlho beh trvá a pri zlyhaní krok, ktorý zlyhal. Karty sa obnovujú samy tak často ako v Repozitári. Kým
odpoveď zo servera nepríde, ostáva doterajší riadok s odkazom „Pozrieť beh“. (DEV-1101)
