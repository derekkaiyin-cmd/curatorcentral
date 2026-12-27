#!/usr/bin/env bash
# Daily update runner for 香港藝文節目資訊庫 (public-ready copy).
#
# 1. Saves the current data/dashboard-data.js as the last good copy.
# 2. Runs update_dashboard.py, which downloads the DATA.GOV.HK open data.
#    If a download fails, update_dashboard.py already reuses the last successful
#    source copy in data/last-good/ and the page shows a notice.
# 3. Checks the new data file. If the update failed or the file is broken,
#    restores the last good data/dashboard-data.js.
# 4. Rebuilds the clean publish package dist-site/ (local only, nothing uploaded).
# 5. Writes the result to logs/daily-update.log and logs/last-run.json.
#
# Options:
#   --offline   do not download; rebuild from the saved copies in data/last-good/
#   --no-build  skip rebuilding dist-site/
# Extra arguments are passed to update_dashboard.py (for example --today 2026-12-28).
#
# Nothing is published and no schedule is installed by this script.

set -u
export TZ=Asia/Hong_Kong
export PYTHONDONTWRITEBYTECODE=1

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA="$BASE/data/dashboard-data.js"
LASTGOOD_DIR="$BASE/data/last-good-page"
LASTGOOD="$LASTGOOD_DIR/dashboard-data.js"
LOGDIR="$BASE/logs"
WORK="$BASE/.daily-update-work"
LOCK="$BASE/.daily-update.lock"
PY="${PYTHON:-python3}"

OFFLINE=0
BUILD=1
PASS=()
for arg in "$@"; do
  case "$arg" in
    --offline) OFFLINE=1 ;;
    --no-build) BUILD=0 ;;
    *) PASS+=("$arg") ;;
  esac
done

mkdir -p "$LOGDIR" "$LASTGOOD_DIR" "$WORK"
LOG="$LOGDIR/daily-update.log"

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" "$*" | tee -a "$LOG"; }

# Only one run at a time.
exec 9>"$LOCK"
if command -v flock >/dev/null 2>&1; then
  if ! flock -n 9; then
    log "SKIP another daily update is still running"
    exit 0
  fi
fi

validate() {
  "$PY" - "$1" <<'PYEOF'
import json, sys
try:
    text = open(sys.argv[1], encoding="utf-8").read().strip()
    prefix = "window.DASHBOARD_DATA = "
    if not text.startswith(prefix):
        raise ValueError("missing assignment")
    d = json.loads(text[len(prefix):].rstrip().rstrip(";"))
    for k in ("for_date", "today", "future", "institutions"):
        if k not in d:
            raise ValueError("missing " + k)
    if not isinstance(d["today"], list) or not isinstance(d["future"], list):
        raise ValueError("today/future not lists")
    if len(d["today"]) + len(d["future"]) == 0:
        raise ValueError("no programmes at all")
    if len(d["institutions"]) == 0:
        raise ValueError("no institutions")
    print(json.dumps({"for_date": d["for_date"], "generated_at": d.get("generated_at"),
                      "today": len(d["today"]), "future": len(d["future"]),
                      "institutions": len(d["institutions"]),
                      "fresh": d.get("fresh"), "warnings": d.get("warnings", [])}, ensure_ascii=False))
except Exception as e:
    print("INVALID: %s" % e)
    sys.exit(1)
PYEOF
}

sha() { if [ -f "$1" ]; then sha256sum "$1" | cut -d' ' -f1; else echo none; fi; }

START="$(date '+%Y-%m-%d %H:%M:%S %Z')"
BEFORE_SHA="$(sha "$DATA")"
BEFORE_INFO="$(validate "$DATA" 2>/dev/null || echo '{}')"
log "START mode=$([ $OFFLINE = 1 ] && echo offline || echo download) data_sha_before=$BEFORE_SHA"

# Keep the current page data as the last good copy, if it is valid.
if validate "$DATA" >/dev/null 2>&1; then
  cp -p "$DATA" "$LASTGOOD.tmp" && mv -f "$LASTGOOD.tmp" "$LASTGOOD"
fi

RUN_DIR=""
RC=0
if [ $OFFLINE = 1 ]; then
  # Work on a copy whose downloads point nowhere, so the updater falls back to data/last-good/.
  RUN_DIR="$WORK/offline-run"
  rm -rf "$RUN_DIR"
  mkdir -p "$RUN_DIR/data"
  cp -p "$BASE/update_dashboard.py" "$RUN_DIR/"
  cp -a "$BASE/data/last-good" "$RUN_DIR/data/last-good"
  cp -p "$DATA" "$RUN_DIR/data/dashboard-data.js"
  sed -i -e 's#https://www.lcsd.gov.hk/#https://offline.invalid/#' \
         -e 's#https://fs-open-1304240968.cos.ap-hongkong.myqcloud.com/#https://offline.invalid/#' \
         "$RUN_DIR/update_dashboard.py"
  if grep -q 'lcsd.gov.hk/datagovhk\|myqcloud.com' "$RUN_DIR/update_dashboard.py"; then
    log "ERROR offline copy still contains a download address; not running"
    RC=2
  else
    ( cd "$RUN_DIR" && "$PY" update_dashboard.py "${PASS[@]}" ) >"$WORK/update-output.txt" 2>&1 || RC=$?
    if [ $RC = 0 ] && validate "$RUN_DIR/data/dashboard-data.js" >/dev/null 2>&1; then
      cp "$RUN_DIR/data/dashboard-data.js" "$WORK/new-data.js"
      mv -f "$WORK/new-data.js" "$DATA"
    elif [ $RC = 0 ]; then
      RC=3
    fi
  fi
else
  ( cd "$BASE" && "$PY" update_dashboard.py "${PASS[@]}" ) >"$WORK/update-output.txt" 2>&1 || RC=$?
fi
sed 's/^/    updater: /' "$WORK/update-output.txt" | tee -a "$LOG" >/dev/null

RESULT="ok"
AFTER_INFO=""
if [ $RC = 0 ]; then
  AFTER_INFO="$(validate "$DATA" 2>&1)" || RC=4
fi
if [ $RC != 0 ]; then
  if [ -f "$LASTGOOD" ]; then
    cp -p "$LASTGOOD" "$DATA.restore" && mv -f "$DATA.restore" "$DATA"
    chmod 644 "$DATA"
    RESULT="failed_restored_last_good"
  else
    RESULT="failed_no_last_good"
  fi
  AFTER_INFO="$(validate "$DATA" 2>&1 || true)"
  log "ERROR update failed (exit $RC); $RESULT"
fi
chmod 644 "$DATA" 2>/dev/null || true

AFTER_SHA="$(sha "$DATA")"
CHANGED=false
[ "$BEFORE_SHA" != "$AFTER_SHA" ] && CHANGED=true

BUILD_RC=0
if [ $BUILD = 1 ]; then
  "$PY" "$BASE/scripts/build_public.py" >"$WORK/build-output.txt" 2>&1 || BUILD_RC=$?
  sed 's/^/    build: /' "$WORK/build-output.txt" | tee -a "$LOG" >/dev/null
  [ $BUILD_RC != 0 ] && log "ERROR publish package build failed (exit $BUILD_RC)"
fi

log "END result=$RESULT data_changed=$CHANGED data_sha_after=$AFTER_SHA info=$AFTER_INFO"

"$PY" - "$LOGDIR/last-run.json" "$START" "$RESULT" "$RC" "$CHANGED" "$BEFORE_SHA" "$AFTER_SHA" "$BEFORE_INFO" "$AFTER_INFO" "$BUILD_RC" "$OFFLINE" <<'PYEOF'
import json, sys, datetime
p, start, result, rc, changed, bsha, asha, binfo, ainfo, brc, offline = sys.argv[1:12]
def j(s):
    try:
        return json.loads(s)
    except Exception:
        return s
out = {"started": start, "result": result, "updater_exit": int(rc), "mode": "offline" if offline == "1" else "download",
       "data_changed": changed == "true", "sha_before": bsha, "sha_after": asha,
       "before": j(binfo), "after": j(ainfo), "build_exit": int(brc), "published": False, "scheduled": False}
json.dump(out, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PYEOF

rm -rf "$WORK/offline-run"
if [ "$RESULT" != "ok" ]; then exit 1; fi
if [ $BUILD_RC != 0 ]; then exit 1; fi
exit 0
