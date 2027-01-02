# v6.17.1

**Hlásenie nasadenia už nepovie, ktoré premenné nová verzia doplnila do inštalácie.** Pri opakovanom nasadení sa
zobrazovala veta „Nová verzia potrebuje premenné, ktoré inštalácia nemala — doplnené: …“, v starších nasadeniach
dokonca ako žlté upozornenie. Manažér pritom nemá čo robiť: hodnotu premennej berie inštalácia z vlastného nastavenia
alebo z projektu a chýbajúca povinná hodnota pri zákazníkovi zastaví nasadenie ešte pred začiatkom. Veta sa nezobrazí
ani pri nových nasadeniach, ani pri tých, ktoré ju už majú uloženú. Doplnené premenné zapíše NEX Studio Visual do
záznamu backendu pre toho, kto hľadá príčinu chyby. (DEV-1368)
