# v5.16.1

**Živý náhľad sa po preinštalovaní knižníc spustí znova sám.** Keď Staviteľ vo Vizuáli nanovo nainštaluje knižnice
projektu, kým živý náhľad beží, náhľadu zmiznú súbory, z ktorých štartoval, a sám sa z toho nespamätá. Doteraz to NEX
Studio Visual nespoznalo, ak išlo o tie isté verzie knižníc: náhľad použilo ďalej, ohlásilo „Vizuál je pripravený“
a Manažér našiel náhľad s chybou. Teraz NEX Studio Visual porovná čas inštalácie knižníc so štartom náhľadu a náhľad,
pod ktorým sa knižnice inštalovali, spustí znova samo — na konci ťahu Staviteľa aj pri kontrole stavu v Riadiacom
centre. Náhľad bez takej inštalácie beží ďalej ako doteraz.
