# v5.46.6

**Tester v UAT už zmení svoje „Nefunguje“ na „Vyskúšané“, keď sa chyba opraví.**
Skúška v UAT poznala, čo zapísal tester, podľa mena človeka, a porovnávala ho s menom konta. Tie sa nezhodnú nikdy,
preto tester nevidel tlačidlo „Zrušiť záznam“ ani pri vlastnom „Nefunguje“ a nemohol zrušiť ani vlastné
„Vyskúšané“. NEX Studio Visual teraz pozná vlastný záznam podľa konta. Karta so záznamom „Nefunguje“ navyše ponúka
políčko „Vyskúšané“ vedľa „Pripraviť tiket“ — testerovi aj Manažérovi. Zmenu, ktorá sa po „Nefunguje“ opravila, tak
zapíše ako vyskúšanú jedným klikom, aj keď „Nefunguje“ zapísal Manažér. Odložené ostáva rozhodnutím Manažéra
ako doteraz.
