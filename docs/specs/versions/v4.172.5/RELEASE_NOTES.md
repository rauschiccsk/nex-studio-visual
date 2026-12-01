# v4.172.5

**Povinná zmena hesla v NEX Manageri už nie je „pokazený vstup“.** Po nasadení na UAT skúša NEX Studio Visual vstup do aplikácie
za človeka, ktorý nasadzoval. Keď si mal tento človek v NEX Manageri zákazníka najprv zmeniť heslo, aplikácia ho
správne nepustila a NEX Studio Visual hlásilo, že je pokazený vstup a aplikáciu netreba odovzdávať používateľom. Teraz NEX Studio Visual tento
prípad pozná vopred a povie: „Vstup do aplikácie NEX Studio Visual neoverilo: používateľ … si má v NEX Manageri zákazníka najprv
zmeniť heslo…“ — aplikácia aj jej vstup sú pritom v poriadku.
