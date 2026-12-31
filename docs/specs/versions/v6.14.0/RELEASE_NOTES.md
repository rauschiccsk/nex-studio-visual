# v6.14.0

**UAT má skúšobný Plane.** Karty, ktoré chcú prepojenie aplikácie na Plane, už nečakajú na človeka. NEX Studio Visual
má na tomto stroji skúšobný Plane UAT, ktorý aplikácii odpovedá ako Plane: projekty, stavy, štítky, tikety a komentáre.
Do žiadneho skutočného Plane nesiaha. Každá inštalácia v UAT v ňom má vlastný pracovný priestor s projektom „Skúšky UAT“
(tikety `SKUS-1`, `SKUS-2`, …) a vlastný kľúč, ktorý otvorí len ten priestor. Tester UAT dostane v každej karte, ktorá
menuje Plane, adresu, pracovný priestor, projekt a kľúč. Zadá ich v aplikácii tak, ako ich zadáva človek, aj keď karta
menuje skutočný Plane. Čo aplikácia v Plane naozaj založila či zmenila, overí nástrojom `plane`. Kľúč v zázname behu
nikto neuvidí. Skúšobné tikety tak nikdy neskončia v skutočnej evidencii a nikto nemusí na skúšky zadávať kľúč.
(DEV-1304)
