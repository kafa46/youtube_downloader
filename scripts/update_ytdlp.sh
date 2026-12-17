#!/usr/bin/env bash
# scripts/update_ytdlp.sh
#
# yt-dlp / yt-dlp-ejs 자동 업데이트 + 검증 + 롤백 + 챌린지 실패 모니터링
#
# 배경: YouTube 플레이어가 바뀌면 yt-dlp-ejs(JS 챌린지 풀이 스크립트)가 갱신되어야 다운로드가 된다.
#       (2026-12 장애: Python 3.10 venv에서 최신 yt-dlp/ejs 설치 불가 -> 챌린지 풀이 실패)
#
# 동작:
#   1) venv313의 yt-dlp[default], yt-dlp-ejs 를 최신으로 업그레이드
#   2) 시험 영상으로 포맷 조회 + 챌린지 풀이 검증
#   3) 검증 실패 & 버전이 바뀌었으면 이전 버전으로 롤백
#   4) 검증 성공 & 버전이 바뀌었으면 gunicorn 에 HUP 신호 -> 워커 재기동 (새 yt-dlp 로드, sudo 불필요)
#   5) 최근 24시간 서비스 로그의 챌린지 실패 횟수 기록
#
# 로그: /var/log/tube-downloader/ytdlp-update.log
# cron 예: 30 2 * * * /bin/bash /home/kafa46/workspace/web-apps/yt_downloader/scripts/update_ytdlp.sh

set -u

APP_DIR="/home/kafa46/workspace/web-apps/yt_downloader"
VENV="$APP_DIR/venv313"
PY="$VENV/bin/python"
PIP="$VENV/bin/pip"
DENO="$VENV/bin/deno"
SERVICE="tube-downloader.service"
LOG="/var/log/tube-downloader/ytdlp-update.log"
LOCK="/tmp/tube-downloader-ytdlp-update.lock"
# 시험 영상: 하나라도 포맷 조회에 성공하고, 어느 영상에서도 챌린지 실패가 없어야 통과
TEST_URLS=(
    "https://www.youtube.com/watch?v=7pDbDhEz50k"
    "https://www.youtube.com/watch?v=j0ffEmTefSs"
)

log() { echo "[$(date '+%F %T')] $*" >> "$LOG"; }

exec 9>"$LOCK"
flock -n 9 || { log "SKIP 이미 실행 중"; exit 0; }

pkg_ver() { "$PIP" show "$1" 2>/dev/null | awk '/^Version:/{print $2}'; }

verify() {
    local url out any_ok=1
    for url in "${TEST_URLS[@]}"; do
        out=$(timeout 180 "$PY" -m yt_dlp --no-playlist --js-runtimes "deno:$DENO" -F -- "$url" 2>&1)
        if echo "$out" | grep -qE "challenge solving failed|Error solving"; then
            log "  verify FAIL(challenge) $url"
            return 1
        fi
        if echo "$out" | grep -q "video only"; then
            any_ok=0
            log "  verify ok $url"
        else
            log "  verify no-formats $url: $(echo "$out" | grep -E 'ERROR' | head -1 | cut -c1-150)"
        fi
    done
    return $any_ok
}

old_yt=$(pkg_ver yt-dlp)
old_ejs=$(pkg_ver yt-dlp-ejs)

"$PIP" install -q -U "yt-dlp[default]" yt-dlp-ejs >> "$LOG" 2>&1 || log "WARN pip 업그레이드 실패"
new_yt=$(pkg_ver yt-dlp)
new_ejs=$(pkg_ver yt-dlp-ejs)
changed=0
[[ "$old_yt" != "$new_yt" || "$old_ejs" != "$new_ejs" ]] && changed=1

if [[ $changed -eq 1 ]]; then
    log "UPDATE yt-dlp $old_yt -> $new_yt, yt-dlp-ejs $old_ejs -> $new_ejs"
else
    log "NOCHANGE yt-dlp $new_yt, yt-dlp-ejs $new_ejs"
fi

if verify; then
    if [[ $changed -eq 1 ]]; then
        pid=$(systemctl show -p MainPID --value "$SERVICE")
        if [[ -n "$pid" && "$pid" != "0" ]] && kill -HUP "$pid" 2>/dev/null; then
            log "RELOAD gunicorn HUP (pid $pid) - requirements.txt 의 yt-dlp 버전도 $new_yt 로 갱신 필요"
        else
            log "WARN gunicorn HUP 실패 (pid=$pid) - 서비스 재시작 필요"
        fi
    fi
    log "PASS"
else
    if [[ $changed -eq 1 ]]; then
        "$PIP" install -q "yt-dlp[default]==$old_yt" "yt-dlp-ejs==$old_ejs" >> "$LOG" 2>&1 \
            && log "ROLLBACK yt-dlp $old_yt, yt-dlp-ejs $old_ejs" \
            || log "ALERT 롤백 실패 - 수동 확인 필요"
    else
        log "ALERT 최신 버전에서도 검증 실패 - YouTube 변경에 아직 대응 안 됨 (yt-dlp GitHub 이슈/nightly 확인 필요)"
    fi
fi

# 최근 24시간 서비스 로그의 챌린지 실패 횟수
fails=$(journalctl -u "$SERVICE" --since "-24h" --no-pager 2>/dev/null | grep -cE "challenge solving failed|Error solving")
if [[ "$fails" -gt 0 ]]; then
    log "ALERT 최근 24시간 챌린지 실패 ${fails}건"
else
    log "MONITOR 최근 24시간 챌린지 실패 0건"
fi
