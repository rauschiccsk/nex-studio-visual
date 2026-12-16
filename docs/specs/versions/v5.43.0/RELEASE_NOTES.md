# v5.43.0

**Nové konto „UAT tester“ — skúša UAT a zapisuje, čo našiel, nič iné.** Správca ho zapne pri konte v Nastaveniach
(Používatelia → „UAT tester“). Takéto konto — človek aj agent — vidí len projekty, ktoré práve bežia v UAT: vyberie
projekt, otvorí aplikáciu zákazníka, prejde skúšky so Sprievodcom alebo podľa návodu a pri každej zmene zapíše
„Funguje“ či „Nefunguje“. K tomu, čo nefunguje, hneď pripraví tiket „Nefunguje v UAT“ — ten sa sám zavrie, keď
zmena začne fungovať, ako doteraz.

**Čo tester nerobí.** Nestavia, nenasadzuje, nepreberá inštaláciu, neodkladá skúšky a neprijíma verziu — to ostáva
Manažérovi. Skúšku, ktorú Manažér odložil, tester nechá tak; záznam, ktorý zapísal niekto iný, nezruší — prepíše ho
len novým výsledkom skúšky. Testerovo okno je len UAT — ostatné stránky NEX Studio Visual mu
nezobrazí a server mu ich odmietne.

**Kto testerom byť nemôže:** konto správcu, tvoje vlastné konto a konto, ktoré vlastní projekty — pri konte je
napísané prečo. Vypnúť sa dá vždy.
