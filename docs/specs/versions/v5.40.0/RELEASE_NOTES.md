# v5.40.0

**Návod na skúšku v UAT je vykonateľný krok za krokom.** Karta návodu teraz hovorí, ako pripraviť údaje — riadkami
„Príprava:“ (kroky na obrazovkách aplikácie) a „Súbor: skuska/…“ (súbor zo skúšobnej sady verzie). Verifikácia
nepustí kartu, ktorá má testovacie údaje a nepovie, ako ich získať, kartu s krokom mimo obrazovky (server, terminál,
záznam servera, vypnutie prihlásenia nástroja AI), kartu so súborom, ktorý v sade nie je, ani kartu, ktorá menuje
tlačidlo, aké obrazovky aplikácie nemajú. Audítor k tomu posúdi, či je tlačidlo naozaj na obrazovke, kam karta posiela,
a či texty aplikácie pre človeka menujú tlačidlá presne.

**Pred skúškou prehľad prípravy, pri karte jej príprava a súbory na stiahnutie.** Skúška so Sprievodcom ukáže na
začiatku, ktoré zmeny potrebujú údaje a ako ich pripraviť, a ponúkne celú skúšobnú sadu verzie naraz. Každá karta má
pred krokmi časť „Najprv priprav“ a svoje súbory jedným klikom — v skúške aj v paneli „Čo otestovať“. Skúšobnú sadu
pripravuje agent spolu s návodom.

**Karta čaká na svoj deň a nahradená karta sa neponúka.** Zmena, ktorá sa dá vyskúšať až od určitého dňa (napríklad
uzávierka DPH za december od 1. 1. 2027), čaká a v ten deň sa ponúkne. Karta staršej verzie, ktorú zmenila novšia
verzia („Nahrádza: …“ v jej návode alebo v poznámke projektu `docs/specs/UAT_NAHRADY.md`), sa neponúka a prijatie ju
nežiada. Zmena, ktorá sa skúša len pri aktualizácii zo staršej verzie, čaká na nasadenie ako zmena pri nasadení.

**Verifikácia upozorní na starý zámok nástroja AI.** Keď aplikácia zamyká staršiu verziu Claude Code, než na ktorej
beží NEX Studio Visual, výsledok Verifikácie to povie jednou vetou — stavbu to nezastaví.
