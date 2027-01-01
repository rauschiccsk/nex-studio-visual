# v6.15.0

**Novú verziu navrhne NEX Studio Visual.** Obrazovka Nová verzia sa už nezačína otázkou, či zakladáš riadnu verziu
alebo rýchlu opravu. Najprv označíš tikety, ktoré chceš urobiť, a ak chceš, napíšeš zámer. NEX Studio Visual k tomu
navrhne druh verzie, jej číslo, druh práce a povýšenie knižníc, každé s dôvodom jednou vetou. Rýchlu opravu navrhne
len vtedy, keď každý tiket opravuje chybu v dodanom kóde a žiadne povýšenie nemení správanie aplikácie. Číslo počíta
od najvyššej verzie projektu, nie od naposledy založenej. Nové hlavné číslo dá len vtedy, keď zaškrtneš „Výrazná
zmena“. Tiket, ktorý je zadaním inej verzie, označí a nevyberie. Verzia sa založí jedným klikom „Potvrdiť a založiť“.
Keď návrh zmeníš, napíšeš prečo a detail verzie zmenu aj s dôvodom ukáže. (DEV-1329)

**Povýšenie knižnice ľudskou rečou.** Ponuka povýšenia šablóny aplikácií a knižnice nex-shared pri každom vydaní povie
vetou pre Manažéra, čo ľudia v aplikácii po povýšení uvidia, či sa mení správanie a čo musí aplikácia doplniť.
Technický text je zbalený pod „Podrobnosti pre vývojára“. Obe knižnice tieto vety majú pri každom vydaní, ktoré sa
projektom ešte dá ponúknuť, a nové vydanie bez nich ich kontrola nepustí. (DEV-1330)

**Aktualizácia NEX Studio Visual pozastaví prácu a potom ju sama pustí ďalej.** Tester UAT dokončí rozrobenú kartu,
pozastaví sa a po aktualizácii pokračuje ďalšou kartou toho istého behu; hotové karty mu ostanú a žiadna neskončí
„Tester nedokončil“. Verifikácia sa pozastaví pred kolom alebo po skúške po spustení a skúšku pre ten istý kód
neopakuje. Odpoveď Poradcu, ktorá ešte nezačala, počká a začne po aktualizácii. Aktualizácia čaká na pozastavenie
najviac 20 minút a na nasadenia u zákazníkov ako doteraz 30 minút; keď niečo nestihne, povie čo a
NEX Studio Visual sa nereštartuje. Horná lišta a obrazovky počas toho povedia, že práca sa po aktualizácii sama
rozbehne. Prvé nasadenie s touto zmenou ešte rozhoduje po starom. (DEV-1333)

**Vyradená karta sa neprenáša.** Kartu staršej verzie, ktorú novšia verzia z návodu vyradila, už Tester UAT neskúša,
stránka UAT ju neukazuje a akceptáciu nedrží. Jej tiket UAT je vybavený vetou, ktorá verzia ju vyradila. NEX HelpDesk
1.3.0 tak už nečaká na kartu prepojenia s NEX Knowledge, ktorú sama zrušila. (DEV-1325)

**Tester UAT si prepne jazyk vlastného konta.** Karta, ktorá skúša aplikáciu po maďarsky či po anglicky, už nekončí
pre človeka. Stráž Testera pustí zmenu jazyka jeho vlastného konta v NEX Manageri a nič iné; po karte a na začiatku
behu mu NEX Studio Visual jazyk vráti. (DEV-1299)

**Povýšenie na 1.0.0 presunie celú verziu.** Pri akceptácii prvého PROD sa verzia premenuje na 1.0.0. Doteraz sa do
nového priečinka presunuli len poznámky k vydaniu a návod na skúšku, zoznam zmien a skúšobné údaje ostali pod starým
číslom. Kontroly NEX DualBook preto sčervenali a PROD sa zastavil. Teraz sa presunie celý priečinok verzie a pri už
povýšenej verzii NEX Studio Visual presun po aktualizácii dokončí sám. (DEV-1336)
