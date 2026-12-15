# v5.40.4

**Každý kontajner nasadenej aplikácie má init, ktorý uprace skončené procesy.** Programy, ktoré aplikácia spúšťa
(napríklad pdftoppm pri tlači), po sebe nechávajú pomocné procesy. Keď skončia, mal ich upratať prvý proces kontajnera,
no tým bola samotná aplikácia a tá to nerobí. Orthodox Typikon na MAGERi ich tak po tlači nahromadil takmer tritisíc.
NEX Studio Visual teraz pri každom nasadení dá každej službe inštalácie init; výslovné rozhodnutie projektu bez init
ostane, ako je. Inštalácia ho dostane pri najbližšom nasadení.
