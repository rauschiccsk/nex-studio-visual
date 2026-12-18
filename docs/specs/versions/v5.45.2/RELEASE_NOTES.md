# v5.45.2

**Nastavenie, ktoré Manažér zmení pri zákazníkovi, sa pri nasadení zapíše aj do inštalácie, ktorá už beží.**
Formulár zákazníka hovorí, že nastavenia aplikácie platia v UAT aj PROD, ale nasadenie do existujúcej inštalácie
nechávalo hodnotu, ktorú inštalácia už mala. Nová hodnota sa tak dostala len do inštalácie, ktorá nastavenie ešte
nemala. Napríklad nový ročný kód predplatného Claude sa po „Nasadiť znova“ do jednej aplikácie dostal, do druhej nie
— tá ďalej bežala so starým, zrušeným kódom.

Odteraz nasadenie zapíše do inštalácie každé nastavenie, ktoré Manažér pri zákazníkovi zadal, a pri zákazníkovi
vymenuje tie, ktoré v inštalácii zmenilo — slovami z formulára, nikdy hodnotou. Nastavenie, ktoré Manažér nezadal
alebo nechal prázdne, a všetko ostatné, čo inštalácia má, ostáva, ako je. Platí to pre UAT aj PROD.
