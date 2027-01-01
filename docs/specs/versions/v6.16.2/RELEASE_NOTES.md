# v6.16.2

**Čo nasadenie do PROD pre preťažený Plane nestihlo, NEX Studio Visual dokončí sám.** Nasadenie do PROD uzavrie
tikety verzie aj starších verzií, ktoré obsahuje, a zmaže štítky dokončených verzií. Keď Plane odpovedal „príliš veľa
požiadaviek“, zostali tikety otvorené a štítky v Plane a stránka PROD ukázala pri každom z nich varovanie. Znova by
ich skúsilo až ďalšie nasadenie do PROD. Teraz sa nasadenie pri prvom odmietnutí zastaví a na stránke PROD povie, čo
ostalo, ako informáciu: netreba nič robiť. NEX Studio Visual to potom dokončí do pár minút, s odstupom medzi
požiadavkami, a namiesto tej vety napíše, čo a kedy dokončil. Rovnako dokončí aj tiket rýchlej opravy. Keď Plane
zlyháva inak než preťažením, skúša to s rastúcim odstupom. Až keď sa to nepodarí ani na ôsmy raz, povie na stránke
PROD, čo treba dokončiť ručne. Dokončí aj to, čo takto ostalo po skorších nasadeniach do PROD. (DEV-1344)

**Povýšená verzia má v gite značku svojho čísla.** Verzia povýšená na 1.0.0 pri prvom nasadení do PROD mala v gite
len značku pôvodného čísla, napríklad v0.3.1. Stránka PROD preto hlásila „Projekt nemá v gite značku verzie 1.0.0“ a
nastavenie inštalácie nevedela porovnať s verziou. Povýšenie teraz označí svoj commit značkou nového čísla a odošle
ju na GitHub. Povýšeným verziám, ktorým značka chýba, ju NEX Studio Visual doplní sám po štarte. (DEV-1345)
