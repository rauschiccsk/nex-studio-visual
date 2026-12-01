# v5.7.1

**Pracovné súbory Staviteľa už nebránia založiť verziu.** Staviteľ si pracovné kópie (napríklad stiahnuté knižnice)
odkladá v priečinku `private/` projektu. NEX Studio Visual ho doteraz vyradilo z gitu len vtedy, keď si do projektu priložil
súbor, takže sa priečinok mohol ukázať ako „neuložená zmena“ — a „Uložiť“ by ho bolo uložilo do repozitára, „Zahodiť“
zmazalo. Teraz NEX Studio Visual priečinok `private/` drží mimo gitu pri každom projekte: pred každou prácou Staviteľa aj pri
kontrole, uložení a zahodení neuložených zmien. Nič z neho sa neuloží ani nezmaže.

**Hlásenie neuložených zmien hovorí správne podľa počtu.** „Projekt má 1 zmenu, ktorá nebola uložená“ s tlačidlom
„Uložiť ju“; „3 zmeny“ či „7 zmien, ktoré neboli uložené“ s tlačidlom „Uložiť ich“.
