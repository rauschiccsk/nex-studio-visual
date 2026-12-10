# v5.35.0

**Projekty sa načítajú hneď.** Tabuľa projektov už nečaká na Plane ani na GitHub — karty prídu z NEX Studio Visual za
pol sekundy a počty tiketov a najnovšia šablóna sa na ne doplnia o chvíľu, ako zelené bodky inštalácií. Plane sa pýta
len na projekty, ktoré na tabuli vidíš, a naraz. Doteraz stránka čakala okolo desiatich sekúnd.

**Karta projektu sa lepšie číta.** Karty sú širšie, meno projektu je väčšie a nič na karte nie je menšie ako 13 bodov.
UAT a PROD toho istého zákazníka sú v jednom riadku — NEX Manager má štyri riadky namiesto ôsmich. Inštalácie, tikety
a čas zmeny sú obyčajný text bez rámikov; podklad majú len „čaká na teba“, „CI červené“ a štítok šablóny. Pruh vľavo
má farbu stĺpca: Nové biela, Vo vývoji modrá, Na testovaní žltá, V prevádzke zelená, Archív sivá. Farba projektu
ostáva pri jeho skratke.

**Špendlík je späť.** Na každej karte aj v každom riadku zoznamu je špendlík na pripnutie projektu, stále na očiach —
vyplnený pri pripnutom projekte.

**Počty sa píšu po slovensky aj na obrazovkách.** Kolá rozhovoru, ťahy, tokeny, verzie šablóny, navrhnuté nastavenia
a ďalšie počty idú cez jedno pravidlo — aj nula má správny tvar („0 dní“, nie „0 dni“). Sprievodca UAT píše pri jednej
staršej verzii „nesie aj verziu 2.0.0, ktorú … ešte neakceptoval“.

**Poradca nečíta osobné údaje v databáze UAT.** Mená, e-maily, telefóny, adresy, bankové účty, IČO a DIČ mu databáza
nevydá — čo prečíta, ide do Claude. Keď otázka taký údaj potrebuje, Poradca povie, že ho nevidí, a odpovie bez neho.
Platí hneď, bez nového nasadenia UAT.

**Každý nový commit prejde kontrolou tajomstiev.** Commit, ktorý nesie heslo, kľúč alebo token, kontroly na GitHube
zastavia — v NEX Studio Visual aj v projektoch: nový projekt ju dostane pri založení, doterajší pri najbližšom povýšení
šablóny. Výnimku (skúšobný kľúč) treba zapísať výslovne aj s dôvodom.
