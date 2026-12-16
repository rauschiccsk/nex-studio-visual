# v5.44.0

**Kontrola tajomstiev pred uložením zmeny — v NEX Studio Visual aj v projektoch, ktoré stavia.** Každá zmena, ktorú
agent alebo človek ukladá do gitu projektu, prejde najprv kontrolou tajomstiev. Ak nesie heslo, kľúč či token,
uloženie sa zastaví a ukáže, v ktorom súbore a na ktorom riadku je — samotné tajomstvo nezobrazí. Doteraz ho zachytila
až automatická kontrola na GitHube, keď už bolo v histórii projektu aj na GitHube.

**Tá istá kontrola ako na GitHube.** Kontrola pred uložením používa ten istý nástroj (gitleaks) v tej istej verzii ako
automatická kontrola tajomstiev projektu na GitHube. Testovacia hodnota, ktorá tajomstvom nie je, sa zapíše do súboru
`.gitleaksignore` s dôvodom na riadku nad ňou — platí pre obe kontroly.

**Kedy ju projekt dostane.** Nový projekt pri založení. Projekt, ktorý kontrolu pred uložením už má, ju dostane pri
najbližšom povýšení šablóny aplikácií, pri prevode na šablónu a pri pridaní webového frontendu. Keď nástroj nie je
k dispozícii (napríklad bez siete pri prvom použití), uloženie sa zastaví s vysvetlením — kontrola sa nikdy ticho
nevynechá.
