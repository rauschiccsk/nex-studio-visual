# v5.50.0

**Tiket v Plane nesie štítok svojej verzie.** Keď Manažér zaradí tiket do verzie na záložke „Plane tikety“, dostane
tiket v Plane štítok zo skupiny „Verzia“ s menom aplikácie a číslom verzie, napríklad „Verzia: NEX DualBook 0.8.0“.
Ostatné štítky tiketu (typ, zodpovedný, druh práce) ostanú. Tikety v Plane sa tak dajú zoskupiť a filtrovať podľa
verzií a pri každom tikete je vidieť, ktorá verzia ho rieši — aj vtedy, keď verzia čaká v UAT na nasadenie do PROD.

**Štítok odchádza s verziou.** Vyradený tiket štítok stratí. Keď verzia nemá žiadny otvorený tiket — po nasadení do
PROD, po vyradení posledného tiketu alebo po zrušení verzie —, NEX Studio Visual jej štítok v Plane zmaže a tým ho
zloží zo všetkých jej tiketov naraz. Štítok verzie, ktorá je nasadená v PROD, ale jej tiket Plane pri nasadení
neuzavrel, ostáva, kým ho neuzavrie ďalšie nasadenie.

**Keď Plane štítok neprijme, zmena platí.** Zaradenie, vyradenie, nasadenie aj zrušenie verzie prebehnú a veta pri nich
povie, pri ktorom tikete sa štítok v Plane nezmenil.

**Tikety zaradené do verzií pred touto verziou** dostanú štítky jednorazovým doplnením
(`python -m backend.scripts.sync_version_labels`, bez `--apply` len vypíše, čo by zmenilo). To isté doplnenie opraví,
čo zlyhaný zápis do Plane nechal: tiketu bez štítku ho dá, cudzí štítok z tiketu zloží a štítok bez verzie zmaže.
