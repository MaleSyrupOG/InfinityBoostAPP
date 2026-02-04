#!/usr/bin/env bash
#
# Phase 5 Frontend Dependencies (Safe) - Verification Script
#
# Validates that all safe frontend dependency upgrades are complete and the
# build toolchain produces working output.
#
# Usage:
#   bash scripts/verify_phase05.sh
#   bash scripts/verify_phase05.sh --skip-docker
#
# Exit codes:
#   0  All checks passed
#   1  One or more checks failed

set -euo pipefail

FRONTEND_DIR="$(cd "$(dirname "$0")/../frontend" && pwd)"
SKIP_DOCKER=false

for arg in "$@"; do
  case "$arg" in
    --skip-docker) SKIP_DOCKER=true ;;
  esac
done

PASSED=0
FAILED=0
TOTAL=0

pass() {
  PASSED=$((PASSED + 1))
  TOTAL=$((TOTAL + 1))
  echo "[PASS] $1"
}

fail() {
  FAILED=$((FAILED + 1))
  TOTAL=$((TOTAL + 1))
  echo "[FAIL] $1: $2"
}

echo "=== Phase 5: Frontend Dependencies (Safe) - Verification ==="
echo ""

# Check 1: @vitejs/plugin-react is v5.x (FDEP-03)
echo "--- FDEP-03: @vitejs/plugin-react version ---"
PLUGIN_VERSION=$(cd "$FRONTEND_DIR" && npm ls @vitejs/plugin-react --depth=0 2>/dev/null | grep '@vitejs/plugin-react@' | grep -oP '@\d+\.\d+\.\d+' | head -1)
if [[ "$PLUGIN_VERSION" =~ ^@5\. ]]; then
  pass "@vitejs/plugin-react ${PLUGIN_VERSION}"
else
  fail "@vitejs/plugin-react version" "expected 5.x, got ${PLUGIN_VERSION:-unknown}"
fi

# Check 2: @tanstack/react-query at latest v5 patch (FDEP-01)
echo "--- FDEP-01: @tanstack/react-query version ---"
TQ_OUTDATED=$(cd "$FRONTEND_DIR" && npm outdated @tanstack/react-query 2>/dev/null || true)
if [ -z "$TQ_OUTDATED" ]; then
  TQ_VERSION=$(cd "$FRONTEND_DIR" && npm ls @tanstack/react-query --depth=0 2>/dev/null | grep '@tanstack/react-query@' | grep -oP '@\d+\.\d+\.\d+' | head -1)
  pass "@tanstack/react-query ${TQ_VERSION} (at latest)"
else
  fail "@tanstack/react-query" "outdated: $TQ_OUTDATED"
fi

# Check 3: axios at latest stable (FDEP-04)
echo "--- FDEP-04: axios version ---"
AXIOS_OUTDATED=$(cd "$FRONTEND_DIR" && npm outdated axios 2>/dev/null || true)
if [ -z "$AXIOS_OUTDATED" ]; then
  AXIOS_VERSION=$(cd "$FRONTEND_DIR" && npm ls axios --depth=0 2>/dev/null | grep 'axios@' | grep -oP '@\d+\.\d+\.\d+' | head -1)
  pass "axios ${AXIOS_VERSION} (at latest)"
else
  fail "axios" "outdated: $AXIOS_OUTDATED"
fi

# Check 4: autoprefixer at latest patch (FDEP-05 partial)
echo "--- FDEP-05: autoprefixer version ---"
AP_OUTDATED=$(cd "$FRONTEND_DIR" && npm outdated autoprefixer 2>/dev/null || true)
if [ -z "$AP_OUTDATED" ]; then
  AP_VERSION=$(cd "$FRONTEND_DIR" && npm ls autoprefixer --depth=0 2>/dev/null | grep 'autoprefixer@' | grep -oP '@\d+\.\d+\.\d+' | head -1)
  pass "autoprefixer ${AP_VERSION} (at latest)"
else
  fail "autoprefixer" "outdated: $AP_OUTDATED"
fi

# Check 5: TypeScript at latest stable (FDEP-02)
echo "--- FDEP-02: TypeScript version ---"
TS_OUTDATED=$(cd "$FRONTEND_DIR" && npm outdated typescript 2>/dev/null || true)
if [ -z "$TS_OUTDATED" ]; then
  TS_VERSION=$(cd "$FRONTEND_DIR" && npm ls typescript --depth=0 2>/dev/null | grep 'typescript@' | grep -oP '@\d+\.\d+\.\d+' | head -1)
  pass "typescript ${TS_VERSION} (at latest)"
else
  fail "typescript" "outdated: $TS_OUTDATED"
fi

# Check 6: postcss at latest (FDEP-05 partial)
echo "--- FDEP-05: postcss version ---"
PC_OUTDATED=$(cd "$FRONTEND_DIR" && npm outdated postcss 2>/dev/null || true)
if [ -z "$PC_OUTDATED" ]; then
  PC_VERSION=$(cd "$FRONTEND_DIR" && npm ls postcss --depth=0 2>/dev/null | grep 'postcss@' | grep -oP '@\d+\.\d+\.\d+' | head -1)
  pass "postcss ${PC_VERSION} (at latest)"
else
  fail "postcss" "outdated: $PC_OUTDATED"
fi

# Check 7: No duplicate react instances
echo "--- React deduplication check ---"
# npm ls react shows the root react@ plus deduped references throughout the tree.
# A "duplicate" is a non-deduped, non-root react@ line. The root line (no indent marker)
# is expected; all others should say "deduped".
REACT_NON_DEDUPED=$(cd "$FRONTEND_DIR" && npm ls react 2>/dev/null | grep 'react@' | grep -v 'deduped' | wc -l | tr -d '[:space:]')
if [ "$REACT_NON_DEDUPED" -le 1 ]; then
  pass "Single react instance (no duplicates)"
else
  fail "React deduplication" "$REACT_NON_DEDUPED non-deduped react instances found (expected 1)"
fi

# Check 8: TypeScript compilation (zero errors)
echo "--- TypeScript compilation ---"
if (cd "$FRONTEND_DIR" && npx tsc --noEmit 2>&1); then
  pass "TypeScript compilation (zero errors)"
else
  fail "TypeScript compilation" "tsc --noEmit failed"
fi

# Check 9: Production build (zero errors)
echo "--- Production build ---"
BUILD_OUTPUT=$(cd "$FRONTEND_DIR" && npm run build 2>&1)
BUILD_EXIT=$?
if [ $BUILD_EXIT -eq 0 ]; then
  # Check for deprecation warnings in build output
  DEPRECATION_COUNT=$(echo "$BUILD_OUTPUT" | grep -ci 'deprecat' || true)
  DEPRECATION_COUNT=$(echo "$DEPRECATION_COUNT" | tr -d '[:space:]')
  DEPRECATION_COUNT=${DEPRECATION_COUNT:-0}
  if [ "$DEPRECATION_COUNT" -eq 0 ]; then
    pass "Production build (zero errors, zero deprecation warnings)"
  else
    fail "Production build" "$DEPRECATION_COUNT deprecation warnings found"
  fi
else
  fail "Production build" "npm run build exited with code $BUILD_EXIT"
fi

# Check 10: No safe-upgradeable packages remaining
echo "--- Safe package audit ---"
SAFE_OUTDATED=$(cd "$FRONTEND_DIR" && npm outdated 2>/dev/null || true)
# Filter to only show non-excluded packages
SAFE_REMAINING=0
while IFS= read -r line; do
  # Skip header line and excluded packages (React-entangled + deferred)
  if echo "$line" | grep -qE '^(Package|@types/react|react |react-dom|react-router-dom|tailwindcss|vite )'; then
    continue
  fi
  if [ -n "$line" ]; then
    SAFE_REMAINING=$((SAFE_REMAINING + 1))
  fi
done <<< "$SAFE_OUTDATED"
if [ "$SAFE_REMAINING" -eq 0 ]; then
  pass "All safe packages at latest versions"
else
  fail "Safe package audit" "$SAFE_REMAINING safe packages still outdated"
fi

# Check 11: Docker build (optional)
if [ "$SKIP_DOCKER" = false ]; then
  echo "--- Docker build ---"
  if (cd "$(dirname "$0")/.." && docker compose build frontend 2>&1 | tail -5); then
    pass "Docker build succeeded"
  else
    fail "Docker build" "docker compose build frontend failed"
  fi
else
  echo "--- Docker build (SKIPPED) ---"
fi

# Summary
echo ""
echo "=== Version Summary ==="
(cd "$FRONTEND_DIR" && npm ls @tanstack/react-query axios @vitejs/plugin-react autoprefixer postcss typescript --depth=0 2>/dev/null) || true

echo ""
echo "=== Results ==="
echo "$PASSED/$TOTAL checks passed"
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED checks FAILED"
  exit 1
fi
echo "All checks passed."
exit 0
