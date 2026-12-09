// DEV-694 — which customer's UAT test with Sprievodca is open on a project's UAT page, kept for this window: the strip
// „Rozpracované“ leads back to it and the UAT page opens it again on the way back, until the Manažér closes it.
// 09.12.2026 the Director left the walkthrough of NEX Finance to approve the Vizuál of NEX Inbox and found it closed.
// What was tried is kept on the server; this only remembers that the walkthrough was open.

const key = (slug: string) => `nex-uat-walk:${slug}`;

export function rememberWalkthrough(slug: string, customerId: string): void {
  try {
    window.sessionStorage.setItem(key(slug), customerId);
  } catch {
    // a window that keeps nothing opens the walkthrough by its button
  }
}

export function rememberedWalkthrough(slug: string): string | null {
  try {
    return window.sessionStorage.getItem(key(slug));
  } catch {
    return null;
  }
}

export function forgetWalkthrough(slug: string): void {
  try {
    window.sessionStorage.removeItem(key(slug));
  } catch {
    // nothing kept, nothing to forget
  }
}
