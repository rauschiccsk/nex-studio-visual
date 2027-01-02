# v6.17.0

**Na obrazovke Nová verzia označíš tikety aj povýšenia knižníc a NEX Studio Visual z označeného rozhodne, aká bude
verzia.** Doteraz NEX Studio Visual navrhoval každé ponúknuté povýšenie ako prijaté a povýšenie, ktoré mení správanie
aplikácie, robilo z verzie riadnu verziu. Knižnice vychádzajú takmer denne, preto vychádzala riadna verzia takmer vždy,
aj keď všetky tikety boli opravy. Teraz nie je vopred označené nič. Pod tiketmi je zoznam Povýšenia knižníc a pri
každom povýšení vidíš, čo prinesie a či aplikácia musí niečo doplniť. Po každom označení NEX Studio Visual verziu
navrhne znova. (DEV-1367)

**Povýšenie urobí z verzie riadnu verziu, len keď aplikácia musí niečo doplniť.** Rozhoduje riadok „Aplikácia
doplní“ vo všetkých vydaniach knižnice, cez ktoré povýšenie ide. Povýšenie, pri ktorom aplikácia nič nedopĺňa, sa
zmestí aj do rýchlej opravy, aj keď mení správanie aplikácie. Povýšenie, ktoré žiada doplnok, je nová práca v
aplikácii, a preto riadna verzia. Vydanie, ktoré nepovie, čo aplikácia doplní, sa počíta ako doplnok. (DEV-1367)

**Karta návrhu povie, čo rozhodlo a čo zvolený druh znamená.** Dôvod druhu menuje tiket alebo povýšenie, ktoré o ňom
rozhodlo. Pod ním stojí, akou cestou verzia pôjde. Rýchla oprava ide krátkou cestou cez Prípravu, Programovanie a
zameranú kontrolu Audítora, bez špecifikácie na schválenie, Návrhu a Vizuálu. Riadna verzia ide celou cestou.
Povýšenia už nie sú pole návrhu, ktoré meníš s dôvodom: sú to položky, ktoré označíš ty. (DEV-1367)
