# v6.13.0

**UAT má skúšobnú banku.** Aplikácia napojená na UniCredit BusinessNet Connect dostane v UAT namiesto skutočnej banky
skúšobnú banku UAT na tomto stroji: správa sa ako BusinessNet Connect (výpisy v denných priečinkoch, odovzdanie príkazu,
stavové súbory „302 (To sign)“ s počtom a súčtom platieb) a nikdy nepohne peniazmi. Každá inštalácia má vlastného
technického používateľa a vlastný podpisový kľúč OpenPGP; kľúče sú RSA s platnosťou rok a skúšobná banka ich obnoví
sama. Aplikácia na to označí nastavenia banky v `.env.example` značkou `@uat-bank` — NEX Studio Visual ich potom pri
každom nasadení do UAT zapíše sám, aj keď Manažér zákazníkovi zadal skutočnú banku. Tá platí len v PROD a formulár
zákazníka to pri nastavení povie. Tester UAT vloží výpis z karty do banky nástrojom `bank_statement` a podpis príkazu
v BusinessNet urobí nástrojom `bank_sign`, takže karty banky už nečakajú na človeka. (DEV-1073)
