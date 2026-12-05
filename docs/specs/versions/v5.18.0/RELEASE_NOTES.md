# v5.18.0

**Čo je u každého zákazníka rovnaké, skúšaš v UAT len raz.** Návod na skúšku pri každej zmene povie, či je rovnaká
pre všetkých zákazníkov (ten istý kód), alebo závisí od zákazníka — a prečo (jeho údaje, nastavenie inštalácie,
prepojenia, prenos jeho starých záznamov). Zmenu rovnakú pre všetkých, ktorú si u jedného zákazníka označil
„Vyskúšané“, ukáže UAT u ostatných ako „✓ Overené u … — rovnaké pre všetkých zákazníkov“: počíta sa ako vyskúšaná
a Skúška so Sprievodcom ju preskočí. Ak si ju niekde označil „Nefunguje“, nefunguje u všetkých. U každého ďalšieho
zákazníka tak skúšaš len to, čo závisí od neho. Akceptácia povie, koľko zmien bolo overených u iného zákazníka.
Platí pre verzie, ktorých návod to už hovorí; staršie návody (aj NEX Manager 1.8.0) sa skúšajú u každého ako doteraz.
