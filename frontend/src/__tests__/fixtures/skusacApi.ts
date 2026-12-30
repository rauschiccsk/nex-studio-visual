// DEV-980 — Tester UAT standing still in every test of a screen that is not about it (`setup.ts`).
import { vi } from "vitest";

import type { SkusacQueue, SkusacRun } from "@/types/deploy";

export const getSkusacRun = vi.fn(async (): Promise<SkusacRun | null> => null);
export const startSkusac = vi.fn();
export const stopSkusac = vi.fn();
export const skusacScreenshotPath = (resultId: string) => `/skusac/results/${resultId}/screenshot`;
// DEV-1112 — the list of runs of the top bar never answers: its indicator stays away from a screen not about it.
export const getSkusacQueue = vi.fn((): Promise<SkusacQueue> => new Promise(() => {}));
export const reorderSkusacQueue = vi.fn();
