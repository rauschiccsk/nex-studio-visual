/**
 * DEV-648 — the test data of the pages (fixtures.ts) carry for a customer's row every field the server sends for it.
 *
 * 06.12.2026 the UAT page of the test data said „Verzia 1.7.1 v UAT … nebeží — beží tam 1.7.1.“: the row had no versions
 * to test, a state the server never sends (it always lists the version on UAT), so the guards checked a screen no one
 * sees. The generated contract makes a field with a default optional, so the type check let it pass. No browser needed.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";

import { DEPLOY_MATRIX } from "./fixtures";

const GENERATED = fileURLToPath(new URL("../src/services/api/pipeline.generated.ts", import.meta.url));

/** The fields of one schema of the backend's contract, read from the generated types. */
function fieldsOf(schema: string): string[] {
  const generated = readFileSync(GENERATED, "utf8");
  const start = generated.indexOf(`        ${schema}: {`);
  const block = generated.slice(start, generated.indexOf("\n        };", start));
  return [...block.matchAll(/^ {12}([a-z_]+)\??:/gm)].map((m) => m[1]!);
}

test("⚠️ a customer's row of the deploy pages carries every field the server sends for it", () => {
  test.skip(test.info().project.name !== "pocitac", "one check of the data is enough — it does not depend on the screen");
  const fields = fieldsOf("DeployMatrixRow");
  expect(fields).toEqual(expect.arrayContaining(["customer_id", "uat_version", "uat_versions_to_test"]));
  expect(DEPLOY_MATRIX.rows?.length).toBeGreaterThan(0);

  for (const row of DEPLOY_MATRIX.rows ?? []) {
    expect({ customer: row.customer_name, missing: fields.filter((f) => !(f in row)) }).toEqual({
      customer: row.customer_name,
      missing: [],
    });
  }
});
