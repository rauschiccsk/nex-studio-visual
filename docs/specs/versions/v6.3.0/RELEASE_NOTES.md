# v6.3.0

**Skúšač UAT vyskúša karty, ktoré doteraz nechával človeku.** Po rozbore behov u MÁGERSTAVu a v Chat Desku sa
Skúšač naučil päť nových vecí. Prečíta súbor, ktorý aplikácia ponúkne na stiahnutie: text celý, pri inom súbore povie
jeho druh a veľkosť (DEV-1069). V okne na výber priečinka vyberie skúšobný priečinok a vie v ňom pripraviť súbor
(DEV-1070). Kartu, ktorá menuje Firefox, skúša vo Firefoxe, za tou istou hradbou (DEV-1071). Rozhranie aplikácie zavolá
s kľúčom inštalácie UAT a samotný kľúč pritom nikdy neuvidí (DEV-1074). Údaje, ktoré obrazovky nevytvoria, napríklad
skončené obdobie DPH, pripraví pred kartou program zo skúšobnej sady verzie. Agent, ktorý píše návod na skúšku, ho
napíše a záložka UAT pri karte povie, že údaje pripraví program (DEV-1075).

**Skúšač necháva prostredie zákazníka tak, ako bolo.** Nastavenia skúšanej aplikácie, ktoré karta zmenila, vráti NEX
Studio Visual po karte sám, nech karta skončí akokoľvek. Zmena, ktorú medzitým urobil človek, ostáva. NEX Manager
zákazníka Skúšač pri skúške inej aplikácie nemení; smie v ňom len čítať, prihlásiť sa, otvoriť aplikáciu a pripraviť
svoje dve kontá. (DEV-1002)

**Zatvorené dvere zastavia beh jednou vetou.** Pred prvou kartou sa Skúšač dostane do aplikácie tak ako človek, obomi
kontami. Keď to nejde, beh skončí jednou vetou s príčinou a s jedným tiketom, nie desiatkami kariet „Nefunguje“.
Rovnako sa zastaví, keď sa dvere zatvoria počas behu. (DEV-1067)

**Panel Skúšača hovorí ľudskou rečou.** Na stránke UAT je ten istý panel ako „Živá aktivita agenta“ v Riadiacom
centre. Každý krok sa v ňom píše slovenskou vetou, napríklad „klikne na tlačidlo Otvoriť pri BAV-2026-01-00012“,
nie príkazom prehliadača. Panel sa posúva len vo svojom okne, nie celá stránka. (DEV-1037)

**Skúšač ide po stránke zhora nadol.** Prenesené karty skúša v tom poradí, v akom ich stránka UAT čísluje. Panel
povie číslo karty zo stránky aj poradie v behu, takže už nevyzerá, že karty preskakuje. (DEV-1039)

**Horný pás projektov ukazuje krok a kto je na rade.** Namiesto farebnej bodky má každý projekt ikonu kroku, na
ktorom stojí (Návrh, Programovanie, Skúška v UAT…), a znak, či agent pracuje, Skúšač skúša, alebo projekt čaká na
teba. (DEV-1038)

**Opravy okolo skúšky v UAT.**
- Dva behy Skúšača na tej istej skúšobnej inštalácii sa už nespustia naraz; druhý povie, ktorý beh tam práve beží.
  Predtým si navzájom prepísali heslá kont a druhý zlyhal na prihlásení. (DEV-1063)
- Karta prenesená zo staršej verzie dostane súbory zo skúšobnej sady svojej verzie. (DEV-1064)
- Nový výsledok „Pre človeka“ prepíše starší „Nefunguje“ zo skoršieho behu; výsledok človeka ostáva vždy. (DEV-1065)
- Stránka UAT, ktorá bola v pozadí, ukáže aktuálny stav kariet hneď, keď sa na ňu vrátiš. (DEV-1066)
- Chyba návodu iného projektu už neostane na stránke UAT po prepnutí projektu. (DEV-1041)
- Aplikácia nasadená v UAT skôr než NEX Manager zákazníka sa po jeho nasadení pomenuje. Riadok na stránke UAT to
  hovorí, kým ju nenasadíš znova tlačidlom v tom istom riadku. (DEV-1068)
