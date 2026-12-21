# v5.45.5

**Skúšobné spustenie aplikácie nepokazí predpis aplikácie testovacou hodnotou.**
NEX Studio Visual pri skúšobnom spustení aplikácie dosadí za povinné hodnoty zákazníka testovaciu hodnotu, lebo ich
nemá kto zadať. Keď aplikácia takú hodnotu používa ako zdroj pripojenia úložiska a pre prázdnu hodnotu má vlastnú
náhradu, testovacia hodnota z nej urobila úložisko, ktoré predpis nepozná. Docker potom odmietol celý predpis skôr, než
sa spustil jediný kontajner, a kontrola po oprave neprešla, hoci aplikácia bola v poriadku. Odteraz takú hodnotu
skúšobné spustenie nevyplní a aplikácia beží tak ako v CI, s vlastnou náhradou. Hodnoty, ktoré aplikácia len
preposiela, dostanú testovaciu hodnotu ako doteraz.

**Po neúspešnej kontrole po oprave dostane Staviteľ jej výpis sám.**
Keď kontrola po oprave neprešla, NEX Studio Visual žiadalo Manažéra, aby agentovi napísal, čo s tým. Po stlačení
„Skús znova“ dostal Staviteľ len vetu z obrazovky, nie výpis kontroly, a príčinu nemal podľa čoho hľadať. Odteraz stačí
stlačiť „Skús znova“: výpis kontroly ide Staviteľovi spolu s vetou z obrazovky alebo s vlastným pokynom Manažéra. Keď
zlyhalo len sťahovanie, ostáva obyčajné opakovanie ako doteraz.
