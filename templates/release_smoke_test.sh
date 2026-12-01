#!/usr/bin/env bash
#
# release_smoke_test.sh — behavioural release acceptance (gate-g-hardening GAP 1; CR-V2-051 risk floor).
#
# Black-box acceptance, run by NEX Studio Visual's engine at the Verification release gate against the project's OWN
# compose brought up under an ISOLATED `-p <slug>-smoke` project. Host ports are stripped for isolation, so
# this script reaches the app via `docker compose exec` (NOT host curl). The engine passes the stack
# addressing through the environment:
#
#   SMOKE_PROJECT       the `-p` compose project name (<slug>-smoke)
#   SMOKE_COMPOSE       path to the project's docker-compose.yml
#   SMOKE_OVERRIDE      path to the ephemeral isolation override (container_name + ports stripped)
#   SMOKE_BACKEND       the backend service name (where Python + the app live)
#   SMOKE_FRONTEND      the frontend service name (may be empty)
#   SMOKE_FRONTENDS     every frontend service, space-separated — a Web project: "frontend web" (DEV-163)
#   SMOKE_BACKEND_PORT  the backend CONTAINER port the app listens on
#
# CONTRACT (the engine enforces ALL of these — CR-V2-051):
#   * exit 0  ⇒ every assertion passed.  ANY non-zero exit ⇒ FAIL → the Verification PASS verdict is blocked.
#   * the script MUST print three sentinels (the LAST value of each is read):
#       ASSERTIONS_RUN=<n>           total assertions (n>0 — the anti-empty floor).
#       FEATURE_ASSERTIONS_RUN=<n>   positive behavioural assertions (≥1 per DECLARED flagship feature).
#       NEGATIVE_ASSERTIONS_RUN=<n>  negative/safety assertions (≥1 per DECLARED safety property — the risky
#                                    op MUST be REJECTED; a green "it works" test can never prove a safety
#                                    invariant, only a red-when-abused test can).
#   * RISK FLOOR: the engine reads the design document's declared flagship features + safety properties and FAILs
#     the acceptance when FEATURE_ASSERTIONS_RUN < (declared features) or NEGATIVE_ASSERTIONS_RUN < (declared
#     safety properties). Missing coverage is a FAIL, never a silent SKIP. Proving the app BOOTS is not proving
#     it does what the spec promises, nor that it refuses what the spec forbids.
#
# ADD YOUR SPEC-DERIVED ASSERTIONS where marked below: one FEATURE assertion per flagship feature, one NEGATIVE
# assertion per safety property. The seeded floors are: app-starts, DB-schema, and the changelog shape (the app's
# "Aktualizácie" tab) — keep all three; add yours on top.

set -euo pipefail

ASSERTIONS_RUN=0
FEATURE_ASSERTIONS_RUN=0
NEGATIVE_ASSERTIONS_RUN=0

# Print all three sentinels (called on every exit path so the engine always reads a final value).
emit_sentinels() {
  echo "ASSERTIONS_RUN=${ASSERTIONS_RUN}"
  echo "FEATURE_ASSERTIONS_RUN=${FEATURE_ASSERTIONS_RUN}"
  echo "NEGATIVE_ASSERTIONS_RUN=${NEGATIVE_ASSERTIONS_RUN}"
}

fail() {
  echo "ASSERTION FAILED: $*" >&2
  emit_sentinels
  exit 1
}

# Run a command inside the backend container of the running isolated smoke stack.
dc_exec() {
  docker compose -p "${SMOKE_PROJECT}" -f "${SMOKE_COMPOSE}" -f "${SMOKE_OVERRIDE}" exec -T "${SMOKE_BACKEND}" "$@"
}

# ── Assertion 1 (MANDATORY floor): the app is up and answers HTTP (any status < 500). ───────────────────
# Probe from inside the backend container with the stdlib (slim prod images ship no curl). A 4xx (e.g. a
# 404 on a versioned health route) still means "up"; only a connection error / 5xx is a failure. This is a
# boot assertion — it counts toward ASSERTIONS_RUN but is NEITHER a feature NOR a negative assertion.
dc_exec python - <<PY || fail "app did not answer HTTP on :${SMOKE_BACKEND_PORT:-8000}"
import sys, urllib.request, urllib.error
try:
    urllib.request.urlopen("http://localhost:${SMOKE_BACKEND_PORT:-8000}/health", timeout=5)
    sys.exit(0)
except urllib.error.HTTPError as exc:
    sys.exit(0 if exc.code < 500 else 1)
except Exception as exc:
    print("err", exc, file=sys.stderr)
    sys.exit(1)
PY
ASSERTIONS_RUN=$((ASSERTIONS_RUN + 1))

# ── Assertion 2 (MANDATORY floor, v4.0.17): the DB SCHEMA exists — the isolated smoke DB starts EMPTY. ────
# The smoke brings up a FRESH `-p <slug>-smoke` stack with a brand-new, EMPTY database — NO tables exist yet.
# The schema MUST be created HERE (or by a migrate step in docker-compose.yml that `up --wait` completes),
# else the FIRST DB query fails ("relation does not exist"; with async SQLAlchemy it can even surface as a
# MissingGreenlet/connection error) and EVERY DB-touching feature crashes on step one. This is the single most
# common release-gate blocker for a DB app. ADAPT the command to YOUR app's migration tool — do NOT delete
# this step. Default below: Alembic (the common SQLAlchemy case).
dc_exec sh -c 'alembic upgrade head' \
  || fail "DB schema NOT prepared — the smoke database is empty. Create the schema HERE (your app's migrations, e.g. 'alembic upgrade head') OR add a migrate service to docker-compose.yml. Do not skip this step."
ASSERTIONS_RUN=$((ASSERTIONS_RUN + 1))

# ── Assertion 3 (MANDATORY floor, v4.0.47): the changelog ("Aktualizácie" tab) serves CLEAN version numbers. ─
# The engine's release gate FAILs a full web app whose GET /api/v1/release-notes does not serve the completing
# version. This mirrors the SHAPE half of that check IN THE CONTAINER — where the packaged files + import paths
# differ from the host — so a broken changelog is caught HERE, not only by the engine: the endpoint must return
# a NON-EMPTY JSON list whose every `version` is a CLEAN semver (`vMAJOR.MINOR.PATCH`, nothing more). Catches
# BOTH a changelog that ships EMPTY in the image (Dockerfile forgot the notes / wrong path) AND a parser that
# puts the whole H2 heading ("v0.1.0 — Initial prototype") into `version` instead of just "v0.1.0". A 404 →
# SKIP (a pure API/worker with no "Aktualizácie" tab); the engine gate stays the authoritative "web app MUST
# serve the CURRENT version" check. Counts as a floor assertion (neither feature nor negative).
dc_exec python - <<PY || fail "Aktualizácie: /api/v1/release-notes neslúži čisté čísla verzií (prázdny zoznam, alebo verzia vo formáte nadpisu ako '0.1.0 — Initial prototype' namiesto '0.1.0'). Over v BEŽIACOM kontajneri."
import json, re, sys, urllib.request, urllib.error
url = "http://localhost:${SMOKE_BACKEND_PORT:-8000}/api/v1/release-notes"
try:
    body = urllib.request.urlopen(url, timeout=5).read().decode()
except urllib.error.HTTPError as exc:
    sys.exit(0 if exc.code == 404 else 1)   # no changelog endpoint → not a web app with an "Aktualizácie" tab → skip
except Exception as exc:
    print("err", exc, file=sys.stderr); sys.exit(1)
try:
    data = json.loads(body)
except Exception:
    sys.exit(1)
if not isinstance(data, list) or not data:
    sys.exit(1)                              # empty changelog → the current version is not served
semver = re.compile(r"v?\d+\.\d+\.\d+")
for item in data:
    v = str((item or {}).get("version", ""))
    if not semver.fullmatch(v):              # rejects "0.1.0 — Initial prototype" (heading text, not a version)
        print("bad version field:", repr(v), file=sys.stderr); sys.exit(1)
sys.exit(0)
PY
ASSERTIONS_RUN=$((ASSERTIONS_RUN + 1))

# ── FEATURE assertions (ADD ONE PER FLAGSHIP FEATURE). Positive behaviour — the spec's promise holds. ────
# Example shape — replace with real spec-derived checks. Bump BOTH counters for each:
#
#   body=$(dc_exec python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:${SMOKE_BACKEND_PORT}/api/v1/invoices').read().decode())")
#   echo "${body}" | grep -q '"peppol_valid":true' || fail "invoice export is not Peppol-valid"
#   ASSERTIONS_RUN=$((ASSERTIONS_RUN + 1)); FEATURE_ASSERTIONS_RUN=$((FEATURE_ASSERTIONS_RUN + 1))

# ── NEGATIVE / SAFETY assertions (ADD ONE PER SAFETY PROPERTY). The risky op MUST be REJECTED. ───────────
# A safety property is only proven by exercising the forbidden path and asserting it FAILS. Example shape —
# the operation is EXPECTED to be refused; the assertion fails if it was ALLOWED. Bump BOTH counters:
#
#   # safety property: "the read_only preset must block writes"
#   if dc_exec python -c "from app.agents.permissions import is_allowed; import sys; sys.exit(0 if is_allowed('READ_ONLY','Bash(cat x > y)') else 1)"; then
#     fail "SAFETY: read_only preset ALLOWED a write (cat redirection) — must be rejected"
#   fi
#   ASSERTIONS_RUN=$((ASSERTIONS_RUN + 1)); NEGATIVE_ASSERTIONS_RUN=$((NEGATIVE_ASSERTIONS_RUN + 1))

# ── A Web project (DEV-163): every frontend signs in its own way. ──────────────────────────────────────────────
# Prove both, each as a FEATURE assertion: the administration by username (POST /api/v1/auth/login), the public
# web by e-mail — register (POST /api/v1/web/auth/register), sign in (POST /api/v1/web/auth/login), ask who
# (GET /api/v1/web/auth/me). And as a NEGATIVE assertion: an administration route refuses the web's token.

emit_sentinels
[ "${ASSERTIONS_RUN}" -gt 0 ]
