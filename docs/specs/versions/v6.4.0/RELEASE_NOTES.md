# v6.4.0

**Skúšač UAT overí aj e-maily.** UAT má skúšobnú schránku pošty `uat-mailbox.icc.sk`. Prijme každý e-mail, ktorý
aplikácia v UAT pošle, a nikam ho nepošle ďalej, takže z UAT neodíde e-mail skutočnému človeku. Aplikácia sa k nej
pripojí šifrovane a overí jej certifikát; nič zvláštne na to nepotrebuje. Kontá Skúšača dostanú v každom behu vlastné
adresy v tejto schránke. Novým nástrojom Skúšač prečíta, čo na ne prišlo: od koho, komu, predmet, prílohy, odkazy a
text. Kartu s e-mailom tak overí celú. Keď karta chce v aplikácii nastaviť server pošty, Skúšač nastaví túto schránku.
NEX Studio Visual schránku spustí a udržiava sám pred každým behom Skúšača a po každom nasadení do UAT. Ľudia ju
otvoria na adrese https://uat-mailbox.icc.sk, len cez Tailscale. (DEV-1017)
