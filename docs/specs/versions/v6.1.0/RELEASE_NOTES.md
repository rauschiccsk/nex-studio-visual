# v6.1.0

**Skúška vydania beží tak dlho, ako určí projekt, a výsledok z GitHubu sa znova nespúšťa.** Verifikácia doteraz
zastavila skúšku vydania každého projektu po 15 minútach. Shopping Assistant má skúšku, ktorá trvá takmer dve hodiny,
a jeho workflow na GitHube jej dáva 150 minút — v NEX Studio Visual tak nemohla prejsť nikdy. Strop skúšky sa teraz
číta z workflow projektu (`timeout-minutes` kroku alebo úlohy, ktorá skúšku spúšťa); kde ho projekt nemá, ostáva
15 minút. Keď na tom istom commite už na GitHube prebehla zelená skúška vydania, ktorá vypísala počet tvrdení, a
pracovný strom projektu je čistý, NEX Studio Visual prevezme jej výsledok a skúšku znova nespúšťa; záznam povie, z
ktorého behu výsledok prevzalo, s odkazom naň. Pokrytie kritérií sa posudzuje rovnako ako pri vlastnej skúške.
(DEV-991)

**Hlásenie nasadenia povie, či má Manažér niečo urobiť.** Všetky vety nasadenia sa doteraz kreslili ako žlté
varovanie, aj keď len oznamovali, čo NEX Studio Visual urobilo samo. Každá veta teraz nesie svoj druh, ktorý určí
miesto, kde vzniká: informácia (NEX Studio Visual niečo urobilo samo alebo niečo zámerne nechalo a inštalácia beží)
sa kreslí s ikonou ℹ v neutrálnej farbe, žlté ⚠ ostáva len varovaniu — Manažér má niečo urobiť alebo niečo
nefunguje. Varovania stoja prvé. Napríklad „NEX Studio Visual prevzalo do inštalácie nastavenie verzie …“ a „Projekt
má služby, ktoré NEX Studio Visual do inštalácie nedoplnilo …“ v UAT sú informácia; v PROD, kde treba inštaláciu
zladiť ručne, je druhá veta varovanie. Nasadenia spred tejto verzie ukazujú svoje vety ako doteraz, kým sa nenasadí
znova. (DEV-992)

**Karta skúšky v UAT má farbu a značku svojho stavu.** Celý riadok karty má farbu stavu, v akom je, a pred názvom
malú značku: ✅ Vyskúšané, ❌ Nefunguje, ⏳ Čaká, ⚠️ Teraz sa nedá, ⏸️ Odložené, 🔄 Skúša Skúšač. Stav karty sa tak
dá prečítať aj bez čítania textu. (DEV-993)

**Zbalená karta je čo najnižšia.** Riadok zbalenej karty je vysoký len ako jej názov a tenký rámik, takže sa na
obrazovku zmestí viac kariet; na dotykovej obrazovke má výšku, akú potrebuje prst. (DEV-994)

**Skúška v UAT ukazuje karty poslednej nasadenej verzie, číslované od 1.** Karty už nie sú rozdelené podľa verzií.
Najprv sú karty verzie, ktorá beží v UAT, číslované od 1; za nimi karty starších neakceptovaných verzií, ktoré
neboli zelené, keď nová verzia prišla do UAT — každá so značkou verzie, z ktorej prišla. Prenesená karta začína v
novej verzii ako „Čaká“, lebo nová verzia ju mohla opraviť; pri nej je predošlý výsledok aj s tým, kto ho zapísal.
Karty, ktoré boli zelené, sa už neukazujú. Skúšač UAT skúša aj prenesené karty a výsledok zapíše k verzii, z ktorej
karta prišla; počty v páse hore, na nástenke aj pri akceptácii rátajú tie isté karty, ktoré ukazuje stránka.
(DEV-995)

**Pás rozpracovaných verzií je užší.** Nadpis „Rozpracované“ je preč a druhý riadok záložky sa zalomí najviac do
dvoch riadkov, takže záložka je široká len ako názov projektu alebo 12 rem a na obrazovku sa zmestí viac projektov;
celú vetu ukáže bublina. (DEV-996)
