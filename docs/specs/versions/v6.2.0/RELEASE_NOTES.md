# v6.2.0

**Skúšač UAT skúša u viacerých zákazníkov naraz.** Doteraz bežal v celom NEX Studio Visual vždy len jeden beh Skúšača
a ostatné čakali v rade — keď Manažér skúšal jednu aplikáciu, druhý Manažér pri svojej čakal aj hodinu. Behy u
rôznych zákazníkov teraz bežia súbežne, toľko naraz, koľko povie nové nastavenie „Skúšač UAT — behy naraz“ v
Nastaveniach (predvolene 8). Zmena nastavenia platí hneď, aj pre behy, ktoré práve čakajú. U jedného zákazníka beží
vždy najviac jeden beh, lebo jeho skúšobná inštalácia je jedna. Beh, ktorý čaká v rade, povie, koľko behov beží naraz
a kde sa to nastavuje. (DEV-999)

**Aktualizácia NEX Studio Visual neprekazí Skúšačovi.** Beh Skúšača žije v NEX Studio Visual a jeho reštart by ho
prerušil — karty by ostali „Skúšač nedokončil“. Aktualizácia sa teraz nespustí, kým beží beh Skúšača, a kým sa
aktualizuje, nový beh sa nespustí. (DEV-998)

**Nový zákazník má predvolený ostrý stroj MAGER.** Formulár nového zákazníka doteraz ponúkal ako ostrý stroj (PROD)
ANDROS, hoci väčšina aplikácií beží na MAGERi. Teraz ponúkne MAGER; ANDROS sa dá vybrať ako doteraz. Existujúci
zákazníci ostávajú tam, kde sú. (DEV-1000)

**Informácia v hláseniach nasadenia má ikonu.** Znak informácie sa na niektorých počítačoch kreslil ako obyčajné
písmeno „i“, takže veta vyzerala ako „iProjekt…“. Teraz sa kreslí ako ikona ℹ️, rovnako ako značky stavov na kartách
skúšky. (DEV-997)
