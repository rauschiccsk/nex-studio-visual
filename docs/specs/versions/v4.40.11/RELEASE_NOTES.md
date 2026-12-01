# v4.40.11

Nasadenie na server zákazníka je hotové — NEX Studio Visual tam teraz zapíše aj popis inštalácie.

**Dovtedy ho písalo len u seba.** Poistka, ktorá porovnáva popis NEX Studio Visual s tým na cieľovom serveri, preto našla rozdiel pri každom nasadení a zastavila ho — s radou „najprv prevezmi inštaláciu", hoci prevzatie práve prebehlo. NEX Studio Visual tak zacyklilo samo seba a na server zákazníka sa nedalo nasadiť vôbec.

**Teraz popis aj nastavenia putujú tam, kde aplikácia beží.** Súbor na serveri zákazníka je totiž to, čo vidí každý, kto sa naň pozrie; keby starol, budúca ručná oprava by vychádzala z nesprávneho popisu — presne ten incident, ktorý sa nám stal.

**Heslá sa pri tom čítajú zo servera zákazníka, nie z kópie u nás.** Keby sa vzali od nás, aktualizácia by prepísala heslo k databáze zákazníka jeho starou verziou a on by sa k vlastným dátam nedostal. Obsah nastavení pritom putuje skrytým kanálom, nie v texte príkazu, ktorý na cudzom stroji vidia aj ostatní.

**A do ručne písanej inštalácie na cudzom serveri sa ďalej nezapisuje** — bez vedomého prevzatia. Tá istá ochrana, aká doteraz platila len pre inštalácie u nás.
