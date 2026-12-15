# v5.40.3

**Pri povýšení šablóny aplikácií dostane Staviteľ celé zápisy zmien.** NEX Studio Visual mu doteraz pri povýšení
šablóny či nex-shared odovzdalo len prvých 6 000 znakov zápisov zmien. Pri veľkom povýšení sa tak stratili kroky, ktoré
šablóna od aplikácie žiada — NEX Knowledge preto nezapol súbežné skúšky a jeho úlohy trvali niekoľkonásobne dlhšie.
Celé zápisy teraz ležia v súbore vedľa Zadania verzie a Staviteľ dostane zoznam všetkých vydaní, ku ktorým má
Špecifikácia povedať, čo z nich verzia dotiahne.
