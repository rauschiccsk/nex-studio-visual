#!/usr/bin/env bash
#
# The secret check before a commit (DEV-770): gitleaks over what is about to be committed — the staged changes — with
# the version and fingerprint that CI's „Secrets“ job pins in .github/workflows/ci.yml. That file is the one place the
# pin lives (DEV-711 keeps CI's step identical to the one every project gets); this script reads it, never a copy.
#
# 16.12.2026 (DEV-769) CI stopped on test passwords written into a new test: the pre-commit hook ran ruff, the types,
# eslint and the contract check, but not gitleaks, so only CI caught it and a second commit fixed it.
#
# The tool is downloaded once per version into the clone's git directory and checked against its fingerprint before
# every run. No check, no commit: a pin that cannot be read, a download that fails or a fingerprint that does not match
# stops the commit — the check is never skipped quietly.

set -euo pipefail

WORKFLOW=.github/workflows/ci.yml

cd "$(git rev-parse --show-toplevel)"

# The value of one key of CI's secret step — exactly one in the workflow, or the check does not know what to run.
pin() {
    local key=$1 values
    values=$(sed -n "s/^ *${key}: \"\([^\"]*\)\"\$/\1/p" "${WORKFLOW}")
    if [[ -z "${values}" || "${values}" == *$'\n'* ]]; then
        echo "❌ ${WORKFLOW} must pin ${key} exactly once — the secret check does not know which gitleaks to run." >&2
        exit 1
    fi
    printf '%s' "${values}"
}

version=$(pin GITLEAKS_VERSION)
fingerprint=$(pin GITLEAKS_SHA256)

cache="$(git rev-parse --git-common-dir)/gitleaks/${version}"
archive="${cache}/gitleaks.tar.gz"
if [[ ! -f "${archive}" ]]; then
    mkdir -p "${cache}"
    url="https://github.com/gitleaks/gitleaks/releases/download/v${version}/gitleaks_${version}_linux_x64.tar.gz"
    if ! curl -sSfL -o "${archive}.part" "${url}"; then
        rm -f "${archive}.part"
        echo "❌ gitleaks ${version} could not be downloaded (${url}) — the commit waits for the secret check." >&2
        exit 1
    fi
    mv "${archive}.part" "${archive}"
fi

if ! echo "${fingerprint}  ${archive}" | sha256sum -c --quiet - > /dev/null 2>&1; then
    rm -f "${archive}"
    echo "❌ The downloaded gitleaks ${version} is not the one CI pins (sha256 ${fingerprint}) — it was not run and" >&2
    echo "   was removed; the next commit downloads it again." >&2
    exit 1
fi

tool=$(mktemp -d)
trap 'rm -f "${tool}/gitleaks"; rmdir "${tool}"' EXIT
tar -xzf "${archive}" -C "${tool}" gitleaks

# --verbose: without it gitleaks says only how many it found — not the file, the line, nor the fingerprint that
# .gitleaksignore takes; --redact keeps the secret itself out of the output.
if ! "${tool}/gitleaks" git . --pre-commit --staged --redact --verbose --no-banner --exit-code 1; then
    echo ""
    echo "Take the secret out of the change. A test value that is no secret goes into .gitleaksignore: its fingerprint"
    echo "(above) on one line, and the reason as a comment on the line right above it."
    exit 1
fi
