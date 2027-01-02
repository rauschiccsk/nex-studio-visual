# v6.18.0

**Keď Plane odmietne zápis pre preťaženie, NEX Studio Visual ho dokončí samo a nehlási ho.** Pri založení verzie,
pri zaradení tiketu do verzie či jeho vyradení a pri zrušení verzie sa tiket v Plane posunie do iného stĺpca, dostane
komentár a štítok verzie. Keď Plane odpovedal, že je práve preťažený, stránka to hlásila vetou „Plane je práve
preťažený … skús to o chvíľu znova“ pri každom tikete, hoci nebolo čo skúšať — zmena v NEX Studio Visual bola uložená.
Teraz si NEX Studio Visual nedokončené kroky zapamätá a do pár minút ich v Plane dokončí v poradí, v akom vznikli.
Komentár, ktorý Plane už prijal, nenapíše druhý raz. Iné odmietnutie Plane hlási ako doteraz. Tikety už založených
verzií, ktoré sa v Plane neposunuli, dokončí NEX Studio Visual hneď po nasadení tejto verzie. (DEV-1384)

**NEX Studio Visual posiela do Plane menej požiadaviek a rozkladá ich v čase.** Plane prijme od jedného kľúča len
obmedzený počet požiadaviek za minútu. Stĺpce, štítky a moduly Plane si NEX Studio Visual pamätá pár minút, tikety
modulu pri založení verzie prečíta raz a stĺpec so štítkom tiketu zapíše jedným zápisom. Označenie siedmich tiketov
na obrazovke Nová verzia tak pošle do Plane 18 požiadaviek namiesto 63 a založenie verzie so siedmimi tiketmi 43
namiesto 82. Keď je minútový limit vyčerpaný, požiadavka chvíľu počká, kým ju Plane prijme, a práca na pozadí nechá
polovicu limitu pre ľudí. (DEV-1384)

**Tiket, ktorý do verzie zaradí zadanie od Deda, dostane štítok verzie hneď.** Doteraz ho dostal len tiket zaradený
ručne; tiket zo zadania čakal, kým štítky zladí práca na pozadí. (DEV-1384)

**Hlásenie nasadenia už nepovie, ktoré premenné nová verzia doplnila do inštalácie.** Pri opakovanom nasadení sa
zobrazovala veta „Nová verzia potrebuje premenné, ktoré inštalácia nemala — doplnené: …“, v starších nasadeniach
dokonca ako žlté upozornenie. Manažér pritom nemá čo robiť: hodnotu premennej berie inštalácia z vlastného nastavenia
alebo z projektu a chýbajúca povinná hodnota pri zákazníkovi zastaví nasadenie ešte pred začiatkom. Veta sa nezobrazí
ani pri nových nasadeniach, ani pri tých, ktoré ju už majú uloženú. Doplnené premenné zapíše NEX Studio Visual do
záznamu backendu pre toho, kto hľadá príčinu chyby. (DEV-1368)
