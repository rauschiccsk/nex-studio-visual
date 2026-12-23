# v5.47.0

**Nastavenie zákazníka môže mať pre PROD vlastnú hodnotu.** Doteraz platila každá hodnota, ktorú Manažér zadal
zákazníkovi v sekcii Zákazníci, rovnako v UAT aj v PROD. NEX DualBook pre MÁGERSTAV má napríklad dvanásť adries
serverov NEX Genesis, ktoré existujú len pri UAT, a nasadenie do PROD by dostalo tie isté adresy. Teraz má každé
nastavenie pod poľom vetu, kde jeho hodnota platí, a odkaz „Iná hodnota pre PROD“. Odkaz otvorí druhé pole s hodnotou
len pre PROD a hodnota nad ním potom platí len v UAT. Odkaz „Rovnaká ako v UAT“ vlastnú hodnotu pre PROD zruší
a nastavenie znova platí rovnako v oboch prostrediach. Zákazníkom, ktorí vlastnú hodnotu pre PROD nemajú, sa nič
nemení.

**Prázdna hodnota pre PROD nastavenie v PROD vypne.** Keď Manažér otvorí hodnotu pre PROD a nechá ju prázdnu,
aplikácia v PROD toto nastavenie nedostane a správa sa, akoby ho nemala. Ak ho inštalácia v PROD má z predošlého
nasadenia, najbližšie nasadenie ho z nej odstráni a povie to. Povinné nastavenie vypnuté v PROD zastaví nasadenie do
PROD, do UAT nie. Zoznam zákazníkov naň upozorní, riadok zákazníka na stránke PROD ho vypýta a hodnota, ktorú tam
Manažér zadá, sa uloží len pre PROD.

**Tajomstvá ostávajú skryté.** Aj tajné nastavenie, napríklad kľúč k rozhraniu, môže mať vlastnú hodnotu pre PROD.
Uloží sa do trezoru a formulár ukáže len „uložené“. Prázdne pole uloženú hodnotu nemení. Keď Manažér zákazníka
odstráni, z trezoru zmiznú všetky jeho tajomstvá, aj tajné nastavenia, ktoré tam doteraz zostávali.

**Nasadenie, Sprievodca aj Poradca berú hodnotu prostredia, do ktorého sa nasadzuje.** Kontrola pred nasadením,
riadok zákazníka na stránkach UAT a PROD aj Sprievodca počítajú s hodnotou daného prostredia. Poradca pri nastavení
povie aj jeho hodnotu pre PROD a čo by zastavilo nasadenie do UAT a čo nasadenie do PROD.
