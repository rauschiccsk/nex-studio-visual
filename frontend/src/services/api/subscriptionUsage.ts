/**
 * DEV-830 — the state of the Claude subscription's limit for the bar in the top bar. Maps to
 * ``backend.api.routes.subscription_usage`` (``GET /subscription-usage``, ``POST /subscription-usage/check``).
 */

import api from "../api";
import type { components } from "@/services/api/pipeline.generated";

export type SubscriptionUsage = components["schemas"]["SubscriptionUsageRead"];
export type UsageWindow = components["schemas"]["UsageWindowRead"];

export function getSubscriptionUsage(): Promise<SubscriptionUsage> {
  return api.get<SubscriptionUsage>("/subscription-usage");
}

/** „Prekontroluj teraz“ — one tiny turn of Claude brings the state, unless the last one is fresh. */
export function checkSubscriptionUsage(): Promise<SubscriptionUsage> {
  return api.post<SubscriptionUsage>("/subscription-usage/check");
}
