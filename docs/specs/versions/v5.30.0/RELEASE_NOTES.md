# v5.30.0

**Sprievodca skúšky pustí ďalej zmenu, ktorá sa teraz vyskúšať nedá.** Keď karta návodu potrebuje inú aplikáciu v UAT
toho istého zákazníka (riadok „Predpoklad: NEX DualBook 0.5.0“) a tam beží staršia verzia, Sprievodca ju ukáže ako
„neskôr“ s dôvodom a ide na ďalšiu; keď sa tam potrebná verzia objaví, zmena príde na rad sama. Pri prekážke, ktorú
NEX Studio Visual nevidí (napríklad nenastavený poštový server), stlačíš „Teraz sa nedá vyskúšať“, napíšeš prečo
a Sprievodca pokračuje. Taká zmena sa neráta ako otestovaná: zoznam „Čo otestovať“ pri nej povie prečo, súhrn skúšky aj otázka pred
„Akceptovať“ ju menujú a záznam akceptácie si ju pamätá. Vyskúšať ju neskôr môžeš ako každú inú.

**Jedna karta návodu je jedna vec na kontrolu.** Agent píše návod na skúšku tak, aby každá zmena mala jednu obrazovku,
najviac 4 kroky a „Očakávané“ v jednej až dvoch krátkych vetách; zmenu, ktorá sa ukáže na viacerých obrazovkách, rozdelí
na viac zmien. Verifikácia priveľkú kartu nepustí a povie, ktorá to je a čo prekročila. Platí od ďalších verzií — návody
už postavených verzií ostávajú, ako sú.

**V návode tučné písmo namiesto hviezdičiek.** Tlačidlá a obrazovky, ktoré agent v krokoch zvýrazní, sú v Sprievodcovi
aj v zozname „Čo otestovať“ tučným písmom, nie medzi hviezdičkami.

**Nasadenie už nehlási chýbajúcu službu, ktorá v inštalácii beží.** Pomocná služba na spoločnej sieti stroja (napríklad
worker) nesie v inštalácii meno inštalácie; ďalšie nasadenie ju odteraz nájde. Varovanie „…nedoplnilo: worker … Postaviť
nanovo“ pri NEX Finance 0.2.0 bolo falošné. A čo bolo horšie: novú premennú z ďalšej verzie by taká služba nedostala —
odteraz ju dostane.
