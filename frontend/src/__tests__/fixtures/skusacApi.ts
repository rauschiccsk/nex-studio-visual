// DEV-980 — Skúšač UAT standing still in every test of a screen that is not about it (`setup.ts`).
import { vi } from "vitest";

import type { SkusacRun } from "@/types/deploy";

export const getSkusacRun = vi.fn(async (): Promise<SkusacRun | null> => null);
export const startSkusac = vi.fn();
export const stopSkusac = vi.fn();
export const skusacScreenshotPath = (resultId: string) => `/skusac/results/${resultId}/screenshot`;
