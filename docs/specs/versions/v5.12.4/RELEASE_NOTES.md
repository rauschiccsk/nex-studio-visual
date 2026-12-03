# v5.12.4

**Nasadenie do PROD uzavrie aj tikety starších verzií, ktoré nová verzia obsahuje.** Doteraz NEX Studio Visual po
nasadení do PROD uzavrelo len tikety práve nasadenej verzie. Keď staršia verzia do PROD samostatne nešla (napríklad
NEX Inbox 1.11.0 a 1.12.0, ktoré nahradí 2.0.0), jej tikety ostali otvorené. Teraz sa uzavrú spolu s novou verziou a
komentár tiketu povie, v ktorej verzii sa vyriešil a s ktorou išiel do PROD. Tiket, ktorý už bol zavretý, ostane bez
nového komentára.
