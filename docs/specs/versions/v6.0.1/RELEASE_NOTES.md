# v6.0.1

**Neúspešná skúška vydania povie, ktorá kontrola zlyhala.** Keď skúška vydania vo Verifikácii neprešla,
NEX Studio Visual si doteraz z jej výpisu zapamätalo len posledných 400 znakov. Projekt, ktorého skúška po chybe
vypisuje záznamy svojich služieb, tak mal v zázname len tie záznamy — Manažér, Auditor ani Staviteľ nevideli, čo sa
pokazilo. Záznam teraz nesie riadky, ktoré hovoria, čo zlyhalo, vybrané rovnako ako pri overení opravy na GitHube;
riadky s výsledkom kontroly okolitý šum nikdy nevytlačí. Celý výpis poslednej skúšky každého projektu ostáva v
NEX Studio Visual a Auditor dostane v zadaní, kde ho nájde. Skúška zastavená pre čas alebo strážcom disku už nezahodí,
čo dovtedy vypísala. (DEV-989)

**Auditor vie, koľko má času, a ťah, ktorý strop preruší, sa skončí verdiktom.** Zadanie Verifikácie povie Auditorovi,
ako dlho smie jeho ťah bežať, a charta mu nedovolí spustiť celú skúšku vydania či inú dlhú prácu, ktorá by zabrala viac
než polovicu zvyšného času — pustí len časť, ktorá zlyhala. Keď mu čas aj tak vyprší, NEX Studio Visual ho nezahodí: tú
istú reláciu ešte raz krátko zobudí, aby dal verdikt z toho, čo stihol zistiť, a čo overiť nestihol, uvedie ako nález.
Manažér o tom dostane správu. Až keď verdikt nepríde ani potom, Verifikácia sa zablokuje ako doteraz. Dôvod: Auditor
Shopping Assistant 0.1.0 spustil skúšku, ktorá trvá takmer dve hodiny, v ťahu so stropom dvoch hodín, a po jeho uplynutí
sa všetko, čo zistil, stratilo. (DEV-990)
