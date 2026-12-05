# v5.18.1

**„Prevziať inštaláciu“ znovu funguje.** Od 13.11.2026 skončilo prevzatie ručne postavenej inštalácie chybou
„Požiadavka zlyhala (500)“ a nič neprevzalo. Prevzatie malo vlastnú kópiu postupu nasadenia a tá nepoznala údaje,
ktoré nasadenie medzičasom dostalo: meno zákazníka a overený commit verzie. Teraz je prevzatie to isté nasadenie ako
„Nasadiť“ s jedným krokom navyše: ručné súbory najprv odloží bokom ako `.pre-nex-studio`. Každá budúca zmena
nasadenia preto platí aj pre prevzatie, vrátane kontroly zdravia aplikácie a návratu na predošlú verziu. Tajomstvá
inštalácie ani jej databázu prevzatie nikdy nemení. „Nasadiť“ sa k ručne postavenej inštalácii ako doteraz nedostane.

**Skúšky NEX Studio Visual sa nedostanú k inštaláciám zákazníkov.** Priečinky inštalácií na tomto serveri presmerujú
do dočasného priečinka a spojenie na iný server odmietnu.
