# v6.14.1

**Program prípravy údajov beží ako súbor.** Program skúšobnej sady, ktorý karte pripraví údaje, a program, ktorý
urobí platnými kontá Testera UAT, posielal NEX Studio Visual do backendu inštalácie UAT ako text. Program tak nevedel,
kde leží, a nevidel ani súbory skúšobnej sady vedľa seba. NEX HelpDesk 1.2.2 si cez svoje miesto hľadal kód aplikácie,
a preto päť kariet ostalo neskúšaných, hoci vlastná skúška aplikácie prechádzala. Teraz NEX Studio Visual rozloží celú
skúšobnú sadu verzie do dočasného priečinka v backende inštalácie a program spustí ako súbor, z pracovného priečinka
backendu. Priečinok po behu zmaže, aj keď program zlyhá alebo nedobehne. Program sa tak správa ako pri vlastnej
skúške aplikácie. Pokyny agentov to teraz hovoria výslovne. (DEV-1309)
