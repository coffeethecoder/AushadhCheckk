#!/usr/bin/env bash
#
# AushadhCheck — local development setup. Native, no Docker.
#
#   ./setup.sh              frontend + backend + ingestion  (what most people need)
#   ./setup.sh --ml         also set up ml-service (heavy: torch + paddle, ~3 GB)
#   ./setup.sh --frontend   frontend only
#
# Safe to re-run. Existing venvs and an existing .env are left alone.

set -euo pipefail
cd "$(dirname "$0")"

BOLD=$(tput bold 2>/dev/null || true); DIM=$(tput dim 2>/dev/null || true)
RED=$(tput setaf 1 2>/dev/null || true); GRN=$(tput setaf 2 2>/dev/null || true)
YLW=$(tput setaf 3 2>/dev/null || true); OFF=$(tput sgr0 2>/dev/null || true)

ok()   { echo "  ${GRN}✓${OFF} $*"; }
warn() { echo "  ${YLW}!${OFF} $*"; }
die()  { echo "  ${RED}✗${OFF} $*" >&2; exit 1; }
step() { echo; echo "${BOLD}$*${OFF}"; }

WANT_ML=0
ONLY_FRONTEND=0
for arg in "$@"; do
  case "$arg" in
    --ml)       WANT_ML=1 ;;
    --frontend) ONLY_FRONTEND=1 ;;
    -h|--help)  sed -n '3,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *)          die "Unknown option: $arg" ;;
  esac
done

# -----------------------------------------------------------------------------
step "1/5  Checking prerequisites"

NODE_OK=0
if command -v node >/dev/null 2>&1; then
  NODE_MAJOR=$(node -p 'process.versions.node.split(".")[0]')
  if [ "$NODE_MAJOR" -ge 20 ]; then ok "node $(node -v)"; NODE_OK=1
  else warn "node $(node -v) is too old — need 20 or newer (brew install node)"; fi
else
  warn "node not found — brew install node"
fi

# The project targets Python 3.12: pandas needs >=3.11 and numpy >=3.12, and the
# pinned wheel set is verified against cp312.
PY=""
for cand in python3.12 python3; do
  if command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -c 'import sys; sys.exit(0 if sys.version_info[:2]==(3,12) else 1)' 2>/dev/null; then
      PY="$cand"; break
    fi
  fi
done
if [ -n "$PY" ]; then
  ok "$PY ($($PY -V 2>&1 | cut -d' ' -f2))"
else
  warn "Python 3.12 not found — brew install python@3.12"
  warn "  (found: $(python3 -V 2>&1 || echo none). 3.12 is required for the pinned deps.)"
fi

if [ "$ONLY_FRONTEND" -eq 0 ] && [ -n "$PY" ]; then
  # python-magic needs libmagic for magic-byte upload validation (CLAUDE.md §3.4).
  if [ "$(uname -s)" = "Darwin" ]; then
    if brew list libmagic >/dev/null 2>&1; then ok "libmagic"
    else warn "libmagic missing — brew install libmagic (needed by the backend)"; fi
  fi
fi

# -----------------------------------------------------------------------------
step "2/5  Environment file"

if [ -f .env ]; then
  ok ".env already exists — leaving it alone"
else
  cp .env.example .env
  ok "created .env from .env.example"
  if [ -n "$PY" ] || command -v python3 >/dev/null 2>&1; then
    SECRET=$( { "$PY" 2>/dev/null || python3; } -c 'import secrets; print(secrets.token_urlsafe(48))' )
    python3 - "$SECRET" <<'EOF'
import sys, pathlib
secret = sys.argv[1]
p = pathlib.Path(".env")
p.write_text(
    p.read_text().replace(
        "JWT_SECRET=replace-me-with-at-least-32-bytes-of-random",
        f"JWT_SECRET={secret}",
    )
)
EOF
    ok "generated a JWT_SECRET"
  fi
  warn "set DATABASE_URL and POSTGRES_PASSWORD in .env"
fi

# -----------------------------------------------------------------------------
step "3/5  Frontend"

if [ "$NODE_OK" -eq 1 ]; then
  NPM_LOG=$(mktemp)
  if ( cd frontend && npm ci --no-audit --no-fund ) >"$NPM_LOG" 2>&1; then
    ok "frontend dependencies installed"
  else
    warn "frontend install failed:"
    tail -15 "$NPM_LOG" | sed 's/^/      /'
  fi
  rm -f "$NPM_LOG"
else
  warn "skipped — install node 20+ first, then: cd frontend && npm ci"
fi

# -----------------------------------------------------------------------------
step "4/5  Python services"

setup_service () {
  svc="$1"
  if [ ! -d "$svc" ]; then warn "$svc: directory missing, skipped"; return; fi
  if [ -d "$svc/.venv" ]; then
    ok "$svc: .venv exists — updating dependencies"
  else
    "$PY" -m venv "$svc/.venv"
    ok "$svc: created .venv"
  fi
  "$svc/.venv/bin/pip" install -q --upgrade pip
  if "$svc/.venv/bin/pip" install -q -r "$svc/requirements.txt" && \
    "$svc/.venv/bin/pip" install -q -r "$svc/requirements-dev.txt"; then
    ok "$svc: dependencies installed"
  else
    warn "$svc: dependency install failed — see the output above"
  fi
}

if [ "$ONLY_FRONTEND" -eq 1 ]; then
  ok "skipped (--frontend)"
elif [ -z "$PY" ]; then
  warn "skipped — install Python 3.12 first, then re-run ./setup.sh"
else
  setup_service backend
  setup_service ingestion
  if [ "$WANT_ML" -eq 1 ]; then
    warn "ml-service is heavy (torch + paddle, several GB) — this will take a while"
    setup_service ml-service
  else
    echo "  ${DIM}ml-service skipped. Run ./setup.sh --ml when you start L3 work.${OFF}"
  fi
fi

# -----------------------------------------------------------------------------
step "5/5  Git hooks (optional)"

if command -v pre-commit >/dev/null 2>&1; then
  if [ -d .git ]; then
    pre-commit install >/dev/null && ok "pre-commit hooks installed"
  else
    warn "not a git repository yet — run 'git init' then 'pre-commit install'"
  fi
else
  echo "  ${DIM}pre-commit not installed. Optional: pip install pre-commit && pre-commit install${OFF}"
fi

# -----------------------------------------------------------------------------
cat <<EOF

${BOLD}Done.${OFF} To start working:

  ${BOLD}Frontend${OFF}   cd frontend && npm run dev          ${DIM}→ http://localhost:5173${OFF}
  ${BOLD}Backend${OFF}    cd backend && source .venv/bin/activate && uvicorn app.main:app --reload
                                                    ${DIM}→ http://localhost:8000/health${OFF}

  ${BOLD}Before a PR${OFF}
    cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run test
    cd backend  && source .venv/bin/activate && ruff check . && black --check . && pytest -q

  Read ${BOLD}CLAUDE.md${OFF} §2 (invariants) and §3 (security) before writing code.

EOF
