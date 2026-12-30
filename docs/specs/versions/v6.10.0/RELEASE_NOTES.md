# v6.10.0

**V UAT sú len karty, ktoré sa dajú vyskúšať teraz.** Karta, ktorú nahradila novšia karta alebo veta v poznámke
projektu, zo zoznamu zmizne a neráta sa do akceptácie ani do horného pásu. Otvorená nová karta povie, ktorú starú
nahrádza („Nahrádza kartu … z verzie … — tá sa už neskúša.“). Karty, ktoré sa skúšajú až pri nasadení do PROD, sú na
konci zoznamu v sivej časti „Skúša sa pri nasadení na PROD“, bez tlačidiel a bez počítania. (DEV-1124)

**„Akceptovať“ až keď je v UAT všetko zelené.** Kým nie je každá karta vyskúšaná, tlačidlo je zašednuté a pod ním stojí
veta, čo chýba — napríklad „zostáva 3 z 4: nefunguje 1, neotestované 2“. Karta rovnaká pre všetkých zákazníkov, ktorá je
zelená u iného zákazníka, sa ráta. Horný pás pri akceptovanej verzii povie, prečo ešte nemôže do PROD — napríklad
„Akceptované · čaká na NEX DualBook v PROD“. Akceptácie spred tejto verzie ostávajú. (DEV-1130)

**Karty ukazujú celý text.** Krok či veta „Očakávané“, ktorá je v návode zalomená do ďalšieho riadku, sa už nestratí —
karta na stránke UAT aj Tester UAT dostanú celý text. (DEV-1121)

**Tester UAT skúša naraz rôzne aplikácie jedného zákazníka.** Každý projekt má v UAT vlastné kontá Testera, takže behy
si heslá neprepíšu. Beh čaká len na beh tej istej aplikácie alebo aplikácie, od ktorej závisí, a povie prečo —
napríklad „čaká — beží NEX Knowledge 1.0.0, z ktorej NEX Inbox číta“. Beh NEX Managera ide u zákazníka sám. (DEV-1126)

**Karta, ktorej chýbajú skúšobné údaje, založí tiket projektu.** Pri karte, ktorú Tester UAT nechá človeku, je vidieť aj
druh dôvodu — chýbajú údaje či súbor, napojenie, zariadenie alebo iný. Keď chýbajú údaje či súbor, Tester založí tiket
projektu „Chýba príprava v UAT“ s tým, čo chýba a ako to projekt pripraví; keď karta zozelenie, tiket sa uzavrie sám.
(DEV-1129)

**Tiket od Testera menuje verziu, ktorá v UAT beží.** Pri karte prenesenej zo staršej verzie dodá aj to, z ktorej
pochádza — „vo verzii 1.12.1 (karta zo sprievodcu verzie 1.10.0)“. (DEV-1119)

**Tester UAT sa pri webovom projekte prihlási do administrácie.** Beh projektu s verejným webom sa už nezastaví pred
prvou kartou na prihlásení. (DEV-1131)

**Tester UAT smie kopírovať do schránky a meniť polohu a veľkosť okna.** Karty, ktoré niečo skopírujú, alebo karty
o okne, ktoré si pamätá polohu a veľkosť, už nemusia ostať človeku. (DEV-1132)

**„Otvoriť aplikáciu“ v riadku zákazníka otvorí aplikáciu v jej jednej karte prehliadača.** Druhé kliknutie prepne na
kartu otvorenú predtým, na stránke UAT aj PROD; pri webovom projekte má každá časť svoju kartu. (DEV-1135)

Súbežné skúšky NEX Studio Visual na jednom stroji si už nezmažú databázy. (DEV-1116)
