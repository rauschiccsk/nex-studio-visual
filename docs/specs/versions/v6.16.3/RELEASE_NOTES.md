# v6.16.3

**Povýšená verzia má v Plane štítok svojho nového čísla.** Verzia povýšená na 1.0.0 pri prvom nasadení do PROD
nechala svojim tiketom štítok pôvodného čísla, napríklad „Verzia: NEX DualBook 0.9.3“. Tikety tak v Plane ukazovali
číslo, ktoré verzia už nemá. Upratovanie po nasadení do PROD hľadalo štítok nového čísla, nenašlo ho, a štítok
pôvodného čísla ostal v Plane natrvalo. Teraz NEX Studio Visual do minúty po povýšení premenuje štítok na nové číslo.
Keď je verzia už v PROD a žiadny jej tiket nečaká, štítok zmaže. Urobí to aj pri verziách povýšených skôr. (DEV-1346)

**Dokončené nasadenie nenesie v zázname zvyšok práce v Plane.** Keď NEX Studio Visual dokončil v Plane, čo nasadenie
do PROD nestihlo, ostala v zázname nasadenia prázdna hodnota iného druhu než pri nasadeniach, po ktorých nič neostalo.
Záznam sa tak pri hľadaní nedokončenej práce javil ako nedokončený. Teraz je v oboch prípadoch rovnaký a šesť
záznamov z verzie 6.16.2 sa opraví pri nasadení. (DEV-1347)
