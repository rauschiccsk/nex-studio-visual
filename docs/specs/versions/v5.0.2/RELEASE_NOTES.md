# v5.0.2

**Kontrola katalógu Sprievodcu pred Overením prečíta aj kroky písané cez pomocnú funkciu.** Aplikácia, ktorá kroky píše
ako `step("…", { … })`, už nedostane vetu, že katalóg nemá ani jeden krok. Skúšky aplikácie sa nerátajú za tlačidlá a
obrazovka z ľavého panela je v náleze pomenovaná tak, ako ju vidí človek. Keď kontrola zdrojov pred spustením niečo
nájde, karta rozhodnutia to tak aj povie — už neradí hľadať príčinu v spustení aplikácie.
