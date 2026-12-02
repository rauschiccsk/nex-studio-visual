# v5.10.2

**Sprievodca ukáže tlačidlo, len keď ho potrebuješ, a povie, kam vedie.** Na lište Sprievodcu svietilo „Pokračovať“
stále, aj vedľa vety „Nemusíš nič robiť“, a v Riadiacom centre sa pletlo s „Pokračovať“, ktoré pustí stavbu ďalej.
Tlačidlo teraz menuje obrazovku, ktorú otvorí, napríklad „Otvoriť Riadiace centrum“ či „Otvoriť UAT“. Ukáže sa len
vtedy, keď si na rade ty a tá obrazovka ešte nie je otvorená, napríklad keď si odbehol inam a Staviteľ medzitým čaká
na teba. Keď na obrazovke kroku stojíš, Sprievodca ťa ďalej prenáša sám.

**Skúšať a hlásiť chyby v UAT sa dá len vo verzii, ktorá tam beží.** Panel „Čo otestovať vo verzii“ dovolil zaškrtnúť
zmeny a pripraviť tiket „Nefunguje v UAT“ aj pri verzii, ktorá u zákazníka v UAT ešte nebola nasadená, takže sa skúšala
stará verzia. Pri takej verzii teraz panel povie, ktorá verzia tam beží, a návod ostane len na prečítanie; skúšať sa dá
po jej nasadení.

**Nastavenia zákazníka menujú aplikáciu, pre ktorú platia.** Firma je zákazníkom každej aplikácie zvlášť, preto nadpis
polí v riadku zákazníka na stránke UAT a PROD aj v sekcii Zákazníci znie napríklad „Nastavenia aplikácie NEX Finance pre
zákazníka MÁGERSTAV s.r.o. — platia v UAT aj PROD“. Aj veta o chýbajúcom nastavení menuje aplikáciu, ktorá ho potrebuje,
na stránke UAT a PROD aj v Sprievodcovi.
