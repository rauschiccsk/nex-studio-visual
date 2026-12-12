# v5.39.0

**Aplikácie volajú AI len cez šablónu, ktorá chráni údaje.** Šablóna aplikácií od verzie 0.36.0 pred každou otázkou do
AI nahradí mená ľudí a firiem, rodné čísla, čísla účtov, e-maily, telefóny, IČO, DIČ a heslá značkami a odpoveď vráti
so skutočnými hodnotami; tabuľka značiek ostáva v databáze aplikácie. Staviteľ má v pokynoch, že aplikácia volá AI len
cez túto cestu a v manifeste vymenuje stĺpce s chránenými údajmi. Pri aplikácii na šablóne od 0.36.0 Audítor vlastné
volanie AI mimo šablóny, výnimku bez dôvodu a nevymenované chránené stĺpce hodnotí ako blokujúci nález; pri aplikácii
na staršej šablóne je vlastné volanie len poznámka pre najbližšie povýšenie šablóny, rozbehnuté stavby tak nezastaví.
