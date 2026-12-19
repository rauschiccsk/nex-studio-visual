# v5.45.3

**Denné upratovanie bežcov CI drží ich Docker v strope veľkosti, nielen podľa veku.**
Bežci CI si v Dockeri nechávajú vyrovnávaciu pamäť stavieb a obrazy, aby boli ďalšie skúšky rýchle. Denné upratovanie
zmazalo len to, čo bolo staršie ako 72 hodín. V rušný deň tak nezmazalo takmer nič a disk servera sa znova dostal nad
85 %. Vyrovnávaciu pamäť navyše orezávalo pred mazaním obrazov, takže vrstvy obrazov zmazaných v tom istom prechode
ostali na disku do ďalšieho dňa.

Odteraz upratovanie v každom bežcovi, ktorý práve nepracuje, najprv zmaže nepoužívané obrazy, potom vyrovnávaciu
pamäť staršiu ako 72 hodín a nakoniec zvyšok oreže na 3 GB — najdlhšie nepoužité prvé. Najnovšia vyrovnávacia pamäť
ostáva, takže skúšky CI zostávajú rýchle. Bežec, ktorý práve robí skúšku, ostáva bez zásahu ako doteraz.
