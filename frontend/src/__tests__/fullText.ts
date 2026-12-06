/**
 * DEV-643 — a sentence on the screen may carry a value of its own colour (a date, a version, a name in a span with its
 * text role), so the sentence is no longer one text node. This finds the innermost element whose whole text is the
 * sentence — what a person reads — wherever its values are coloured.
 */
import type { MatcherFunction } from "@testing-library/react";

export function fullText(expected: string | RegExp): MatcherFunction {
  const matches = (text: string) =>
    typeof expected === "string" ? text.replace(/\s+/g, " ").trim() === expected : expected.test(text.replace(/\s+/g, " ").trim());
  return (_content, element) => {
    if (!element || !matches(element.textContent ?? "")) return false;
    return !Array.from(element.children).some((child) => matches(child.textContent ?? ""));
  };
}
