// DEV-720 — a cockpit account's password has no length limit: only an empty one is refused. The Director: „Už niekoľko
// krát som žiadal neobedzovať hesla. Zruš obmedzenie, ja sa rozhodnem aké dlhé má byť heslo.“ One value for every form
// (Nastavenia — users and Moje konto, the own-password form); the server holds the same rule (schemas/user.py).
export const PASSWORD_MIN_LENGTH = 1;
