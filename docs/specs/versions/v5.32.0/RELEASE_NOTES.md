# v5.32.0

**Lišta „Rozpracované“ drží poradie, v akom projekty vznikli.** Záložky sa už neposúvajú podľa stavu — každý projekt
ostáva na svojom mieste od založenia.

**Rozbehnutá skúška v UAT je v lište „Rozpracované“.** Keď počas skúšky so Sprievodcom odbehneš do iného projektu
(napríklad schváliť Vizuál), v lište ostane „Skúška <zákazník> · otestované N z M“. Klik ťa vráti na UAT toho projektu
a Sprievodca pokračuje na zmene, kde si skončil. „Zavrieť skúšku“ ho zavrie a z lišty zmizne.

**Každá aplikácia sa otvára vo svojej jednej karte.** Odkaz na aplikáciu (UAT, PROD, inštalácie, NEX Manager) nájde jej
kartu, ktorá je už otvorená, a neotvára novú pri každom kliku.

**Živý priebeh hovorí, čo agent práve robí.** Namiesto všeobecného „pracuje“ ukazuje, čo ťah robí: zostavuje kostru
plánu úloh, plánuje úlohy tretej funkcie zo siedmich (aj s jej názvom), programuje konkrétnu úlohu s číslom a názvom,
posudzuje Návrh — a keď ťah končí, čo odovzdáva.

**Zmenu štruktúry databázy schváli dohoda Staviteľa a Poradcu.** Manažér ju už nemusí schvaľovať sám: Poradca zmenu
posúdi, a keď súhlasí, stavba pokračuje a Manažér dostane správu, že štruktúru schválila dohoda. Keď Poradca nesúhlasí,
vráti zmenu Staviteľovi s dôvodmi. Manažérovi ostáva zmena, ktorá by zahodila existujúce údaje zákazníka.

**Rozhovor s agentom v aplikácii sa dá premenovať a zmazať — v každej aplikácii.** Staviteľ stavia rozhovory zo
šablóny (nex-app-kit v0.33.0) a Auditor vlastný zoznam rozhovorov neprijme. Správa človeka v rozhovore už nemá farbu
tlačidla a odmietnutá požiadavka na Claude sa nevydáva za výpadok.
