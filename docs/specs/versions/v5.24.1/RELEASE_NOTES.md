# v5.24.1

**NEX Studio Visual sa už nezasekne, keď sú obsadené všetky spojenia do databázy.** Pri väčšej záťaži (viac otvorených
okien, bežiaci agent) sa mohol celý zastaviť — obrazovka sa síce načítala, ale nič neodpovedalo, a rozbehnutý ťah agenta
skončil chybou. Spojenia do databázy si teraz otvára hneď podľa potreby a na voľné spojenie už nikdy nečaká.
