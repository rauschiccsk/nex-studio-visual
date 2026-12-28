# v5.54.0

**Pás Rozpracované ukazuje každý projekt raz, s jedným stavom, a projekt z neho zmizne po nasadení do PROD.** Pás
nad každou obrazovkou doteraz skladal tri druhy záložiek nezávisle od seba: každú verziu, ktorá sa stavia, každú
rozbehnutú skúšku v UAT — za každého zákazníka zvlášť — a každú zmenu v Sprievodcovi, z ktorej ešte nie je verzia.
Projekt tak mohol stáť v páse viackrát naraz; NEX Manager 1.12.1, nasadený v UAT u piatich zákazníkov, mal záložku
„Skúška MÁGERSTAV s.r.o.“ aj „Skúška ICC s.r.o.“. Naopak verzia v UAT, ktorú ešte nikto nezačal skúšať, a verzia
akceptovaná, ktorá ešte nie je v PROD, v páse neboli vôbec. Teraz má každý projekt jednu záložku: meno, najnovšiu
verziu a jeden krok, na ktorom verzia stojí cestou do PROD — fázu stavby so svetlom ako doteraz (agent pracuje, čaká
na teba, čaká na GitHub), potom „Čaká na nasadenie do UAT“, „Skúška v UAT“ (pri jednom zákazníkovi jeho meno a koľko
je otestované, pri viacerých „akceptované 2 z 5 zákazníkov“) a „Akceptované · čaká na nasadenie do PROD“. Keď sa
najnovšia verzia nasadí do PROD, projekt z pásu zmizne; ďalších zákazníkov tej istej verzie ukazuje stránka PROD.
Staršia verzia, ktorú novšia do UAT prinesie, vlastnú záložku nemá. Jediná výnimka z „najnovšej“: keď na človeka čaká
iná stavba toho projektu, záložka ukáže ju, aby sa nič, čo čaká na teba, neskrylo za novšiu verziu. Zmena, ktorú
pripravuješ so Sprievodcom, je krokom svojho projektu, kým z nej nevznikne verzia. Klik vedie na ďalší krok: na
stavbu, na stránku UAT (pri jednom zákazníkovi rovno do jeho skúšky) alebo na stránku PROD. Poradie ostáva podľa toho,
kedy verzie vznikli, a „čaká na teba“ počíta projekt raz. (DEV-976)
