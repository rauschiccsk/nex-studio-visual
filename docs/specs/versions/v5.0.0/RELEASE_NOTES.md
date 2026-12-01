# v5.0.0

**NEX Studio Visual vedie a Staviteľ sa dohodne s Poradcom.** Nová verzia mení, ako sa NEX Studio Visual používa: Sprievodca ťa prevedie od
nápadu až po PROD, Staviteľ si otázky, Špecifikáciu aj plán vyrieši s Poradcom sám a ty rozhoduješ len to, čo je naozaj
tvoje. Skúšku v UAT robíš zmenu po zmene s Poradcom po ruke.

## Sprievodca v NEX Studio Visual

- Na Prehľade sú tlačidlá **Nová aplikácia** a **Úprava aplikácie** (s výberom aplikácie) — začnú cestu v Nápadoch.
- Nad každou obrazovkou je lišta Sprievodcu: celá cesta (Nápad › Aplikácia alebo Nová verzia › Príprava › Návrh ›
  Vizuál › Programovanie › Verifikácia › UAT › PROD), krok, na ktorom stojíš, jedna veta, čo urobiť, a **Pokračovať**
  na správnu obrazovku so správnym projektom a verziou. Keď je krok hotový a si na jeho obrazovke, otvorí ďalšiu sama.
- Kde cesta stojí, NEX Studio Visual číta zo svojich záznamov — nápad, stavba, nasadenia, akceptácia; cestu drží okno, ako výber
  projektu.

## Dohoda Staviteľa a Poradcu

- Pri kontách so zapnutou dohodou (Nastavenia → Používatelia → **Dohoda Staviteľa a Poradcu**) idú otázky Staviteľa
  (vo všetkých fázach, aj pri programovaní), schválenie Špecifikácie a schválenie plánu najprv **Poradcovi**. Poradca
  odpovie s dôkazom, Staviteľ jeho odpoveď vyhodnotí a keď nesúhlasí, vráti mu ju s dôvodom.
- Ty rozhoduješ len to, čo smie rozhodnúť iba Manažér — rozšírenie rozsahu za zadanie, obchodné pravidlá zákazníka,
  peniaze, mazanie údajov, prístupy —, a to, na čom sa nedohodnú ani po **počte kôl** z Nastavení → Systém (predvolene
  5). Vtedy vidíš na karte návrh Staviteľa aj Poradcu a prečo je rozhodnutie tvoje.
- Celý ich rozhovor je v **Riadiacom centre** — odpovede Poradcu sú v rozhovore modrou. Keď schvália Špecifikáciu,
  dostaneš správu a stavbu môžeš kedykoľvek vrátiť **Späť do Prípravy**. Vizuál a skúška v UAT ostávajú tvoje.
- Hromadné schvaľovanie súhrnu je preč — jeho miesto zaujala dohoda.

## Skúška v UAT so Sprievodcom

- Na záložke UAT je **Skúšať so Sprievodcom**: návod verzie po jednej zmene — obrazovka, údaje, kroky, čo sa má stať,
  **Otvoriť v UAT**, **Funguje** a **Nefunguje**.
- Pri „Nefunguje“ napíšeš, čo sa stalo, a NEX Studio Visual sa hneď spýta Poradcu, ktorý pozná verziu, zákazníka aj zmenu: povie,
  či je to chyba, nejasný návod alebo očakávané správanie, a navrhne tiket. Snímku obrazovky môžeš priložiť.
- Súhrn na konci ťa dovedie k **Akceptovať**, alebo k oprave.

## Jedno konto, viac stavieb

- Pás **Rozpracované** hore ukazuje všetky rozpracované verzie s farbou podľa toho, kto je na ťahu; klik ťa prenesie do
  stavby.
- Každé okno prehliadača drží svoj projekt a verziu — v dvoch oknách môžeš viesť dve stavby naraz; konzola agenta patrí
  stavbe, nie celému kontu.

## Ďalšie zmeny

- **Nápad presunieš na iné konto** (správca) aj s rozhovorom s Projektantom; presun ostáva zapísaný.
- **Podklady z internetu** v odpovedi Poradcu: pod odpoveďou vidíš, či sa súbor sťahuje, je stiahnutý (aj s veľkosťou)
  alebo prečo nie — aj po obnovení stránky.
- **Kľúč NEX Knowledge** si NEX Studio Visual pri nasadení vypýta samo od NEX Knowledge toho istého zákazníka a prostredia; karta
  zákazníka sa naň už nepýta. Kľúč, ktorý NEX Knowledge prijíma, sa nikdy nemení. (Potrebuje NEX Knowledge 1.2.0.)
- **Prevzatý projekt** hovorí, čo prevzatie zámerne vynechalo, ako informáciu, vymenuje vlastné kontroly projektu a
  záznam potvrdíš jedným klikom.
- Plánovaná verzia má na karte **Otvoriť →**, **Zrušiť verziu** je červené, hlásenie nasadenia má celé znenie po
  rozbalení.
- Šablóna aplikácií **nex-app-kit 0.25.0**: okno aplikácie spustenej z NEX Managera si pamätá, kde si ho nechal, a web
  aplikácie má ponuku zo šablóny. Aplikácie to dostanú povýšením šablóny pri novej verzii.
