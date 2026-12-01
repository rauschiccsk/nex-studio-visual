# Táto aktualizácia čaká na agentov

Verzia 5.8.0 prináša to, aby ťah Staviteľa prežil aktualizáciu (DEV-577) a odpoveď Poradcu sa po nej položila znova
(DEV-578). Verzia, ktorú nahrádza (5.7.1), to ešte nevie: pri reštarte ťah Staviteľa zastaví a odpoveď Poradcu
zatvorí. Preto `scripts/deploy-prod.sh` pri tejto aktualizácii čaká, kým žiadny agent nepracuje, Poradca neodpovedá
a nebeží žiadne nasadenie — ako pred 5.8.0.
