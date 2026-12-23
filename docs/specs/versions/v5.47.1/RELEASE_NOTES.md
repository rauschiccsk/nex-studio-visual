# v5.47.1

**Rozbitý živý náhľad sa už nevydáva za náhľad, ktorý sa pripravuje.** Keď Staviteľ vo Vizuáli nanovo nainštaloval
knižnice aplikácie pod bežiacim náhľadom, náhľad mohol odpovedať chybou už na samotnej stránke. NEX Studio Visual to
doteraz bralo ako „náhľad sa pripravuje“ a tlačidlo „Spustiť náhľad znova“ ponúklo až po troch minútach. Teraz pruh
„Živý náhľad“ hneď povie, že náhľad hlási chybu, ukáže jej znenie a ponúkne „Spustiť náhľad znova“.

**Na konci ťahu Staviteľa sa náhľad spustí nanovo aj vtedy, keď sa ešte pripravuje na starých knižniciach.** Doteraz
sa nanovo spúšťal len náhľad, ktorý nebežal alebo hlásil chybu. Náhľad, ktorý sa začal pripravovať pred tým, ako
Staviteľ nanovo nainštaloval knižnice, sa čakaním nespraví, preto ho NEX Studio Visual spustí nanovo skôr, než
Manažéra pošle pozrieť si prvý návrh alebo zmenu. Náhľad, ktorý sa práve začal pripravovať na aktuálnych knižniciach,
nechá dopripraviť.

**„Vizuál je pripravený — otvor si ho“ zaznie len vtedy, keď náhľad naozaj odpovedá.** Keď náhľad po prvom návrhu
ešte nebeží, správa povie, že prvý návrh je hotový, a podľa stavu náhľadu buď to, že sa ešte pripravoval, alebo ako
ho spustiť tlačidlom „Spustiť náhľad znova“. Odkaz na náhľad a zoznam toho, čo vo Vizuáli skontrolovať,
v správe ostávajú ako doteraz a ukážu sa, keď náhľad beží.
