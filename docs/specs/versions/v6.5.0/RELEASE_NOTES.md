# v6.5.0

**Skúšač sa volá Tester.** Agent, ktorý skúša karty v UAT, sa vo všetkých textoch volá Tester UAT: tlačidlá „Spustiť
Testera“ a „Zastaviť Testera“, výsledky na kartách, tikety „Nefunguje v UAT“ aj pravidlá, ktoré agent dostáva. Jeho
kontá v NEX Manageri zákazníka sa pri ďalšom behu premenujú na „Tester UAT — správca“ a „Tester UAT — používateľ“.
Prepínač pri konte v Nastaveniach sa už nevolá „UAT tester“, ale „Prístup len do UAT“, aby sa nepletol s agentom.
Robí to isté ako doteraz: konto vidí len projekty v UAT, skúša a zapisuje výsledky, nič nenasadzuje do PROD ani
neakceptuje. (DEV-1086)

**Je vidieť, ktorú kartu Tester práve skúša.** Karta, ktorú Tester práve skúša, má stav „Skúša Tester“ aj vtedy, keď
už má výsledok z predošlého behu. Ostatné karty, ktoré ho v tomto behu ešte čakajú, majú stav „Čaká“. Predošlý
výsledok sa nestratí: po otvorení karty je napísaný, aj kto ho zapísal a kedy. (DEV-1084)

**Opakovaný beh nechá kartu, ktorú človek označil „Vyskúšané“.** Tester ju v ďalšom behu znova neskúša a jeho výsledok
ju neprepíše. Karty, ktoré človek označil „Nefunguje“, a karty bez výsledku skúša ďalej. (DEV-1085)

**Tester si odloží poslednú kontrolu karty na neskôr.** Keď sa niečo v aplikácii ukáže až o čas, napríklad pri
ďalšom spustení rozvrhu o celej hodine, Tester kartu odloží najviac o 75 minút. Medzitým skúša ďalšie karty, potom sa
ku karte vráti a dokončí ju výsledkom. Doteraz takú kartu nechal pre človeka. Na stránke UAT má odložená karta stav
„Tester sa vráti“. Po otvorení je napísané, o koľkej sa vráti a čo vtedy overí. Panel behu hovorí, dokedy čaká.
Nastavenia aplikácie, ktoré karta zmenila, ostanú, kým karta neskončí. Pri zastavení behu sa vrátia hneď. (DEV-1088)
