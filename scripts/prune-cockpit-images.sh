#!/usr/bin/env bash
#
# Keep the cockpit's images of the newest versions — and every image a container uses — and remove the rest (DEV-758).
#
# Every deploy builds its images (nex-studio-visual-backend and -frontend, from DEV-978 -skusac-browser too, tagged with
# the version) and nothing removed them: 14.12.2026 ANDROS held 1 130 of them from 578 versions and its disk reached 85 % (ICCINT-342). The newest
# KEEP versions stay, so going back to the previous version stays possible.
#
# scripts/deploy-prod.sh runs it after the new stack is up; it can be run by hand too.
#
# Usage:
#   scripts/prune-cockpit-images.sh [--dry-run] <deployed version X.Y.Z>
#
# Nothing is removed — exit 1, said in a sentence — when the containers cannot be read, or when the deployed version
# is not among the kept ones (a deploy of an older version with --version): the list would then be wrong.

set -uo pipefail

BACKEND_IMAGE="nex-studio-visual-backend"
FRONTEND_IMAGE="nex-studio-visual-frontend"
SKUSAC_IMAGE="nex-studio-visual-skusac-browser"
KEEP="${NSV_KEEP_VERSIONS:-5}"

DRY_RUN=0
DEPLOYED=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    *) DEPLOYED="$1"; shift ;;
  esac
done

refuse() { echo "STARÉ OBRAZY OSTALI: $*" >&2; exit 1; }

[[ "$DEPLOYED" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || refuse "chýba nasadená verzia v tvare X.Y.Z (dostal som '${DEPLOYED}')."

USED="$(docker ps -a --format '{{.Image}}')" || refuse "zoznam kontajnerov sa nedal prečítať — nemažem nič."
IMAGES="$(docker images --format '{{.Repository}}:{{.Tag}}')" || refuse "zoznam obrazov sa nedal prečítať — nemažem nič."
TAGGED="$(grep -E "^(${BACKEND_IMAGE}|${FRONTEND_IMAGE}|${SKUSAC_IMAGE}):v[0-9]+\.[0-9]+\.[0-9]+$" <<<"$IMAGES")"
[[ -n "$TAGGED" ]] || refuse "žiadny obraz kokpitu s číslom verzie — nemažem nič."

# Numerically, so 1.0.10 is newer than 1.0.9.
VERSIONS="$(sed 's/.*:v//' <<<"$TAGGED" | sort -t. -k1,1n -k2,2n -k3,3n -u)"
KEPT="$(tail -n "$KEEP" <<<"$VERSIONS")"
grep -qxF "$DEPLOYED" <<<"$KEPT" \
  || refuse "nasadená v${DEPLOYED} nie je medzi ${KEEP} najnovšími verziami ($(paste -sd' ' <<<"$KEPT")) — nemažem nič."

removed=0
failed=0
while read -r image; do
  grep -qxF "${image##*:v}" <<<"$KEPT" && continue
  grep -qxF "$image" <<<"$USED" && continue
  if [[ "$DRY_RUN" == 1 ]]; then
    echo "zmazal by som: ${image}"
    removed=$((removed + 1))
  elif docker rmi "$image" >/dev/null 2>&1; then
    removed=$((removed + 1))
  else
    failed=$((failed + 1))
    echo "nezmazaný: ${image}" >&2
  fi
done <<<"$TAGGED"

echo "==> staré obrazy kokpitu: $([[ "$DRY_RUN" == 1 ]] && echo "na zmazanie" || echo "zmazané") ${removed}, nezmazané ${failed}; ponechané verzie $(paste -sd' ' <<<"$KEPT")"
