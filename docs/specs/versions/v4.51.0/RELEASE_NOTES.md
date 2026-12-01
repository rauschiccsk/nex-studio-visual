# v4.51.0

**Prázdny plán úloh povie, kedy plán vznikne.** Pri stavbe novej verzie po fázach (Príprava → Návrh → Vizuál →
Programovanie) vzniká plán úloh až na začiatku Programovania — zo schváleného Návrhu a zmien vo Vizuáli. Panel
„Plán úloh“ to teraz aj tak povie; doteraz písal, že sa plán objaví po dohode na špecifikácii, hoci tá bola dávno
schválená. Pri rozhovorovej stavbe a pri rýchlej oprave hovorí ich vlastnú vetu.

**Z tiketu v Plane rovno do Zásobníka alebo do rýchlej opravy.** V záložke „Plane tikety“ má každý otvorený tiket,
ktorý ešte nikam nešiel, dve tlačidlá. „Do Zásobníka“ z neho urobí požiadavku REQ-N prepojenú s tiketom — tiket sa
potom posúva sám ako tiket založený zo Zásobníka a do komentára sa zapíše, ako požiadavka vznikla. „Spustiť rýchlu
opravu“ otvorí zadanie zložené z názvu a textu tiketu s vopred zvoleným druhom práce; po úprave a kliknutí vznikne
opravná verzia ako doteraz. Tiket rýchlu opravu sleduje: pri spustení prejde do In Progress, pri nasadení na UAT
dostane komentár a po nasadení na PROD sa uzavrie (Done) s verziou, zákazníkom a dátumom. Jeden tiket ide jednou
cestou — tiket v Zásobníku rýchlu opravu nespustí a z tiketu s rýchlou opravou nevznikne požiadavka. Keď Plane
neodpovie, oprava aj požiadavka ostanú a NEX Studio Visual povie vetou, čo sa do tiketu nezapísalo.

**Poradca navrhne tiket v Plane.** Keď Poradca v rozhovore nájde problém samotného NEX Studio Visual, navrhne tiket pre
Andros Deda; keď ide o prácu na projekte, navrhne tiket projektu s druhom práce a návrhom, či patrí do ďalšej verzie
alebo do rýchlej opravy. Pod odpoveďou sa objaví tlačidlo „Založiť tiket“. Otvorí náhľad, v ktorom môžeš upraviť
názov, popis a typ. Pri tikete projektu volíš aj druh práce, návrh a zodpovedného. Náhľad ukáže aj podobné otvorené
tikety, aby nevznikali dvojníky. Tiket NEX Studio Visual dostane sám aj projekt, verziu, stav stavby a odkaz na rozhovor.
Tiket vznikne až tvojím kliknutím a druhé kliknutie nezaloží ďalší. Tiket projektu je len návrh — verziu nezakladá
ani nespúšťa.

**Skúšky nových projektov už nezahlcujú internet v ANDROSe.** Šablóna skúšok (CI), ktorú NEX Studio Visual dáva každému novému
projektu, si na našom bežci v ANDROSe sťahovala pri každom commite zásobu balíkov z GitHubu — pri NEX Manageri asi
1 GB — a novší commit nezastavil starší beh. Pri stavbe sa behy hromadili a 15.10.2026 na hodiny zaplnili linku
firmy. Bežec má balíky uložené na vlastnom disku, takže ich už nesťahuje, a novší commit zastaví starší beh tej istej
vetvy. NEX Studio Visual sa pýta na výsledok skúšok len pri najnovšom commite, takže zastavený starší beh nič neblokuje.
NEX Manager a NEX Websites dostali rovnakú úpravu priamo; NEX Inbox skúša na serveroch GitHubu a linku nezaťažuje.

**Jednorazové kroky inštalácie už po skončení nehlásia „unhealthy“.** Kroky, ktoré pri nasadení len prebehnú a
skončia (napríklad migrácia databázy), bežia z obrazu backendu a dedili jeho kontrolu zdravia. Keďže nič
neobsluhujú, po úspešnom skončení ostali označené ako choré a strážca by z toho hlásil falošný poplach. NEX Studio Visual im
teraz zdedenú kontrolu vypne; kontrolu, ktorú si krok určil sám, a kontroly bežiacich služieb nechá tak. Inštalácie
to dostanú pri najbližšom nasadení.

**Staré verzie aplikácie už neostávajú na serveri navždy.** Po úspešnom nasadení NEX Studio Visual na stroji, kde inštalácia
beží (MAGER aj ANDROS), ponechá z jej obrazov nasadenú verziu, každú novšiu a jednu predchádzajúcu ako cestu
späť; staršie zmaže. Nikdy nezmaže obraz, ktorý používa akýkoľvek kontajner na stroji — aj zastavený alebo inej
inštalácie či zákazníka. Čo zmazalo a približne koľko miesta uvoľnilo, povie v zázname nasadenia. Doteraz ostávala
každá verzia: na ANDROSe mal NEX Inbox deväť verzií po 2 GB.

**Súbory, ktoré NEX Studio Visual zapíše do Znalostnej bázy, patria jej vlastníkovi.** NEX Studio Visual beží ako správca systému a nový
dokument zo stránky Znalostnej bázy, živé dokumenty projektu (STATUS, HISTORY), evidencia portov aj ich nové
priečinky po zápise patrili správcovi — vlastník ich potom nevedel v termináli zmeniť. Každý zápis NEX Studio Visual do
Znalostnej bázy teraz ide cez jedno miesto, ktoré súbor aj nové priečinky odovzdá jej vlastníkovi.

**Hlásenia pri nasadení: každé upozornenie raz a po slovensky.** Stránky UAT a PROD ukazovali upozornenia
nasadenia dvakrát — v stĺpci nasadenej verzie s anglickou predponou „warnings:“ a ešte raz pod tlačidlom nasadenia.
Záznam nasadenia teraz nesie upozornenia oddelene od hlásenia a riadok zákazníka ich povie raz, každé na vlastnom
riadku, aj po obnovení stránky; pod tlačidlom zostanú len upozornenia nasadenia, ktoré zlyhalo. Staršie záznamy sa
rozdelia pri čítaní, bez prepisovania evidencie. Texty NEX Studio Visual aj jeho poznámky k vydaniam píšu „aplikácia“ bez slangovej
skratky a stráž slang späť nepustí. Kľúč, ktorý musí sedieť s iným systémom (napríklad SSH kľúč na cieľ zálohy), si NEX Studio Visual nevymýšľa, keď
ho projekt v súbore `.env.example` označí ako údaj zákazníka; agent stavby také kľúče takto označuje a hlásenie
o vymyslených hodnotách povie, ako to napraviť.
