/**
 * API client for authentication endpoints.
 *
 * Maps to backend routes defined in ``backend.api.routes.auth``:
 *
 *   - ``POST  /auth/login``   → loginApi
 *   - ``POST  /auth/refresh`` → refreshApi
 *   - ``GET   /auth/session-hold`` → sessionHoldApi
 *   - ``POST  /auth/logout``  → logoutApi
 *   - ``GET   /auth/me``      → getMeApi
 */

import api from "../api";

/** Mirrors ``backend.schemas.auth.AuthUser``. */
export interface AuthUser {
  id: string;
  username: string;
  email: string;
  role: "ri" | "ha" | "shu";
  is_active: boolean;
  /** Given name — nullable (legacy users may lack it). CR-NS-089. */
  first_name?: string | null;
  /** Family name — nullable (legacy users may lack it). CR-NS-089. */
  last_name?: string | null;
  /** The user's own Telegram chat id (agent notifications) — editable in "Moje konto" (v4.0.33). */
  telegram_chat_id?: string | null;
  /** True while the user still has an admin-set initial password that must be changed before using
   *  the app (v4.0.32). The app blocks behind a change-password screen while this is set. */
  must_change_password?: boolean;
  /** DEV-320: the account's colour — every window shows it, so accounts side by side are not mixed up. */
  accent_color?: string | null;
  /** DEV-769: the account tries UAT and records what it found, nothing else — its window shows only that. */
  uat_tester?: boolean;
  created_at: string;
  updated_at: string;
}

/** Payload for ``PATCH /auth/me`` — the SAFE self-editable profile fields (v4.0.33). */
export interface SelfProfileUpdate {
  email?: string;
  first_name?: string | null;
  last_name?: string | null;
  telegram_chat_id?: string | null;
  /** DEV-320: one colour of the server's palette (``GET /auth/accent-colors``). */
  accent_color?: string;
}

/** Mirrors ``backend.schemas.auth.LoginResponse``. */
export interface LoginResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: AuthUser;
}

/**
 * Authenticate a user with username + password.
 *
 * ``skipAuth`` prevents attaching a (possibly stale) JWT to the login
 * request itself.
 */
export function loginApi(
  username: string,
  password: string,
): Promise<LoginResponse> {
  return api.post<LoginResponse>(
    "/auth/login",
    { username, password },
    { skipAuth: true },
  );
}

/**
 * Silently renew the current (still-valid) session — sliding expiration.
 *
 * Mirrors ``POST /auth/refresh``. Unlike login it needs no body: the current
 * bearer token (attached by the api-client) authenticates the request, and the
 * backend re-issues a token for the same user + same ``token_version`` with a
 * fresh expiry — same ``LoginResponse`` shape.
 *
 * A FAILED refresh (already-expired / bumped token → 401) intentionally does
 * NOT set ``skipAuthRedirect``: it falls through to the existing 401 →
 * ``/login?next=…`` behavior, exactly as the spec requires. The keep-alive
 * hook only ever calls this for a still-valid, recently-active session, so the
 * happy path is silent (no redirect).
 */
export function refreshApi(): Promise<LoginResponse> {
  return api.post<LoginResponse>("/auth/refresh", undefined);
}

/** Mirrors ``backend.schemas.auth.SessionHoldRead``. */
export interface SessionHold {
  hold: boolean;
  reason: string;
}

/**
 * Did anything happen on a build this user can see since ``since``? (ICCINT-162)
 *
 * Mirrors ``GET /auth/session-hold``. The keep-alive asks when the token nears expiry and nobody
 * touched the cockpit: a working agent or a new message in a visible build means the Manažér is
 * still following it, so the session is renewed. It renews nothing itself — only ``refreshApi`` does.
 */
export function sessionHoldApi(since: string): Promise<SessionHold> {
  return api.get<SessionHold>("/auth/session-hold", { params: { since } });
}

/**
 * Invalidate the current user's session (bumps ``token_version``).
 *
 * Returns ``void`` — the backend responds with 204 No Content.
 * ``skipAuthRedirect`` prevents the 401 interceptor from firing if
 * the token is already expired when the user clicks "logout".
 */
export function logoutApi(): Promise<void> {
  return api.post<void>("/auth/logout", undefined, {
    skipAuthRedirect: true,
  });
}

/**
 * Fetch the currently authenticated user's profile.
 */
export function getMeApi(): Promise<AuthUser> {
  return api.get<AuthUser>("/auth/me");
}

/**
 * Update the current user's OWN profile (email / name / Telegram id) — self-service (v4.0.33).
 * Maps to ``PATCH /auth/me``; role, activation and username are never editable here.
 */
export function updateMyProfileApi(data: SelfProfileUpdate): Promise<AuthUser> {
  return api.patch<AuthUser>("/auth/me", data);
}

/** DEV-320: the colours an account can have — the palette is the server's. Maps to ``GET /auth/accent-colors``. */
export function getAccentColorsApi(): Promise<string[]> {
  return api.get<string[]>("/auth/accent-colors");
}

/**
 * Send a TEST Telegram to the current user's saved chat_id and report whether it arrived (v4.0.52).
 * Maps to ``POST /auth/me/telegram-test``; lets a non-expert confirm their Telegram id actually works.
 */
export function telegramTestApi(): Promise<{ ok: boolean; detail: string }> {
  return api.post<{ ok: boolean; detail: string }>("/auth/me/telegram-test", {});
}
