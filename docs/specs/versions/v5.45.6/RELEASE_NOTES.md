# v5.45.6

**Skúška nasadenia rozumie pripojeniu priečinka, ktorý určuje premenná s náhradou.**
Aplikácia môže pripojiť priečinok podľa hodnoty zákazníka a pre prázdnu hodnotu mať vlastnú náhradu. Zápis takého
pripojenia má dvojbodku aj vo vnútri premennej. Skúška nasadenia vo Verifikácii ho rozdelila na prvej dvojbodke, Docker
odmietol cestu, ktorá z toho vznikla, a Verifikácia to označila za chybu aplikácie, hoci aplikácia bola v poriadku.
Odteraz zápis pripojenia číta NEX Studio Visual na jednom mieste a dvojbodka vo vnútri premennej ho nerozdelí. Platí to
pre skúšku nasadenia aj pre kontrolu úložiska pri nasadení novej verzie.

**Poradca v dohode so Staviteľom vidí aj technický detail karty.**
Karta rozhodnutia nesie v technickom detaile výpis neúspešnej kontroly. Poradca v dohode so Staviteľom dostal kartu
bez neho a usúdil, že zlyhanie nemá výpis. Odteraz dostane kartu so všetkým, čo vidí Manažér, aj so zdôvodnením
odporúčania.

**Kontrola návodu na skúšku v UAT pozná nápisy, ktoré rám kreslí z manifestu aplikácie.**
Názvy kategórií nastavení, položky ľavého panela a role AI kreslí rám šablóny zo súboru manifestu aplikácie, ktorý
leží vedľa zdrojových kódov obrazoviek. Kontrola ich nehľadala a zastavila kartu, ktorá ich menovala presne tak, ako sú
na obrazovke. Odteraz číta aj súbory, ktoré si kód obrazoviek načítava zvonka priečinka zdrojov.
