# v5.40.1

**Výpadok sťahovania už Overenie nezablokuje.** Keď sa pri stavbe aplikácie na skúšku spustenia nepodarí stiahnuť
balík z internetu, NEX Studio Visual stavbu hneď zopakuje — v Overení rovnako ako pri kontrole po oprave. Keď sťahovanie
zlyhá aj na druhý pokus, Overenie zastane s vetou, že nejde o chybu aplikácie, a s jediným tlačidlom
„Znova spustiť overenie“. Staviteľ nedostane opravu chyby, ktorá v kóde nie je, a stavba sa nezablokuje ako chyba
NEX Studio Visual.
