# v4.140.2

**Chybové hlášky NEX Studio Visual sú po slovensky.** NEX Studio Visual doteraz pri niektorých chybách odpovedalo po anglicky — napríklad
pri prihlásení „Invalid username or password“, pri zakladaní projektu („Failed to create GitHub repository …“) alebo
pri odmietnutej akcii stavby („Pipeline already started for this version“). Teraz povie po slovensky, čo sa stalo a čo
urobiť: „Nesprávne meno alebo heslo.“, „Repozitár na GitHube sa nepodarilo založiť …“, „Stavba tejto verzie už bola
spustená.“ NEX Studio Visual už nerozlišuje druh chyby podľa anglických slov v texte, takže sa správa rovnako ako doteraz.
Nová kontrola stráži, aby sa do týchto hlášok anglický text nevrátil.
