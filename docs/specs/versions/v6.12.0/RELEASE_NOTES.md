# v6.12.0

**Tester UAT si pamätá schránku, ktorú aplikácia sťahuje.** Karta, ktorá poslala súbor e-mailom do schránky aplikácie
a prešla, ju zapíše pri inštalácii zákazníka. Každá ďalšia karta — v tom istom behu aj v neskorších — ju má v časti
Pošta a Tester na ňu pošle súbor bez hľadania na obrazovke nastavení; inú zadanú adresu pošle tiež, ale upozorní, že
aplikácia sťahuje inú schránku. Doteraz každá karta hľadala adresu znova a raz ju nenašla, hoci karta pred ňou na ňu
úspešne poslala. (DEV-1286)

**Aplikácia s vlastným schvaľovaním kont pripraví Testerove kontá sama.** Keď aplikácii nestačí konto šablóny (vlastné
schvaľovanie, členstvo, pozvánka), môže mať program `docs/specs/uat/tester_accounts.py`. NEX Studio Visual ho spustí
v backende inštalácie UAT hneď po založení Testerových kont — len v UAT, nikdy v PROD —, program kontá urobí platnými
podľa pravidiel aplikácie a karty sa dozvedia, čo urobil. Keď program zlyhá, beh Testera sa zastaví s vetou, ktorá
povie prečo. Pravidlá Staviteľa vysvetľujú, kedy taký program napísať. (DEV-1279)
