// DEV-694 — which customer's UAT test is open on a project's UAT page, kept for this window: the strip „Rozpracované“
// leads back to it and the UAT page shows that customer's cards on the way back. 09.12.2026 the Director left the UAT
// test of NEX Finance to approve the Vizuál of NEX Inbox and found it closed. What was tried is kept on the server; this
// only remembers whose test it was. DEV-982 — the cards are always shown, so the customer is all there is to remember.

const key = (slug: string) => `nex-uat-customer:${slug}`;

export function rememberUatCustomer(slug: string, customerId: string): void {
  try {
    window.sessionStorage.setItem(key(slug), customerId);
  } catch {
    // a window that keeps nothing shows the first customer not accepted yet
  }
}

export function rememberedUatCustomer(slug: string): string | null {
  try {
    return window.sessionStorage.getItem(key(slug));
  } catch {
    return null;
  }
}
