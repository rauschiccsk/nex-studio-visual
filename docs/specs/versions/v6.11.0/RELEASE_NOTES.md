# v6.11.0

**Skúšobný poštový server pre UAT.** NEX Studio Visual drží pre inštalácie UAT na tomto stroji poštový server, ktorý
prijme každý e-mail a vydá ho cez IMAP ktorejkoľvek schránke — aplikácia si z neho poštu stiahne rovnako ako v ostrej
prevádzke, a nič z neho neodíde von. Server je len vo vnútornej sieti, bez stránky a bez adresy zvonku;
NEX Studio Visual ho spustí pri nasadení do UAT aj pred behom Testera UAT. Aplikácia, ktorá v nastaveniach označí svoj poštový
server značkou „@uat-mail“, dostane v UAT tento server (a pre odosielanie skúšobnú schránku UAT); v PROD ostane
skutočný server zákazníka. (DEV-1128)

**Tester UAT pošle súbor z karty e-mailom.** Karta, ktorá žiada poslať e-mail s prílohou do schránky, ktorú aplikácia
v UAT sťahuje, sa už nemusí nechať človeku: Tester pošle súbor karty na adresu schránky, ako ju ukazuje aplikácia, a
potom stlačí jej tlačidlo načítania. Posiela len na skúšobný poštový server UAT. (DEV-1128)

**Staviteľ vie o poštovom serveri UAT.** Jeho pravidlá vysvetľujú značku „@uat-mail“, takže aplikácia, ktorá sťahuje
alebo posiela poštu, ju dostane už pri stavbe. Strop pokynov agentov je 70 000 znakov; pravidlá sa neskracujú.
(DEV-1242)
