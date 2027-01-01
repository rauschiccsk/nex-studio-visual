#!/usr/bin/env bash
#
# Deploy NEX Studio Visual to the live cockpit.
#
# Replaces scripts/deploy-v2-prod.sh, which was inherited from nex-studio when this project was forked
# and NEVER applied here: it deployed from /opt/prod-v2/nex-studio/docker-compose.yml (a path that does
# not exist on this machine), built images called nex-studio-backend / nex-studio-frontend (this stack
# runs nex-studio-visual-*), and derived a 2.0.N version (this line is v4.0.N). Anyone who trusted it
# would either watch it fail on the missing file or — if that directory were ever restored from a backup
# — bring up a SECOND stack beside the live one, on the same database. That is the shape of the incident
# that once took public routing down. (ICCINT-15, found 22.08.2026 while deploying ICCINT-12/13.)
#
# What it does, which is exactly the ritual that was being done by hand:
#   1. read the version the live compose is pinned to and derive the next one
#   2. build the images asked for, stamping the version into the frontend bundle
#   3. rewrite ONLY the image tags in the live compose (backed up first)
#   4. recreate the services and wait for healthy
#
# Migrations are NOT run here: the backend applies them itself on startup (backend/main.py).
#
# Usage:
#   scripts/deploy-prod.sh [--dry-run] [--version X.Y.Z] [backend|frontend|all]
#
# Default target is `all`. Use `frontend` for screen-only changes — it leaves the backend running, so a
# build waiting on the Manažér is not disturbed.

set -euo pipefail

COMPOSE="/opt/customers/dev/nex-studio-visual/docker-compose.yml"
PROJECT="nex-studio-visual-prod"
#: Where CI runs for this repository — the green run of the very commit being deployed is the gate (DEV-99).
CI_REPO="rauschiccsk/nex-studio-visual"
BACKEND_IMAGE="nex-studio-visual-backend"
FRONTEND_IMAGE="nex-studio-visual-frontend"
# DEV-978 — the fenced browser of Tester UAT (backend/services/skusac/browser.py: BROWSER_IMAGE_REPO), built beside the
# backend and tagged with the same version, so the backend of a version always finds its browser.
SKUSAC_IMAGE="nex-studio-visual-skusac-browser"

DRY_RUN=0
VERSION=""
TARGET="all"
#: DEV-193 — why the backend may be restarted although work is in flight (``--aj-ked-bezi "<dôvod>"``).
FORCE_REASON=""
#: Where the cockpit says how much work is in flight — counts only (DEV-193).
BUSY_URL="${NSV_BUSY_URL:-http://127.0.0.1:9216/health/busy}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --version) VERSION="${2:-}"; shift 2 ;;
    --aj-ked-bezi) FORCE_REASON="${2:-}"; shift 2 ;;
    backend|frontend|all) TARGET="$1"; shift ;;
    *) echo "neznámy argument: $1" >&2; exit 2 ;;
  esac
done

die() { echo "ODMIETNUTÉ: $*" >&2; exit 1; }

# ── Only what git holds and CI passed (DEV-99) ──────────────────────────────────────────────────────
# The images are built from the working tree. 13.10.2026 it carried an uncommitted fix while 4.44.0 was being
# deployed: it would have gone live without CI, kept out only by a clean checkout made by hand. Both checks run
# before Docker is touched, in --dry-run too, and there is no way around them — a fix goes through a commit,
# a push and a green CI like everything else.
REPO_ROOT="$(git rev-parse --show-toplevel)" || die "skript nebeží v gitovom repozitári kokpitu — nevidím, čo by som staval."
DIRTY="$(git -C "$REPO_ROOT" status --porcelain --untracked-files=all)"
if [[ -n "$DIRTY" ]]; then
  DIRTY_FILES="$(cut -c4- <<<"$DIRTY")"
  die "pracovný priečinok má nezapísané zmeny ($(wc -l <<<"$DIRTY_FILES"): $(head -5 <<<"$DIRTY_FILES" | paste -sd, - | sed 's/,/, /g')) — obraz by sa postavil z kódu, ktorý CI nevidelo. Zapíš ich do gitu, odošli a počkaj na zelené CI."
fi
HEAD_SHA="$(git -C "$REPO_ROOT" rev-parse HEAD)"
CI_STATE="$(gh run list -R "$CI_REPO" --workflow ci.yml --commit "$HEAD_SHA" --limit 1 \
  --json status,conclusion --jq '.[0] | "\(.status) \(.conclusion)"' 2>/dev/null)" \
  || die "stav CI pre ${HEAD_SHA:0:7} sa nedal zistiť (gh) — bez zeleného CI nenasadzujem."
[[ "$CI_STATE" == "completed success" ]] \
  || die "CI pre ${HEAD_SHA:0:7} nie je zelené (${CI_STATE:-žiadny beh}) — nasadzujem až po zelenom CI na GitHube."

# ── What a restart would cut off (DEV-193, DEV-579, DEV-1333) ───────────────────────────────────────
# Restarting the backend cut off whatever it was doing, so the update used to wait until nothing ran. Since 5.8.0 a
# Staviteľ's turn outlives the restart and his build goes on by itself (DEV-577); Verifikácia and Poradca's answers ran
# again from the start (DEV-578) and a run of Tester UAT refused the update (DEV-998). Since DEV-1333 the update pauses
# the work in flight right before the restart (``python -m backend.cli.update_pause begin`` in the backend's
# container): nothing new starts, and what runs goes on to its nearest boundary — Tester finishes the card it tries,
# Verifikácia its step, Poradca its answer, a deploy to a customer its end. The update waits for that, at most
# UPDATE_WAIT_CAP for a boundary and DEPLOY_WAIT_CAP for a deploy; the new backend ends the pause at its start and
# everything paused goes on by itself from where it stood. Over a cap the update says what still runs, withdraws the
# pause and stops without restarting. A version that changes how the Staviteľ runs says so with
# docs/specs/versions/v<X>/WAIT_FOR_AGENTS.md (why, in a sentence) — then the update waits for every agent as it always
# did.
BACKEND_CONTAINER="${PROJECT}-backend-1"
#: How long the update waits for the work in flight to reach its boundary (seconds) — Director 01.01.2027: 20 min
#: (DEV-1331) —, how long for a deploy to a customer to end — 30 min, as before DEV-1333: a deploy a restart cut off is
#: worse than a longer wait — and how often it asks.
UPDATE_WAIT_CAP=1200
DEPLOY_WAIT_CAP=1800
UPDATE_WAIT_STEP=15
PAUSE=(docker exec "$BACKEND_CONTAINER" python -m backend.cli.update_pause)
#: DEV-579 — how a cockpit from before DEV-1333 is told that the update is coming: a file in its own /tmp.
LEGACY_UPDATE_FLAG="/tmp/nex-studio-visual-update"
PAUSED=0  # the pause is begun in the cockpit's database
LEGACY=0  # …or a cockpit from before DEV-1333 was told by its file
RESTARTED=0

# The counts "agents poradca deploys skusac verifikacia skusac_paused verifikacia_paused update_paused knows" on stdout
# (``knows`` — the cockpit can pause its work, DEV-1333). Status 1: the cockpit cannot say and the update goes on (it
# does not run, or is too old to say); 2: it must not go on — said on stderr (a command substitution cannot ``die``).
busy_counts() {
  local body code
  body="$(mktemp)"
  code="$(curl -s --max-time 10 -o "$body" -w '%{http_code}' "$BUSY_URL" 2>/dev/null || true)"
  case "$code" in
    200) ;;
    000) rm -f "$body"; echo "⚠️  kokpit neodpovedá (${BUSY_URL}) — nebeží, takže v ňom nič nebeží." >&2; return 1 ;;
    404) rm -f "$body"; echo "⚠️  kokpit ešte nevie povedať, či niečo beží (stará verzia) — over ručne." >&2; return 1 ;;
    *) rm -f "$body"; [[ -n "$FORCE_REASON" ]] && return 1
       echo "ODMIETNUTÉ: kokpit nevie povedať, či niečo beží (HTTP ${code:-?}) — bez toho backend nereštartujem. Ak to musí byť teraz: --aj-ked-bezi \"dôvod\"." >&2
       return 2 ;;
  esac
  python3 - "$body" <<'PY' || { rm -f "$body"; echo "ODMIETNUTÉ: kokpit odpovedal na otázku, či niečo beží, nečitateľne." >&2; return 2; }
import json, sys
n = json.load(open(sys.argv[1], encoding="utf-8"))
keys = ("agents_working", "poradca_answering", "deploys_running", "skusac_running", "verifikacia_running",
        "skusac_paused", "verifikacia_paused", "update_paused")
print(*(int(n.get(k) or 0) for k in keys), int("update_paused" in n))
PY
  rm -f "$body"
}

# What runs, in a sentence: "agent pracuje na 1 stavbe, 2 nasadenia, 1 Verifikácia".
busy_words() {
  local agents="$1" poradca="$2" deploys="$3" skusac="${4:-0}" verif="${5:-0}" parts=()
  (( agents )) && parts+=("agent pracuje na ${agents} $( (( agents == 1 )) && echo stavbe || echo stavbách)")
  (( poradca )) && parts+=("Poradca odpovedá na ${poradca} $( (( poradca == 1 )) && echo otázku || { (( poradca < 5 )) && echo otázky || echo otázok; })")
  (( deploys )) && parts+=("${deploys} $( (( deploys == 1 )) && echo nasadenie || { (( deploys < 5 )) && echo nasadenia || echo nasadení; })")
  (( skusac )) && parts+=("Tester UAT u ${skusac} $( (( skusac == 1 )) && echo zákazníka || echo zákazníkov)")
  (( verif )) && parts+=("${verif} $( (( verif == 1 )) && echo Verifikácia || { (( verif < 5 )) && echo Verifikácie || echo Verifikácií; })")
  local IFS=","; echo "${parts[*]}" | sed 's/,/, /g'
}

# Right before the restart: nothing new starts in the cockpit from now on (DEV-1333; DEV-579 for an older cockpit) — for
# as long as the longest wait.
pause_work() {
  local wait=$(( UPDATE_WAIT_CAP > DEPLOY_WAIT_CAP ? UPDATE_WAIT_CAP : DEPLOY_WAIT_CAP ))
  if "${PAUSE[@]}" begin --wait-seconds "$wait" >/dev/null 2>&1; then
    PAUSED=1
  elif docker exec "$BACKEND_CONTAINER" touch "$LEGACY_UPDATE_FLAG" 2>/dev/null; then
    LEGACY=1
  else
    echo "⚠️  aktualizáciu sa nepodarilo ohlásiť v kokpite — nová práca by sa mohla medzitým spustiť." >&2
  fi
}

# An update that stops before the restart gives the paused work back: it goes on where it waits.
resume_work() {
  [[ "$RESTARTED" == 1 ]] && return 0
  if [[ "$PAUSED" == 1 ]]; then
    "${PAUSE[@]}" withdraw >/dev/null 2>&1 || true
  fi
  if [[ "$LEGACY" == 1 ]]; then
    docker exec "$BACKEND_CONTAINER" rm -f "$LEGACY_UPDATE_FLAG" 2>/dev/null || true
  fi
  return 0
}
trap resume_work EXIT

# What the update waits for, from busy_check's counts: ``boundary`` — the work short of its boundary (DEV-1333) —, the
# ``deploys`` to customers, ``short`` both and ``said`` in a sentence. An older cockpit: its deploys only (Poradca and
# Verifikácia ran again there, DEV-578).
shortfall() {
  if (( old )); then
    boundary=0; said="$(busy_words 0 0 "$deploys")"
  else
    boundary=$(( poradca + skusac + verif )); said="$(busy_words 0 "$poradca" "$deploys" "$skusac" "$verif")"
  fi
  short=$(( boundary + deploys ))
}

# ``first`` before the build — it only says; ``final`` right before the restart — it pauses the work and waits until
# everything in flight stands at its boundary.
busy_check() {
  local phase="$1" counts agents poradca deploys skusac verif skusac_paused verif_paused paused knows said builders
  local old boundary short waited=0
  [[ "$TARGET" == "frontend" ]] && return 0
  [[ "$phase" == "final" ]] && pause_work
  counts="$(busy_counts)" || { (( $? == 2 )) && exit 1; return 0; }
  read -r agents poradca deploys skusac verif skusac_paused verif_paused paused knows <<<"$counts"
  said="$(busy_words "$agents" "$poradca" "$deploys" "$skusac" "$verif")"
  if [[ -n "$VERSION" && -f "docs/specs/versions/v${VERSION}/WAIT_FOR_AGENTS.md" ]]; then
    [[ -z "$said" ]] && return 0
    if [[ -n "$FORCE_REASON" ]]; then
      echo "⚠️  nasadzujem napriek tomu, že beží: ${said} — dôvod: ${FORCE_REASON}" >&2
      return 0
    fi
    die "v kokpite práve beží: ${said}. Verzia v${VERSION} mení spôsob behu Staviteľa (docs/specs/versions/v${VERSION}/WAIT_FOR_AGENTS.md), takže reštart by to prerušil — počkaj, kým dobehne. Ak to musí byť teraz: --aj-ked-bezi \"dôvod\"."
  fi
  # A cockpit from before DEV-1333: it cannot pause its work, its Verifikácia and Poradca ran again (DEV-578).
  old=0; [[ "$LEGACY" == 1 || "$knows" == 0 ]] && old=1
  # A Verifikácia is a build at work too; the Staviteľ's turns are the rest, and they outlive the restart (DEV-577).
  builders=$(( agents > verif + verif_paused ? agents - verif - verif_paused : 0 ))
  if (( old )); then
    said="$(busy_words "$agents" "$poradca" 0)"
    [[ -n "$said" ]] && echo "ℹ️  ${said} — pracujú ďalej, aktualizácia ich neprerušuje (DEV-577, DEV-578)." >&2
  elif (( builders )); then
    echo "ℹ️  $(busy_words "$builders" 0 0) — pracujú ďalej, aktualizácia ich neprerušuje (DEV-577)." >&2
  fi
  # DEV-998 — a cockpit from before DEV-1333 cannot pause a run of Tester UAT: a restart would close it unfinished.
  if (( skusac && old )); then
    if [[ -n "$FORCE_REASON" ]]; then
      echo "⚠️  nasadzujem napriek tomu, že beží: $(busy_words 0 0 0 "$skusac") — dôvod: ${FORCE_REASON}" >&2
    else
      die "v NEX Studio Visual práve beží $(busy_words 0 0 0 "$skusac") a táto verzia kokpitu ho ešte nevie pozastaviť — reštart by behy prerušil a ich karty by ostali „Tester nedokončil“. Počkaj, kým dobehnú, alebo ich zastav na stránke UAT. Ak to musí byť teraz: --aj-ked-bezi \"dôvod\"."
    fi
  fi
  shortfall
  (( short )) || return 0
  if [[ "$phase" == "first" ]]; then
    echo "ℹ️  beží: ${said} — pred reštartom sa nové nezačne a rozbehnuté dobehne po najbližšiu hranicu; po aktualizácii pokračuje samo." >&2
    return 0
  fi
  if [[ -n "$FORCE_REASON" ]]; then
    echo "⚠️  nasadzujem napriek tomu, že beží: ${said} — dôvod: ${FORCE_REASON}" >&2
    return 0
  fi
  while (( short )); do
    if (( ! old )) && [[ "$PAUSED" == 1 && "$paused" == 0 ]]; then
      die "pozastavenie práce v kokpite medzitým skončilo (backend sa reštartoval, alebo ho niekto zrušil) — nič nereštartujem; aktualizáciu spusti znova."
    fi
    (( boundary && waited >= UPDATE_WAIT_CAP )) \
      && die "ani po $((UPDATE_WAIT_CAP / 60)) min nie je na hranici: ${said} — reštart by to prerušil. Pozastavenie som zrušil, práca pokračuje; aktualizáciu skús neskôr."
    (( deploys && waited >= DEPLOY_WAIT_CAP )) \
      && die "nasadenia u zákazníkov bežia aj po $((DEPLOY_WAIT_CAP / 60)) min ($(busy_words 0 0 "$deploys")) — reštart by ich prerušil. Pozastavenie som zrušil, práca pokračuje; aktualizáciu skús neskôr."
    echo "… čakám, kým dobehne po najbližšiu hranicu: ${said} (nové sa medzitým nezačne)" >&2
    sleep "$UPDATE_WAIT_STEP"
    waited=$((waited + UPDATE_WAIT_STEP))
    counts="$(busy_counts)" || { (( $? == 2 )) && exit 1; return 0; }
    read -r agents poradca deploys skusac verif skusac_paused verif_paused paused knows <<<"$counts"
    shortfall
  done
  if (( skusac_paused + verif_paused )); then
    echo "ℹ️  na hranici pozastavené: $(busy_words 0 0 0 "$skusac_paused" "$verif_paused") — po aktualizácii pokračuje samo, hotové sa neopakuje." >&2
  fi
  return 0
}

# After the restart (DEV-1333): the new backend ended the pause at its start and let the paused work go on. A pause
# that stands is withdrawn here — the cockpit would start nothing new — and said; the update then ends with 1.
pause_ended_after_restart() {
  [[ "$PAUSED" == 1 ]] || return 0
  local state
  state="$("${PAUSE[@]}" status 2>/dev/null | head -1)" || state=""
  if [[ "$state" == "none" ]]; then
    echo "==> pozastavená práca pokračuje sama — nový backend pozastavenie ukončil"
    return 0
  fi
  echo "⚠️  pozastavenie práce po reštarte neskončilo samo (${state:-kokpit neodpovedá}) — ruším ho, aby práca pokračovala." >&2
  "${PAUSE[@]}" withdraw >/dev/null 2>&1 \
    || echo "⚠️  ani zrušiť sa ho nepodarilo — over: docker exec ${BACKEND_CONTAINER} python -m backend.cli.update_pause status" >&2
  return 1
}
busy_check first

# ── Refusals ────────────────────────────────────────────────────────────────────────────────────────
# Each of these is a way the old script could have deployed somewhere other than the live stack. A
# deploy script that guesses is worse than no deploy script, because it looks like it worked.

[[ -f "$COMPOSE" ]] || die "compose súbor $COMPOSE neexistuje. Presne toto robil starý skript — ukazoval na cestu, ktorá tu nie je."

RUNNING="$(docker ps --filter "label=com.docker.compose.project=${PROJECT}" --format '{{.Names}}' | sort | tr '\n' ' ')"
[[ -n "$RUNNING" ]] || die "z projektu ${PROJECT} nebeží ani jeden kontajner. Nasadzoval by som vedľa toho, čo je naozaj v prevádzke."

CONFIGURED="$(docker inspect "${PROJECT}-backend-1" --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}' 2>/dev/null || true)"
[[ "$CONFIGURED" == "$COMPOSE" ]] || die "bežiace kontajnery pochádzajú z '${CONFIGURED}', nie z '${COMPOSE}'. Nasadenie by vyrobilo druhý stack."

# The HIGHEST of the two, not the backend's. A screen-only deploy moves the frontend alone, so the two
# services sit on different versions until the next full one — reading either in isolation would propose
# a version that already exists and silently redeploy an old image under a new name.
# ``\K`` rather than a lookbehind: the two image names differ in length and PCRE lookbehind must be
# fixed-width, so the alternation would abort the whole script.
CURRENT="$(grep -oP "image: (?:${BACKEND_IMAGE}|${FRONTEND_IMAGE}):v\K[0-9]+\.[0-9]+\.[0-9]+" "$COMPOSE" \
  | sort -t. -k1,1n -k2,2n -k3,3n | tail -1)"
[[ -n "$CURRENT" ]] || die "v compose sa nedá prečítať súčasná verzia obrazov ${BACKEND_IMAGE} / ${FRONTEND_IMAGE}."

if [[ -z "$VERSION" ]]; then
  VERSION="$(awk -F. '{printf "%s.%s.%d", $1, $2, $3 + 1}' <<<"$CURRENT")"
fi

echo "==> stack:      ${PROJECT}  (${COMPOSE})"
echo "==> beží:       ${RUNNING}"
echo "==> verzia:     v${CURRENT}  →  v${VERSION}"
echo "==> nasadzujem: ${TARGET}"

# The version being deployed MUST ship a release note (ICCINT-28). For a generated app NEX Studio writes
# this file itself from the version's epics; it does not build ITSELF that way, so its own note is written
# by hand — and until now nothing here wrote it or asked for it, so a deploy without one passed in silence.
# That is exactly what the v4.0.96 note complained about, and it recurred within a DAY of being written:
# the Aktualizácie tab sat at v4.0.96 while the app ran v4.1.3, seven releases with nothing said about them.
# Checked BEFORE the --dry-run exit on purpose — a dry-run that passes where the real deploy refuses is a
# trap, and the whole point is to find out now rather than after the images are built.
NOTE="${REPO_ROOT}/docs/specs/versions/v${VERSION}/RELEASE_NOTES.md"
[[ -s "$NOTE" ]] || die "v${VERSION} nemá poznámku k vydaniu. Napíš ju do ${NOTE} — jednou-dvoma vetami po slovensky, čo z toho má ten, kto aplikáciu používa (nie čo sa zmenilo v kóde). Bez nej sa v Aktualizáciách toto vydanie nikdy neobjaví."

if [[ "$DRY_RUN" == "1" ]]; then
  echo "==> --dry-run: nič sa nestavia ani nemení."
  exit 0
fi

cd "$REPO_ROOT"

# ── Build ───────────────────────────────────────────────────────────────────────────────────────────
if [[ "$TARGET" == "all" || "$TARGET" == "backend" ]]; then
  docker build -f Dockerfile -t "${BACKEND_IMAGE}:v${VERSION}" .
  docker build -t "${SKUSAC_IMAGE}:v${VERSION}" docker/skusac-browser
fi
if [[ "$TARGET" == "all" || "$TARGET" == "frontend" ]]; then
  # The version is baked into the bundle so the sidebar shows what is actually deployed. Never hardcode
  # it in a manual `docker build` — that is how the screen starts lying about which version you are on.
  docker build -f frontend/Dockerfile -t "${FRONTEND_IMAGE}:v${VERSION}" \
    --build-arg VITE_API_BASE_URL="" --build-arg VITE_APP_VERSION="${VERSION}" ./frontend
fi

# Asked again: the build took minutes and work may have started meanwhile (DEV-193). Before the compose is rewritten,
# so a refusal leaves it naming the images that really run.
busy_check final

# ── Rewrite the live compose ────────────────────────────────────────────────────────────────────────
# ONLY the image tags. Routing, ports, volumes and env are hand-maintained on this file and nothing here
# may touch them.
cp -a "$COMPOSE" "${COMPOSE}.bak-${CURRENT}"

SERVICES=()
if [[ "$TARGET" == "all" || "$TARGET" == "backend" ]]; then
  sed -i "s|image: ${BACKEND_IMAGE}:v[0-9.]*|image: ${BACKEND_IMAGE}:v${VERSION}|" "$COMPOSE"
  # ``APP_VERSION`` is what /health reports. Its default in the compose had been left at 4.0.78 while the
  # image moved on sixteen deploys, so the backend spent all of them claiming to be a version it was not.
  # A version that is only right when somebody remembers to update it will be wrong; bump it with the tag.
  sed -i "s|APP_VERSION: \"\${APP_VERSION:-[0-9.]*}\"|APP_VERSION: \"\${APP_VERSION:-${VERSION}}\"|" "$COMPOSE"
  SERVICES+=(backend)
fi
if [[ "$TARGET" == "all" || "$TARGET" == "frontend" ]]; then
  sed -i "s|image: ${FRONTEND_IMAGE}:v[0-9.]*|image: ${FRONTEND_IMAGE}:v${VERSION}|" "$COMPOSE"
  SERVICES+=(frontend)
fi

echo "==> zmeny v compose:"
diff "${COMPOSE}.bak-${CURRENT}" "$COMPOSE" || true

# ── Up ──────────────────────────────────────────────────────────────────────────────────────────────
RESTARTED=1  # DEV-579, DEV-1333: the backend about to start is new — it ends the pause itself, nothing to withdraw
docker compose -f "$COMPOSE" up -d --force-recreate --wait "${SERVICES[@]}"

echo "==> nasadené v${VERSION}"
docker ps --filter "label=com.docker.compose.project=${PROJECT}" --format '    {{.Names}}  {{.Image}}  {{.Status}}'
PAUSE_LEFT=0
pause_ended_after_restart || PAUSE_LEFT=1

# ── Rozišli sa polovice? ────────────────────────────────────────────────────────────────────────────
# ICCINT-128. Nasadenie jednej polovice je legitímne a pri zmenách bez obrazoviek aj odporúčané —
# nechá bežiacu stavbu na pokoji. Lenže druhá polovica potom nesie staré číslo a NIKDE to nebolo
# vidieť: 14.09.2026 panel hlásil v4.38.0, kým backend bežal v4.38.4. Nech to vie aj ten, kto
# nasadzuje, nie len ten, kto sa neskôr pozerá na obrazovku.
BE_TAG="$(grep -oP "image: ${BACKEND_IMAGE}:v\K[0-9.]+" "$COMPOSE" | head -1)"
FE_TAG="$(grep -oP "image: ${FRONTEND_IMAGE}:v\K[0-9.]+" "$COMPOSE" | head -1)"
if [[ -n "$BE_TAG" && -n "$FE_TAG" && "$BE_TAG" != "$FE_TAG" ]]; then
  echo
  echo "⚠️  POLOVICE SA LÍŠIA:  backend v${BE_TAG}  ·  frontend v${FE_TAG}"
  echo "    Panel v kokpite to odteraz ukáže obom číslami, takže nikto nenahlási nesprávne vydanie."
  echo "    Ak to tak nemá zostať:  scripts/deploy-prod.sh --version ${BE_TAG} frontend"
fi

# ── Old versions (DEV-758) ──────────────────────────────────────────────────────────────────────────
# Every deploy built two images and nothing removed them — 1 130 of them on 14.12.2026, the disk of ANDROS at 85 %
# (ICCINT-342). Only now, with the new stack up: a deploy that failed has left by ``set -e`` above and keeps every
# image. A clean-up that cannot run says what stayed and leaves the deploy as it is.
"${REPO_ROOT}/scripts/prune-cockpit-images.sh" "$VERSION" \
  || echo "⚠️  nasadenie je hotové, len staré obrazy kokpitu ostali (dôvod vyššie) — uprac ich: scripts/prune-cockpit-images.sh ${VERSION}" >&2

# DEV-1333 — a pause the new backend did not end was withdrawn above; the update says so by how it ends.
exit "$PAUSE_LEFT"
