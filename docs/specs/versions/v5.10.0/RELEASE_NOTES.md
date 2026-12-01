# v5.10.0

**Čo zákazníkovi chýba, vypýta NEX Studio Visual priamo pri nasadení.** Riadok zákazníka na stránke UAT aj PROD vopred
povie, ktoré povinné nastavenia mu chýbajú. Ich polia sú hneď v riadku — rovnaké ako v sekcii Zákazníci, tajomstvá
skryté — a tlačidlo „Uložiť a nasadiť“. Sekciu Zákazníci kvôli tomu otvárať netreba a Sprievodca v kroku UAT a PROD
povie, komu čo doplniť.

**Prepojenie dvoch aplikácií toho istého zákazníka doplní NEX Studio Visual samo.** Keď jedna aplikácia volá druhú (NEX
Finance číta NEX DualBook), adresu a kľúč druhej aplikácie už nezadáva Manažér: NEX Studio Visual ich pri nasadení
vezme z jej inštalácie u toho istého zákazníka — pre UAT z UAT, pre PROD z PROD. Kým druhá aplikácia u zákazníka
v danom prostredí nebeží, riadok aj Sprievodca povedia, ktorú nasadiť najprv, a tlačidlo zavedie na jej stránku.
