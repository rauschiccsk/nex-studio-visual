# v5.16.0

**Červený dôkaz beží len v kontrole svojej stráže.** Keď Staviteľ dokazuje, že nová kontrola chybu naozaj chytí,
NEX Studio Visual na jeho bočnej vetve spustí už len tú kontrolu, ktorú dôkaz menuje (bez nej CI projektu), nie všetky.
Repozitár dôkaz posúdi len podľa nej. Beh inej kontroly na vetve dôkazu ukáže ako „Dôkaz — stráž je v inej
kontrole“, nie ako „Dôkaz prešiel — mal byť červený“, takže zmiznú falošné poplachy aj pri starších behoch. Dôkazy pre
bránu vydania teraz bežia v bráne vydania, kde dokazujú.

**Dôkazy nezdržia bežné kontroly.** Kontroly dôkazov sa spustia až vtedy, keď na GitHube projektu nič iné nebeží ani
nečaká, a vždy len jedna. Kontroly hlavnej vetvy, na ktoré stavba čaká, tak nestoja v rade za dôkazmi.
