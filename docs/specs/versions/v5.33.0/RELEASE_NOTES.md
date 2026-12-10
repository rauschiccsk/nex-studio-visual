# v5.33.0

**Projekt sa dá archivovať a vrátiť z archívu.** Na stránke projektu je tlačidlo „Archivovať“ — po potvrdení sa
projekt prestane vyvíjať: zmizne z lišty Rozpracované a v zozname Projekty sa presunie do zbalenej časti „Archív“.
Vlastník sa nemení a inštalácie u zákazníkov bežia ďalej — na stránke Inštalácie ostanú s označením „archivovaný“.
Novú verziu, rýchlu opravu ani stavbu na archivovanom projekte nezačneš; „Vrátiť z archívu“ ho vráti, ako bol, aj s
rozrobenou verziou. Kým na projekte pracuje agent alebo beží nasadenie, archivovať sa nedá a tlačidlo povie prečo.

**Červenú hlavnú vetvu dostane agent na opravu vždy.** Pred každou úlohou stavby sa pozrie posledný skončený beh
kontrol na hlavnej vetve — aj keď medzitým beží novší beh predošlej úlohy. Ten istý červený beh sa na opravu nedáva
dvakrát; keď oprava skončí znova červená, ide na opravu nová. Keď GitHub neodpovie, opýta sa ešte raz a keď ani
potom, priebeh stavby to povie. Doteraz bežiaci beh červenú zakryl a vetva ostala červená až po kontrolu na konci
Programovania (NEX Inbox 2.1.0: sedem červených behov za sebou, na opravu išiel raz).

**Zlyhané kontroly na hlavnej vetve už neposielajú správu na Telegram.** Červená vetva ide na opravu sama; červená
značka pri položke Repozitár ostáva.

**Povýšenie šablóny zamkne závislosti servera tou verziou Poetry, ktorou ich zamkla aplikácia.** Doteraz ich zamykala
vždy staršia Poetry 1.8.5 — pri NEX Inbox (Poetry 2.5.1) to zastavilo jeho kontroly. Keď sa verzia nedá zistiť alebo
pripraviť, zámok ostane, ako bol, a povýšenie povie prečo.
