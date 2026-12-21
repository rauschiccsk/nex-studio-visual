# v5.46.3

**Nasadenie aplikácie už nemôže na chvíľu zastaviť NEX Studio Visual pre všetkých.**
Pred každým nasadením si NEX Studio Visual overí, že kód verzie je v repozitári projektu. Bežne to trvá zlomok sekundy,
no keby sa git zasekol, NEX Studio Visual by až 15 sekúnd neodpovedal nikomu. Odteraz sa pýta gitu bokom a medzitým
odpovedá každému ďalej. Stráž, ktorá také miesta hľadá v celom programe, ich odteraz nájde aj vtedy, keď je modul alebo
jeho funkcia zavedená pod iným menom.
