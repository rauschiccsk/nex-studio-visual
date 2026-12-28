# v5.52.0

**Opätovné nasadenie prevezme, čo nová verzia zmenila v službe, ktorú inštalácia ponecháva.** Doteraz opätovné
nasadenie pri existujúcej službe zvýšilo len verziu obrazu a všetko ostatné nechalo tak, ako bolo v inštalácii. Keď
nová verzia zmenila, ako sa služba spúšťa, jej premenné alebo pripojené priečinky, inštalácia o tom nevedela: NEX
Archive 0.2.1 zmenila krok, ktorý pripravuje priečinok archívu — nový príkaz, dve premenné a pripojený priečinok
archívu — a v UAT sa krok spustil v novom obraze so starým príkazom a bez priečinka, takže archív ostal nepripravený.

Teraz nasadenie porovná službu v projekte vo verzii, ktorú inštalácia má, a vo verzii, ktorá sa nasadzuje, a po
položkách prevezme len to, čo nová verzia sama pridala, zmenila alebo zrušila: spúšťací príkaz, premennú podľa mena
a pripojenie podľa cesty v kontajneri — v tvare, v akom ich NEX Studio Visual zapíše do novej inštalácie. Všetko
ostatné v inštalácii ostáva: premenné a pripojenia, ktoré nová verzia nemenila, aj s hodnotami nastavenými ručne,
heslá a dáta úložísk. Premenná, ktorú inštalácia drží vo svojom súbore `.env`, sa zapíše ako odkaz na jej vlastnú
hodnotu, nikdy s hodnotou z projektu. Nasadenie povie, ktoré služby a ktoré položky prevzalo — premenné len menom,
nikdy hodnotou. Inštaláciu s vlastnými službami, ktoré NEX Studio Visual do novej inštalácie nezapisuje, nemení
a povie prečo.
