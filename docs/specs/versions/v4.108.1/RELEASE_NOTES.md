# v4.108.1

**Návrat na predošlú verziu po zlyhanom ostrom nasadení číta pri aplikáciách na šablóne aj záznam migrácií
šablóny.** Aplikácia na šablóne má dva záznamy migrácií — svoj a šablóny. NEX Studio Visual 4.108.0 porovnávalo len prvý, takže
keby šablóna stihla zmeniť svoje tabuľky a migrácia aplikácie potom zlyhala, spustilo by predošlú verziu nad zmenenou
databázou. Teraz porovnáva oba a pri zmene ktoréhokoľvek nič nespúšťa.
