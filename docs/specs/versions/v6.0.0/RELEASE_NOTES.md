# v6.0.0

**Skúšač UAT vyskúša karty verzie v UAT zákazníka sám.** Karty skúšky verzie, ktoré píše Staviteľ, doteraz skúšal človek
v UAT jednu po druhej. Teraz ich Manažér na stránke UAT jedným tlačidlom dá vyskúšať Skúšačovi UAT — samostatnému
agentovi, nie Staviteľovi, ktorý aplikáciu postavil. Každú kartu skúša nové sedenie agenta s vlastným prehliadačom:
prečíta kartu aj jej históriu (skorší záznam, tiket, predošlé skúšky), prihlási sa do NEX Managera zákazníka, spustí
aplikáciu, urobí kroky karty a skončí jedným výsledkom — „Vyskúšané“ s citátom z obrazovky a snímkou, „Nefunguje“ s tým,
čo sa malo stať, čo sa stalo naozaj, citátom a snímkou, alebo „Pre človeka“ s dôvodom (dátum v budúcnosti, telefón,
ostrý systém zákazníka, posúdenie, ktoré patrí človeku). Karta má strop času a krokov; kartu, ktorá sa doň nezmestí,
Skúšač označí „nedokončil“ s dôvodom a pokračuje ďalšou. Beh sa dá kedykoľvek zastaviť tlačidlom na stránke UAT.
Akceptovať verziu ostáva Manažérovi. (DEV-974, DEV-980)

**Prehliadač Skúšača otvorí len UAT daného zákazníka a Skúšač sa prihlasuje vlastnými kontami.** Prehliadač beží
oddelene, bez prístupu na internet aj na server NEX Studio Visual; dosiahne len adresy UAT zákazníka — jeho aplikácie aj
NEX Manager. Pred prvým krokom NEX Studio Visual overí, že plot drží, inak beh nezačne. Skúšač má v UAT zákazníka dve
vlastné kontá — správcu a bežného používateľa — v NEX Manageri aj v aplikáciách s vlastným prihlásením; nasadenie ich
založí alebo obnoví s heslom vytvoreným pre daný beh, ktoré sa nikde neukáže, ani v tom, čo Skúšač povie. Cudzie konto
Skúšač nepoužije nikdy. Každé konto má vlastné okno prehliadača, takže kartu pre dvoch ľudí naraz (správca niečo zmení,
kým člen má aplikáciu otvorenú) Skúšač vyskúša oboma kontami a kartu pre anglický prehliadač oknom v angličtine.
(DEV-978, DEV-979, DEV-983)

**Výsledok Skúšača sa zapíše ako výsledok človeka a pokazená karta založí tiket.** Karta, ktorú Skúšač vyskúšal, je v
zázname skúšok UAT „Vyskúšané“ alebo „Nefunguje“ — akceptácia, pás Rozpracované aj prehľady ju čítajú rovnako ako záznam
človeka, s menom „Skúšač UAT“ a s odkazom na dôkaz. Kartu, ktorú Manažér odložil, Skúšač neskúša ani neprepíše.
„Nefunguje“ založí tiket „Nefunguje v UAT“ na meno Manažéra, ktorý beh spustil — raz na kartu, s krokmi, očakávaným
výsledkom, tým, čo Skúšač videl, a citátom; keď karta neskôr znova funguje, tiket sa uzavrie. Každý výsledok Skúšača
môže človek na karte zmeniť. (DEV-981)

**Stránka UAT ukazuje skúšku verzie ako karty, ktoré sa rozkliknú na popis a výsledok.** Pod tabuľkou zákazníkov a
nasadení sú už len karty skúšky verzie — jedna za zmenu, zatvorená, so stavom (Vyskúšané, Nefunguje, Odložené, Teraz sa
nedá, Skúša Skúšač, Pre človeka, Skúšač nedokončil, Čaká) a počtami v nadpise. Klik kartu otvorí: celý popis skúšky
(obrazovka, údaje, príprava, kroky, čo sa má stať) a výsledok — kto ho zapísal a kedy, citát a snímka Skúšača, tiket,
alebo prečo kartu nechal človeku. Kartu „Pre človeka“ človek vyskúša podľa popisu a výsledok zapíše priamo v nej. Zoznam
„Čo otestovať vo verzii“ a „Skúška so Sprievodcom“ s Poradcom pri skúške sú preč — karty ich nahrádzajú. Skúšač sa
spúšťa z pruhu nad kartami a jeho výsledky pribúdajú na kartách počas behu. Sprievodca na kroku UAT vedie k Skúšačovi a
ku kartám „Pre človeka“. (DEV-982)

**Pred vydaním Skúšač prešiel karty, ktoré v UAT predtým vyskúšal Dedo, a podľa rozdielov sa doladil.** Skúšač vyskúšal
71 kariet deviatich aplikácií, ktoré Dedo zapísal a ktorých verzia v UAT zákazníka ešte beží (69 Vyskúšané, 2
Nefunguje). V prvom kole sa zhodol pri 44 kartách, 9 kariet chybne označil „Nefunguje“ a obe Dedove chyby nechal
človeku. Príčiny boli v Skúšačovi, nie v aplikáciách, a sú opravené. Plot nepustil prehliadač do ďalšej aplikácie
zákazníka (NEX Legal Watch číta oblasti z NEX Knowledge) — teraz pustí ostatné aplikácie zákazníka v UAT a Skúšač
dostane ich adresy. Jedno prihlásenie nestačilo na kartu pre dvoch ľudí — teraz má každé konto vlastné okno. Prehliadač
bez obrazovky nikdy neskryl kartu prehliadača, takže aplikácia, ktorá pri návrate na kartu znova overí prístup, sa o
návrate nedozvedela — teraz je viditeľná len karta, na ktorej Skúšač práve je. Pravidlá Skúšača ho teraz učia, že
správca nevidí všetko (obrazovku pre skupinu Vedenie skúsi kontom v tej skupine), že svoje kontá, skupiny a chýbajúce
údaje si pripraví sám a že jeho príprava nesmie byť to, čo karta skúša, že smie zmeniť nastavenie aplikácie v UAT, ktoré
karta potrebuje, nikdy však krok mimo UAT, a že kartu posudzuje podľa toho, čo sľubuje, nielen podľa príkladov, ktoré
menuje. Po opravách sa Skúšač zhodol s Dedom pri 67 kartách zo 71: obe chyby našiel s tou istou príčinou a chybne
„Nefunguje“ nezapísal ani raz. Štyri karty vrátil človeku s dôvodom — dve sa overujú len v kontrole CI na GitHube a dve
potrebujú skúšobný dokument, ktorý Skúšač zatiaľ nemá. Jeden beh 71 kariet trval opravenému Skúšačovi 104 minút, karta
priemerne 88 sekúnd. (DEV-983)
