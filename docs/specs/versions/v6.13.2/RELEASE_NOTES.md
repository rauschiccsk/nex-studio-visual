# v6.13.2

**Tiket, ktorý hotová verzia nevyriešila, sa vráti do Todo a ponúkne sa do ďalšej verzie.** Keď Tester UAT alebo
človek na stránke UAT nájde kartu znova nefunkčnú a jej otvorený tiket je pri hotovej verzii, ktorú UAT zákazníka
nesie, NEX Studio Visual tiket z tej verzie vyradí — ako tlačidlo „Vyradiť z verzie“. Tiket sa vráti do Todo
s komentárom, ktorá verzia ho nevyriešila, kto a kedy kartu našiel nefunkčnú a vo ktorej verzii u ktorého zákazníka;
štítok verzie z neho zmizne. Pri „Nová verzia“ a na karte „Plane tikety“ sa znova ponúkne a nasadenie do PROD ho
nezatvorí. To isté platí pre kartu, ktorej stále chýba príprava, a pre Testera, ktorý sa do aplikácie stále nedostane.
Tiket pri verzii, ktorá ešte nie je hotová alebo ešte nie je v UAT zákazníka, na svoju verziu čaká. Tiket, ktorý už
zavrelo nasadenie do PROD, je vyriešený — kartu nájdenú znova nefunkčnú Tester zapíše do nového tiketu. Doteraz
v NEX Knowledge Tester dvakrát zapísal nefunkčnú kartu k tiketu verzie 1.6.1, tiket sa pri novej rýchlej oprave
neponúkol a nasadenie verzie 1.6.2 do PROD by ho zavrelo. (DEV-1291)

**Tiket, ktorý zavrelo nasadenie do PROD, hoci ho verzia nevyriešila, sa po vrátení do práce dá zaradiť do novej
verzie.** Keď človek takýto tiket v Plane vráti medzi otvorené (Todo, Backlog…), karta „Plane tikety“ aj „Nová
verzia“ ho znova ponúknu. Zaradením do novej verzie sa starý odkaz zruší a tiket dostane komentár a štítok novej
verzie. Tiket, ktorý ostal v Done, ostáva pri verzii, ktorá ho vyriešila. Doteraz nasadenie NEX Inbox 2.5.2 zavrelo
tiket o povýšení nástroja Claude Code ako vyriešený vo verzii 2.5.0, ktorá ho nevyriešila, a NEX Studio Visual ho po
vrátení do Todo odmietal: „Tiket už rieši verzia v2.5.0.“ (DEV-1294)
