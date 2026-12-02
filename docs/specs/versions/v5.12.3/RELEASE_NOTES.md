# v5.12.3

**Prihlásenie s rozbehnutým Sprievodcom funguje.** Kto mal v prehliadači rozbehnutého Sprievodcu, po zadaní mena a
hesla sa vrátil na prázdny prihlasovací formulár. Sprievodca sa totiž hneď po prihlásení pokúsil načítať skôr, než
NEX Studio Visual uložil prihlásenie, a to sa vyhodnotilo ako neplatné prihlásenie. Teraz sa Sprievodca načíta až po
prihlásení a jeho načítanie na pozadí nikoho neodhlási.
