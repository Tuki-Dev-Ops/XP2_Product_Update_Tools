#!/usr/bin/env bash

set -u
set -o errtrace

APP_VERSION="14.0.0-BLACKICE"
APP_NAME="CWC // IVI FIRMWARE EXPLOIT & FLASH CONSOLE"

if [[ -t 1 && "${TERM:-}" != "dumb" ]]; then
    RESET='\033[0m'
    BOLD='\033[1m'
    DIM='\033[2m'
    BLINK='\033[5m'
    REVERSE='\033[7m'

    MATRIX_GREEN='\033[38;2;0;255;65m'
    PHOSPHOR_GREEN='\033[38;2;57;255;20m'
    DARK_MATRIX='\033[38;2;0;120;30m'
    DEEP_GREEN='\033[38;2;0;65;18m'
    ICE_CYAN='\033[38;2;0;240;255m'
    SYS_BLUE='\033[38;2;45;160;255m'
    VOID_PURPLE='\033[38;2;185;103;255m'
    WARN_AMBER='\033[38;2;255;184;0m'
    BLOOD_RED='\033[38;2;255;36;66m'
    DARK_RED='\033[38;2;140;15;35m'
    GHOST_GRAY='\033[38;2;92;108;124m'
    ASH_GRAY='\033[38;2;165;180;195m'
    PURE_WHITE='\033[38;2;245;250;255m'
else
    RESET='' BOLD='' DIM='' BLINK='' REVERSE=''
    MATRIX_GREEN='' PHOSPHOR_GREEN='' DARK_MATRIX='' DEEP_GREEN=''
    ICE_CYAN='' SYS_BLUE='' VOID_PURPLE='' WARN_AMBER=''
    BLOOD_RED='' DARK_RED='' GHOST_GRAY='' ASH_GRAY='' PURE_WHITE=''
fi

# xp2console 이 선택 버전 폴더에서 찾은 실제 파일을 BI_* 로 넘긴다 (없으면 기존 고정 경로)
DEFAULT_AP_ROOT="${BI_AP_ROOT:-$HOME/Documents/AP}"
DEFAULT_CWC_SCRIPT="${BI_CWC_SCRIPT:-$HOME/Documents/AP/0.7.1.1 Version/CWC/image-mini-sa525m_flash_26BE_NE1PEX.v0.7.1.1-002/flash_image-mini}"
DEFAULT_CWC_DIR="$(dirname "$DEFAULT_CWC_SCRIPT")"
DEFAULT_IVI_SCRIPT="${BI_IVI_SCRIPT:-$HOME/Documents/AP/0.7.1.1 Version/IVI/gen4_gvm_gy_ellington-userdebug_26BE_NE1PEX.v0.7.1.1-001/image/ff_all.sh}"
DEFAULT_IVI_DIR="$(dirname "$DEFAULT_IVI_SCRIPT")"
# 메뉴 표시용: 경로에서 패키지 버전(v0.7.1.1-001)만 추출
CWC_TAG="$(grep -oE 'v[0-9]+(\.[0-9]+)+-[0-9]+' <<<"$DEFAULT_CWC_SCRIPT" | tail -1)"
IVI_TAG="$(grep -oE 'v[0-9]+(\.[0-9]+)+-[0-9]+' <<<"$DEFAULT_IVI_SCRIPT" | tail -1)"

CWC_FILE_PATTERN="*flash_nand_only_linux*.sh"
IVI_FILE_PATTERN="*ff_all*.sh"

LOG_DIR="${HOME}/cwc_ivi_logs"
if ! mkdir -p "$LOG_DIR" 2>/dev/null; then
    LOG_DIR="/tmp/cwc_ivi_logs_${USER:-ops}"
    mkdir -p "$LOG_DIR" 2>/dev/null || LOG_DIR="/tmp"
fi
LOG_FILE="${LOG_DIR}/ops_$(date '+%Y%m%d_%H%M%S').log"
SESSION_ID="$(printf '%04X-%04X' $RANDOM $RANDOM)"
LOCK_FILE="/tmp/cwc_ivi_flash_${USER:-ops}.lock"
SERIAL_PORT=""

log_write() {
    printf "[%s] [%s] %s\n" "$(date '+%Y-%m-%d %H:%M:%S')" "$SESSION_ID" "$1" >> "$LOG_FILE" 2>/dev/null || true
}

cleanup_on_exit() {
    local rc=$?
    echo -ne "${RESET}"
    if [[ -f "$LOCK_FILE" ]]; then
        local owner_pid
        owner_pid="$(cat "$LOCK_FILE" 2>/dev/null || true)"
        if [[ "$owner_pid" == "$$" ]]; then
            rm -f "$LOCK_FILE" 2>/dev/null || true
        fi
    fi
    log_write "SESSION EXIT (rc=${rc}, SID=${SESSION_ID})"
}

on_interrupt() {
    echo -ne "${RESET}"
    echo
    echo -e "  ${BLOOD_RED}${BOLD}[!] SIGNAL INTERRUPT (SIGINT/SIGTERM) DETECTED :: ABORTING SAFELY${RESET}"
    log_write "[INTERRUPT] Signal received, cleaning up"
    if [[ -f "$LOCK_FILE" ]]; then
        local owner_pid
        owner_pid="$(cat "$LOCK_FILE" 2>/dev/null || true)"
        [[ "$owner_pid" == "$$" ]] && rm -f "$LOCK_FILE" 2>/dev/null || true
    fi
    exit 130
}

trap cleanup_on_exit EXIT
trap on_interrupt INT TERM

acquire_session_lock() {
    if [[ -f "$LOCK_FILE" ]]; then
        local old_pid
        old_pid="$(cat "$LOCK_FILE" 2>/dev/null || true)"
        if [[ -n "$old_pid" && "$old_pid" =~ ^[0-9]+$ && "$old_pid" != "$$" ]] && kill -0 "$old_pid" 2>/dev/null; then
            echo -e "  ${BLOOD_RED}${BOLD}[-] 이미 다른 플래싱 세션(PID: ${old_pid})이 실행 중입니다.${RESET}"
            echo -e "  ${ASH_GRAY}    동시 플래싱 충돌 방지를 위해 종료합니다. (${LOCK_FILE})${RESET}"
            exit 1
        fi
        rm -f "$LOCK_FILE" 2>/dev/null || true
    fi
    if ! printf "%s" "$$" > "$LOCK_FILE" 2>/dev/null; then
        warn "락 파일(${LOCK_FILE}) 생성 권한이 제한되어 있습니다. 계속 진행합니다."
    fi
}

dline() {
    echo -e "  ${DARK_MATRIX}══════════════════════════════════════════════════════════════════════${RESET}"
}

line() {
    echo -e "  ${DEEP_GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"
}

sline() {
    echo -e "  ${DEEP_GREEN}┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄${RESET}"
}

hex_telemetry_strip() {
    local h1 h2 h3 h4
    h1="$(printf '%08X' $(( (RANDOM * 32768 + RANDOM) & 0xFFFFFFFF )))"
    h2="$(printf '%08X' $(( (RANDOM * 32768 + RANDOM) & 0xFFFFFFFF )))"
    h3="$(printf '%04X' $(( RANDOM & 0xFFFF )))"
    h4="$(printf '%04X' $(( RANDOM & 0xFFFF )))"
    echo -e "  ${DEEP_GREEN}[MEM:0x${h1}] [PTR:0x${h2}] [SID:${SESSION_ID}] [CRC:${h3}:${h4}]${RESET}"
}

BOX_INNER_WIDTH=68

str_display_width() {
    local s="$1"
    s="$(printf '%b' "$s" | sed -r 's/\x1B\[[0-9;]*[mK]//g')"
    if command -v python3 >/dev/null 2>&1; then
        python3 -c '
import sys, unicodedata
s = sys.argv[1]
w = 0
for ch in s:
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        w += 2
    else:
        w += 1
print(w)
' "$s"
    else
        local char_len byte_len wide_est
        char_len=${#s}
        byte_len=$(printf '%s' "$s" | wc -c)
        wide_est=$(( (byte_len - char_len) / 2 ))
        echo $(( char_len + wide_est ))
    fi
}

truncate_to_width() {
    local s="$1"
    local max_w="$2"
    if command -v python3 >/dev/null 2>&1; then
        python3 -c '
import sys, unicodedata
s, max_w = sys.argv[1], int(sys.argv[2])
out, w = [], 0
for ch in s:
    cw = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    if w + cw > max_w:
        break
    out.append(ch)
    w += cw
print("".join(out))
' "$s" "$max_w"
    else
        printf '%s' "${s:0:$max_w}"
    fi
}

box_top() {
    local color="${1:-$MATRIX_GREEN}"
    local bar
    bar="$(printf '━%.0s' $(seq 1 "$BOX_INNER_WIDTH"))"
    echo -e "  ${color}┏${bar}┓${RESET}"
}

box_mid() {
    local color="${1:-$MATRIX_GREEN}"
    local bar
    bar="$(printf '━%.0s' $(seq 1 "$BOX_INNER_WIDTH"))"
    echo -e "  ${color}┣${bar}┫${RESET}"
}

box_bot() {
    local color="${1:-$MATRIX_GREEN}"
    local bar
    bar="$(printf '━%.0s' $(seq 1 "$BOX_INNER_WIDTH"))"
    echo -e "  ${color}┗${bar}┛${RESET}"
}

box_row() {
    local color="$1"
    local text_color="$2"
    local content="$3"
    local max_content=$(( BOX_INNER_WIDTH - 2 ))
    local clipped
    clipped="$(truncate_to_width "$content" "$max_content")"
    local w
    w="$(str_display_width "$clipped")"
    local pad=$(( max_content - w ))
    (( pad < 0 )) && pad=0
    local spaces
    spaces="$(printf '%*s' "$pad" '')"
    echo -e "  ${color}┃${RESET} ${text_color}${clipped}${RESET}${spaces} ${color}┃${RESET}"
}

cyber_box() {
    local title="$1"
    local color="${2:-$MATRIX_GREEN}"
    echo
    box_top "$color"
    box_row "$color" "$BOLD" ">> ${title}"
    box_bot "$color"
}

prompt_input() {
    local prompt_text="$1"
    local var_name="$2"
    local tty_name
    tty_name="$(tty 2>/dev/null | sed 's|/dev/||' || echo "pts")"
    echo
    sline
    echo -e "  ${DARK_MATRIX}┌──(${BLOOD_RED}${BOLD}root${DARK_MATRIX}@${MATRIX_GREEN}blackice${DARK_MATRIX})─[${ICE_CYAN}${prompt_text}${DARK_MATRIX}]─[${GHOST_GRAY}TTY:${tty_name}${DARK_MATRIX}]${RESET}"
    echo -ne "  ${DARK_MATRIX}└─${BLOOD_RED}${BOLD}#${RESET} ${MATRIX_GREEN}"
    if ! IFS= read -r "$var_name"; then
        echo -ne "${RESET}"
        echo
        printf -v "$var_name" "%s" ""
        return 1
    fi
    echo -ne "${RESET}"
    sline
}

prompt_path_input() {
    local prompt_text="$1"
    local var_name="$2"
    local default_val="${3:-}"
    local user_input=""
    echo
    sline
    echo -e "  ${DARK_MATRIX}┌──(${BLOOD_RED}${BOLD}PAYLOAD_INJECT${DARK_MATRIX})─[${ICE_CYAN}${prompt_text}${DARK_MATRIX}]${RESET}"
    if [[ -n "$default_val" ]]; then
        echo -e "  ${DARK_MATRIX}│  ${GHOST_GRAY}:: ENTER = DEFAULT TARGET | TAB-COMPLETION ENABLED${RESET}"
        echo -e "  ${DARK_MATRIX}│  ${ICE_CYAN}:: DEFAULT: ${default_val}${RESET}"
    else
        echo -e "  ${DARK_MATRIX}│  ${GHOST_GRAY}:: TAB-COMPLETION ENABLED | DIR OR SCRIPT TARGET${RESET}"
    fi
    echo -ne "  ${DARK_MATRIX}└─${MATRIX_GREEN}${BOLD}>>${RESET} ${PURE_WHITE}"
    if ! IFS= read -e -r user_input; then
        echo -ne "${RESET}"
        echo
        printf -v "$var_name" "%s" ""
        return 1
    fi
    echo -ne "${RESET}"
    if [[ -z "$user_input" && -n "$default_val" ]]; then
        printf -v "$var_name" "%s" "$default_val"
    else
        printf -v "$var_name" "%s" "$user_input"
    fi
    sline
}

prompt_confirm() {
    local prompt_text="$1"
    local ans=""
    echo
    box_top "$WARN_AMBER"
    box_row "$WARN_AMBER" "$BOLD" "[!] ${prompt_text}"
    box_bot "$WARN_AMBER"
    echo -ne "  ${WARN_AMBER}└─ AUTHORIZE PAYLOAD EXECUTION? ${PURE_WHITE}[y/N]${WARN_AMBER} » ${RESET}"
    if ! IFS= read -r ans; then
        echo
        return 1
    fi
    ans="$(sanitize_input_str "$ans")"
    [[ "$ans" =~ ^[Yy]$ ]]
}

success() {
    echo -e "  ${MATRIX_GREEN}${BOLD}[+]${RESET} ${PURE_WHITE}$1${RESET}"
    log_write "[+] $1"
}

info() {
    echo -e "  ${ICE_CYAN}[*]${RESET} ${ASH_GRAY}$1${RESET}"
    log_write "[*] $1"
}

warn() {
    echo -e "  ${WARN_AMBER}[!]${RESET} ${WARN_AMBER}$1${RESET}"
    log_write "[!] $1"
}

error() {
    echo -e "  ${BLOOD_RED}${BOLD}[-]${RESET} ${BLOOD_RED}$1${RESET}"
    log_write "[-] $1"
}

step() {
    echo
    echo -e "  ${DARK_MATRIX}┌─[${MATRIX_GREEN}${BOLD}STAGE${DARK_MATRIX}]──────────────────────────────────────────────────────────${RESET}"
    echo -e "  ${DARK_MATRIX}│${RESET} ${PHOSPHOR_GREEN}${BOLD}>> $1${RESET}"
    echo -e "  ${DARK_MATRIX}└────────────────────────────────────────────────────────────────────${RESET}"
    log_write "[STAGE] $1"
}

pause_screen() {
    echo
    line
    echo -ne "  ${DARK_MATRIX}[INTERRUPT_WAIT]${RESET} ${GHOST_GRAY}PRESS ${MATRIX_GREEN}[ENTER]${GHOST_GRAY} TO RETURN TO CONSOLE...${RESET}"
    IFS= read -r _ || true
}

progress_bar() {
    local pct="$1"
    local label="$2"
    local width=34

    (( pct < 0 )) && pct=0
    (( pct > 100 )) && pct=100

    local filled=$(( pct * width / 100 ))
    local empty=$(( width - filled ))

    local bar_fill=""
    local bar_empty=""
    local i

    for ((i=0; i<filled; i++)); do bar_fill+="█"; done
    for ((i=0; i<empty; i++)); do bar_empty+="▒"; done

    local bar_color="$ICE_CYAN"
    local status_tag="EXEC"
    if (( pct == 100 )); then
        bar_color="$MATRIX_GREEN"
        status_tag="DONE"
    elif (( pct >= 70 )); then
        bar_color="$PHOSPHOR_GREEN"
        status_tag="SYNC"
    fi

    printf "\r  ${DARK_MATRIX}┃${RESET}${bar_color}%s${DEEP_GREEN}%s${DARK_MATRIX}┃${RESET} ${MATRIX_GREEN}${BOLD}%3d%%${RESET} ${DARK_MATRIX}[${ICE_CYAN}%s${DARK_MATRIX}]${RESET} %-30s" \
        "$bar_fill" "$bar_empty" "$pct" "$status_tag" "$label"

    if (( pct == 100 )); then
        echo
    fi
}

simulate_progress() {
    local duration="$1"
    local label="$2"
    local steps=20
    local interval
    interval=$(awk "BEGIN {printf \"%.2f\", $duration / $steps}" 2>/dev/null || echo "0.05")

    local s pct
    for ((s=1; s<=steps; s++)); do
        pct=$(( s * 100 / steps ))
        progress_bar "$pct" "$label"
        sleep "$interval" 2>/dev/null || sleep 0.05
    done
    log_write "[GAUGE 100%] $label"
}

run_with_gauge() {
    local label="$1"
    shift

    log_write "[EXEC] $*"
    "$@" >> "$LOG_FILE" 2>&1 &
    local pid=$!
    local pct=0

    while kill -0 "$pid" 2>/dev/null; do
        if (( pct < 94 )); then
            ((pct += 2))
        fi
        progress_bar "$pct" "$label"
        sleep 0.3
    done

    wait "$pid"
    local exit_code=$?

    if [[ $exit_code -eq 0 ]]; then
        progress_bar 100 "${label} [OK]"
        return 0
    else
        echo
        error "${label} ABORTED (EXIT_CODE: ${exit_code})"
        return $exit_code
    fi
}

run_live_stream() {
    local title="$1"
    shift

    local start_ts
    start_ts=$(date +%s)

    echo
    box_top "$MATRIX_GREEN"
    box_row "$MATRIX_GREEN" "$BOLD" "RAW STDOUT/STDERR INTERCEPT :: ${title}"
    box_mid "$MATRIX_GREEN"
    box_row "$MATRIX_GREEN" "$GHOST_GRAY" "EXEC : $*"
    box_bot "$MATRIX_GREEN"
    echo

    log_write "[LIVE_EXEC_START] $*"
    set -o pipefail

    local runner=()
    if command -v stdbuf >/dev/null 2>&1; then
        runner=(stdbuf -oL -eL "$@")
    else
        runner=("$@")
    fi

    "${runner[@]}" 2>&1 | while IFS= read -r out_line; do
        local now_ts elapsed_sec
        now_ts=$(date +%s)
        elapsed_sec=$(( now_ts - start_ts ))

        printf "[%s] [+%03ds] %s\n" "$(date '+%H:%M:%S')" "$elapsed_sec" "$out_line" >> "$LOG_FILE" 2>/dev/null || true

        if echo "$out_line" | grep -Eiq 'error|fail|failed|abort|denied|not found|cannot|no such|timeout|timed out'; then
            printf "  ${DARK_MATRIX}┃${RESET} ${GHOST_GRAY}[+%03ds]${RESET} ${BLOOD_RED}%s${RESET}\n" "$elapsed_sec" "$out_line"
        elif echo "$out_line" | grep -Eiq 'warn|warning|skip|retry|waiting'; then
            printf "  ${DARK_MATRIX}┃${RESET} ${GHOST_GRAY}[+%03ds]${RESET} ${WARN_AMBER}%s${RESET}\n" "$elapsed_sec" "$out_line"
        elif echo "$out_line" | grep -Eiq 'okay|done|success|finished|complete|pass|sending|writing|flashing|erasing|reboot'; then
            printf "  ${DARK_MATRIX}┃${RESET} ${GHOST_GRAY}[+%03ds]${RESET} ${MATRIX_GREEN}%s${RESET}\n" "$elapsed_sec" "$out_line"
        else
            printf "  ${DARK_MATRIX}┃${RESET} ${GHOST_GRAY}[+%03ds]${RESET} ${ASH_GRAY}%s${RESET}\n" "$elapsed_sec" "$out_line"
        fi
    done

    local exit_code=$?
    set +o pipefail

    local end_ts total_sec
    end_ts=$(date +%s)
    total_sec=$(( end_ts - start_ts ))

    echo
    sline
    info "ELAPSED_TIME: ${total_sec}s | EXIT_CODE: ${exit_code}"
    log_write "[LIVE_EXEC_END] exit_code=${exit_code}, elapsed=${total_sec}s"

    return $exit_code
}

error_help() {
    local code="$1"
    log_write "[ERROR_CODE] $code"

    local cause=""
    local action=""
    local label="CAUSE "

    case "$code" in
        E001)
            cause="ADB 바이너리를 찾을 수 없습니다."
            action="Android SDK Platform Tools 설치 및 PATH 등록"
            ;;
        E002)
            cause="타겟 장치가 감지되지 않습니다."
            action="USB 데이터 케이블, 포트 및 타겟 전원을 확인하십시오."
            ;;
        E003)
            cause="USB 디버깅 RSA 키 인증이 거부되었거나 대기 중입니다."
            action="타겟 디스플레이에서 디버깅 허용을 승인하십시오."
            ;;
        E004)
            cause="타겟 장치가 OFFLINE 상태입니다."
            action="USB 재연결 후 ADB 데몬을 재시작하십시오."
            ;;
        E005)
            cause="다중 장치(2대 이상)가 동시에 연결되었습니다."
            action="플래싱할 단일 타겟 장치만 연결하십시오."
            ;;
        E006)
            cause="CWC 플래싱 파일(flash_image-mini / flash_nand_only_linux.sh) 없음"
            action="경로, 버전 입력 또는 압축 해제 상태를 확인하십시오."
            ;;
        E007)
            cause="IVI 스크립트(ff_all.sh)를 찾을 수 없습니다."
            action="경로, 버전 입력 또는 압축 해제 상태를 확인하십시오."
            ;;
        E008)
            cause="Fastboot 바이너리를 찾을 수 없습니다."
            action="Android SDK Platform Tools를 설치하십시오."
            ;;
        E009)
            cause="USB 디바이스 접근 권한이 거부되었습니다."
            action="udev rules 및 dialout/plugdev 그룹 권한을 확인하십시오."
            ;;
        E010)
            cause="Qualcomm EDL/QDL(05c6:9008) 인터페이스가 감지되지 않습니다."
            action="타겟의 EDL 모드 진입 상태와 USB 연결을 확인하십시오."
            ;;
        E011)
            cause="활성화된 시리얼 포트(/dev/ttyUSB*)가 없습니다."
            action="USB-to-Serial 연결 및 커널 드라이버를 확인하십시오."
            ;;
        E012)
            cause="관리자(ROOT/SUDO) 권한 획득에 실패했습니다."
            action="계정의 sudo 권한 및 패스워드를 확인하십시오."
            ;;
        E013)
            cause="펌웨어 플래싱 프로세스 실행 중 오류가 발생했습니다."
            action="위 실시간 출력 내역 및 상세 로그(${LOG_FILE##*/})를 확인하십시오."
            ;;
        E014)
            label="STATUS"
            cause="오퍼레이터 요청으로 작업이 중단(ABORT)되었습니다."
            action=""
            ;;
        E015)
            cause="입력값에 허용되지 않는 셸 특수문자 또는 잘못된 형식이 있습니다."
            action="정상적인 경로, 버전 또는 숫자만 입력하십시오."
            ;;
        E016)
            cause="입력한 경로가 존재하지 않거나 유효한 패키지가 아닙니다."
            action="정확한 디렉터리 경로 또는 실행 스크립트 경로를 입력하세요."
            ;;
        E017)
            cause="실행 파일 읽기/실행 권한이 없거나 파일이 비어 있습니다."
            action="chmod +x 권한 및 파일 무결성을 확인하십시오."
            ;;
        E018)
            cause="Fastboot 다중 장치 연결 또는 장치 응답 타임아웃 발생"
            action="단일 장치 연결 상태 및 USB 케이블을 점검하십시오."
            ;;
        *)
            cause="알 수 없는 예외 오류가 발생했습니다."
            action="오퍼레이션 로그 파일을 확인하십시오."
            ;;
    esac

    echo
    box_top "$BLOOD_RED"
    box_row "$BLOOD_RED" "${BLOOD_RED}${BOLD}" "[!] KERNEL / BUS FAULT :: EXCEPTION CODE ${code}"
    box_mid "$BLOOD_RED"
    box_row "$BLOOD_RED" "$PURE_WHITE" "${label} : ${cause}"
    if [[ -n "$action" ]]; then
        box_row "$BLOOD_RED" "$ASH_GRAY" "ACTION : ${action}"
    fi
    box_bot "$BLOOD_RED"
}

fail() {
    local code="$1"
    error_help "$code"
    error "EXECUTION TERMINATED."
    return 1
}

sanitize_input_str() {
    local q="$1"
    q="${q#"${q%%[![:space:]]*}"}"
    q="${q%"${q##*[![:space:]]}"}"
    q="${q%\"}" ; q="${q#\"}"
    q="${q%\'}" ; q="${q#\'}"
    printf "%s" "$q"
}

has_shell_injection() {
    local s="$1"
    [[ "$s" =~ [\;\|\&\$\`\<\>\(\)\{\}\!\\] ]]
}

check_disk_space() {
    local target_dir="$1"
    local avail_kb
    avail_kb="$(df -Pk "$target_dir" 2>/dev/null | awk 'NR==2 {print $4}')"
    if [[ -n "$avail_kb" && "$avail_kb" =~ ^[0-9]+$ ]] && (( avail_kb < 524288 )); then
        warn "디스크 여유 공간이 512MB 미만입니다. (${avail_kb} KB)"
    fi
}

show_header() {
    local sub_banner="${1:-}"
    clear

    echo
    echo -e "  ${DARK_MATRIX}┌─[${BLOOD_RED}SYS::ROOT_SHELL${DARK_MATRIX}]─────────[${MATRIX_GREEN}LINK:ESTABLISHED${DARK_MATRIX}]─────────[${ICE_CYAN}SID:${SESSION_ID}${DARK_MATRIX}]─┐${RESET}"
    echo -e "${MATRIX_GREEN}${BOLD}"
    echo "      ██╗   ██╗██████╗ ██████╗  █████╗ ████████╗███████╗"
    echo "      ██║   ██║██╔══██╗██╔══██╗██╔══██╗╚══██╔══╝██╔════╝"
    echo "      ██║   ██║██████╔╝██║  ██║███████║   ██║   █████╗  "
    echo "      ██║   ██║██╔═══╝ ██║  ██║██╔══██║   ██║   ██╔══╝  "
    echo "      ╚██████╔╝██║     ██████╔╝██║  ██║   ██║   ███████╗"
    echo "       ╚═════╝ ╚═╝     ╚═════╝ ╚═╝  ╚═╝   ╚═╝   ╚══════╝"
    echo -e "${RESET}"
    dline
    printf "  ${PURE_WHITE}${BOLD}:: %-44s${RESET} ${MATRIX_GREEN}${BOLD}[VER %s]${RESET}\n" "$APP_NAME" "v${APP_VERSION}"
    printf "  ${GHOST_GRAY}:: NODE: %-13s | KERNEL: %-12s | LOG: %s${RESET}\n" "$(hostname 2>/dev/null || echo host)" "$(uname -r | cut -d- -f1)" "${LOG_FILE##*/}"
    hex_telemetry_strip
    dline

    if [[ -n "$sub_banner" ]]; then
        echo -e "  ${ICE_CYAN}${BOLD}>> SUBSYSTEM :: ${sub_banner}${RESET}"
        line
    fi
}

show_cwc_banner() {
    clear
    echo
    echo -e "  ${DARK_MATRIX}┌─[${VOID_PURPLE}TARGET::SA525M-NAND${DARK_MATRIX}]───────[${MATRIX_GREEN}BUS::EDL/QDL-9008${DARK_MATRIX}]───────[${ICE_CYAN}SID:${SESSION_ID}${DARK_MATRIX}]─┐${RESET}"
    echo -e "${VOID_PURPLE}${BOLD}"
    echo "    ▄█████ ██   ██ ▄█████   ██  ██ █████▄  ████▄   ████▄  ██████ ██████"
    echo "    ██     ██ █ ██ ██       ██  ██ ██  ██  ██  ██ ██▀▀▀██   ██   ██▄▄  "
    echo "    ▀█████ ██▄█▄██ ▀█████   ▀████▀ █████▀  ████▀  ██   ██   ██   ██▄▄▄▄"
    echo -e "${RESET}"
    dline
    printf "  ${PURE_WHITE}${BOLD}:: CWC NAND FIRMWARE INJECTION MODULE${RESET}           ${VOID_PURPLE}${BOLD}[VER %s]${RESET}\n" "${APP_VERSION}"
    hex_telemetry_strip
    dline
}

show_ivi_banner() {
    clear
    echo
    echo -e "  ${DARK_MATRIX}┌─[${ICE_CYAN}TARGET::IVI-HEADUNIT${DARK_MATRIX}]──────[${MATRIX_GREEN}BUS::FASTBOOT/ADB${DARK_MATRIX}]───────[${ICE_CYAN}SID:${SESSION_ID}${DARK_MATRIX}]─┐${RESET}"
    echo -e "${ICE_CYAN}${BOLD}"
    echo "      ██ ██  ██ ██     ██  ██ █████▄  ████▄   ████▄  ██████ ██████"
    echo "      ██ ██  ██ ██     ██  ██ ██  ██  ██  ██ ██▀▀▀██   ██   ██▄▄  "
    echo "      ██  ▀██▀  ██     ▀████▀ █████▀  ████▀  ██   ██   ██   ██▄▄▄▄"
    echo -e "${RESET}"
    dline
    printf "  ${PURE_WHITE}${BOLD}:: IVI SYSTEM FIRMWARE INJECTION MODULE${RESET}         ${ICE_CYAN}${BOLD}[VER %s]${RESET}\n" "${APP_VERSION}"
    hex_telemetry_strip
    dline
}

show_menu() {
    show_header

    echo
    echo -e "  ${MATRIX_GREEN}${BOLD}[0x01] TARGET DEPLOYMENT VECTORS${RESET}"
    sline
    echo -e "   ${VOID_PURPLE}${BOLD}[1]${RESET} ${PURE_WHITE}CWC Update${RESET}  ${GHOST_GRAY}(${CWC_TAG} / ${DEFAULT_CWC_SCRIPT##*/})${RESET}"
    echo -e "   ${ICE_CYAN}${BOLD}[2]${RESET} ${PURE_WHITE}IVI Update${RESET}  ${GHOST_GRAY}(${IVI_TAG} / ${DEFAULT_IVI_SCRIPT##*/})${RESET}"
    sline
    echo -e "  ${MATRIX_GREEN}${BOLD}[0x02] HARDWARE RECON & TELEMETRY${RESET}"
    sline
    echo -e "   ${SYS_BLUE}${BOLD}[3]${RESET} ${PURE_WHITE}시스템 환경 진단${RESET}"
    echo -e "   ${WARN_AMBER}${BOLD}[4]${RESET} ${PURE_WHITE}USB 버스 스캔${RESET}"
    echo -e "   ${ASH_GRAY}${BOLD}[5]${RESET} ${PURE_WHITE}오퍼레이션 로그${RESET}"
    sline
    echo -e "   ${BLOOD_RED}${BOLD}[0]${RESET} ${PURE_WHITE}EXIT CONSOLE${RESET}"
    line
}

check_os() {
    if [[ ! -f /etc/os-release ]]; then
        error "OS 정보를 확인할 수 없습니다."
        return 1
    fi
    local os_pretty
    os_pretty="$(grep -E '^PRETTY_NAME=' /etc/os-release | cut -d= -f2- | tr -d '"')"
    info "OS_DISTRO   : ${os_pretty:-Unknown}"
    info "OPERATOR    : ${USER:-unknown} (UID: ${EUID})"
    info "WORK_DIR    : $(pwd)"
    info "LOG_TARGET  : ${LOG_FILE}"
}

install_dependencies() {
    step "DEPENDENCY & BINARY INTEGRITY AUDIT"

    local packages=(adb fastboot usbutils udev curl wget unzip python3 minicom)
    local missing=()
    local package

    progress_bar 25 "SCANNING SYSTEM BINARIES..."
    for package in "${packages[@]}"; do
        case "$package" in
            adb)      command -v adb >/dev/null 2>&1 || missing+=("adb") ;;
            fastboot) command -v fastboot >/dev/null 2>&1 || missing+=("fastboot") ;;
            usbutils) command -v lsusb >/dev/null 2>&1 || missing+=("usbutils") ;;
            *)
                if command -v dpkg >/dev/null 2>&1; then
                    dpkg -s "$package" >/dev/null 2>&1 || missing+=("$package")
                else
                    command -v "$package" >/dev/null 2>&1 || missing+=("$package")
                fi
                ;;
        esac
    done
    progress_bar 100 "BINARY INTEGRITY VERIFIED"

    if [[ ${#missing[@]} -eq 0 ]]; then
        success "ALL REQUIRED BINARIES ONLINE"
        return 0
    fi

    warn "MISSING PACKAGES: ${missing[*]}"
    if ! prompt_confirm "누락된 패키지를 자동으로 설치하시겠습니까?"; then
        warn "패키지 설치를 건너뜁니다."
        return 1
    fi

    if ! command -v apt-get >/dev/null 2>&1; then
        error "apt-get 패키지 매니저를 찾을 수 없습니다. 수동으로 설치하십시오: ${missing[*]}"
        return 1
    fi

    sudo -v || { fail E012; return 1; }
    run_with_gauge "SYNCING APT REPOSITORY INDEX" sudo apt-get update || return 1
    run_with_gauge "INSTALLING REQUIRED PACKAGES" sudo apt-get install -y "${missing[@]}" || return 1
    success "PACKAGE PROVISIONING COMPLETE"
}

setup_android_path() {
    step "ANDROID PLATFORM-TOOLS PATH MAPPING"

    local candidates=(
        "${ANDROID_HOME:-}"
        "${ANDROID_SDK_ROOT:-}"
        "${HOME}/Android/Sdk"
        "${HOME}/Android/sdk"
        "${HOME}/android-sdk"
        "/opt/android-sdk"
    )

    local sdk=""
    local candidate
    for candidate in "${candidates[@]}"; do
        [[ -n "$candidate" ]] || continue
        if [[ -x "${candidate}/platform-tools/adb" ]]; then
            sdk="$candidate"
            break
        fi
    done

    if [[ -n "$sdk" ]]; then
        export ANDROID_HOME="$sdk"
        export ANDROID_SDK_ROOT="$sdk"
        export PATH="${sdk}/platform-tools:${PATH}"
        success "SDK_ROOT MAPPED: ${sdk}"
    fi

    if command -v adb >/dev/null 2>&1; then
        success "ADB_BIN  : $(command -v adb)"
    else
        fail E001
        return 1
    fi

    if command -v fastboot >/dev/null 2>&1; then
        success "FBOOT_BIN: $(command -v fastboot)"
    else
        fail E008
        return 1
    fi
}

check_adb() {
    step "ADB TARGET HANDSHAKE"

    command -v adb >/dev/null 2>&1 || { fail E001; return 1; }

    progress_bar 30 "INITIALIZING ADB DAEMON..."
    adb start-server >> "$LOG_FILE" 2>&1 || {
        echo
        fail E001
        return 1
    }
    progress_bar 70 "PROBING ATTACHED TARGETS..."

    local output
    output="$(adb devices 2>&1)"
    progress_bar 100 "TARGET PROBE COMPLETE"
    echo
    echo -e "${GHOST_GRAY}${output}${RESET}"

    if echo "$output" | grep -q "unauthorized"; then
        fail E003; return 1
    fi
    if echo "$output" | grep -q "offline"; then
        fail E004; return 1
    fi
    if echo "$output" | grep -Eiq 'no permissions|insufficient permissions'; then
        fail E009; return 1
    fi

    local count
    count="$(echo "$output" | awk 'NR>1 && $2=="device" {n++} END {print n+0}')"

    if [[ "$count" -eq 0 ]]; then
        fail E002; return 1
    fi
    if [[ "$count" -gt 1 ]]; then
        fail E005; return 1
    fi

    success "ADB HANDSHAKE LOCKED (1 DEVICE ONLINE)"
}

check_fastboot() {
    step "FASTBOOT INTERFACE HANDSHAKE"

    command -v fastboot >/dev/null 2>&1 || { fail E008; return 1; }

    local attempt max_attempts=6 output=""
    for ((attempt=1; attempt<=max_attempts; attempt++)); do
        progress_bar $(( attempt * 100 / max_attempts )) "PROBING FASTBOOT BUS (${attempt}/${max_attempts})..."
        output="$(fastboot devices 2>&1)"
        if [[ -n "$output" ]]; then
            progress_bar 100 "FASTBOOT PROBE COMPLETE"
            break
        fi
        sleep 1
    done
    echo
    echo -e "${GHOST_GRAY}${output}${RESET}"

    if [[ -z "$output" ]]; then
        fail E002; return 1
    fi
    if echo "$output" | grep -Eiq 'permission denied|access denied|no permissions'; then
        fail E009; return 1
    fi
    if ! echo "$output" | grep -qE '[[:space:]]fastboot'; then
        fail E002; return 1
    fi

    local fb_count
    fb_count="$(echo "$output" | awk '$2=="fastboot" {n++} END {print n+0}')"
    if (( fb_count > 1 )); then
        fail E018; return 1
    fi

    success "FASTBOOT INTERFACE LOCKED (1 DEVICE)"
}

check_qdl() {
    step "QUALCOMM EDL / QDL (05C6:9008) INTERCEPT"

    command -v lsusb >/dev/null 2>&1 || { fail E001; return 1; }

    local attempt max_attempts=6 usb_list=""
    for ((attempt=1; attempt<=max_attempts; attempt++)); do
        progress_bar $(( attempt * 100 / max_attempts )) "TRACING USB BUS FOR QDL (${attempt}/${max_attempts})..."
        usb_list="$(lsusb 2>/dev/null)"
        if echo "$usb_list" | grep -Eiq 'Qualcomm|QDL|05c6:9008|05c6:900e'; then
            progress_bar 100 "USB BUS TRACE COMPLETE"
            success "QUALCOMM EDL/QDL NODE DETECTED"
            return 0
        fi
        sleep 1
    done
    echo

    fail E010
    return 1
}

select_serial_port() {
    step "SERIAL TTY NODE ALLOCATION"

    local ports=()
    local port
    shopt -s nullglob
    for port in /dev/ttyUSB* /dev/ttyACM*; do
        [[ -e "$port" ]] && ports+=("$port")
    done
    shopt -u nullglob

    if [[ ${#ports[@]} -eq 0 ]]; then
        fail E011
        return 1
    fi

    if [[ ${#ports[@]} -eq 1 ]]; then
        SERIAL_PORT="${ports[0]}"
        if [[ ! -r "$SERIAL_PORT" || ! -w "$SERIAL_PORT" ]]; then
            warn "시리얼 포트(${SERIAL_PORT}) 직접 읽기/쓰기 권한 부족 - sudo 권한으로 실행됩니다."
        fi
        success "SINGLE TTY NODE AUTO-LOCKED: ${SERIAL_PORT}"
        return 0
    fi

    echo -e "  ${PURE_WHITE}${BOLD}[ ACTIVE TTY NODES ]${RESET}"
    sline
    local i=1
    for port in "${ports[@]}"; do
        echo -e "   ${MATRIX_GREEN}${BOLD}[${i}]${RESET} ${PURE_WHITE}${port}${RESET}"
        ((i++))
    done

    local selected=""
    prompt_input "TTY INDEX (1~${#ports[@]})" selected
    selected="$(sanitize_input_str "$selected")"

    if [[ ! "$selected" =~ ^[0-9]+$ ]] || (( selected < 1 || selected > ${#ports[@]} )); then
        error "잘못된 시리얼 포트 번호입니다. (입력값: '${selected}')"
        return 1
    fi

    SERIAL_PORT="${ports[$((selected - 1))]}"
    if [[ ! -c "$SERIAL_PORT" ]]; then
        fail E011
        return 1
    fi
    success "TTY NODE LOCKED: ${SERIAL_PORT}"
}

validate_executable_payload() {
    local file_path="$1"
    local err_code="$2"

    if [[ ! -f "$file_path" ]]; then
        fail "$err_code"
        return 1
    fi
    if [[ ! -r "$file_path" || ! -s "$file_path" ]]; then
        fail E017
        return 1
    fi
    return 0
}

resolve_cwc_script_in_dir() {
    local dir="$1"
    if [[ -f "${dir}/flash_image-mini" ]]; then
        printf "%s" "${dir}/flash_image-mini"
        return 0
    elif [[ -f "${dir}/flash_nand_only_linux.sh" ]]; then
        printf "%s" "${dir}/flash_nand_only_linux.sh"
        return 0
    else
        local found
        found="$(find "$dir" -maxdepth 1 -type f \( -name "flash_image-mini*" -o -name "${CWC_FILE_PATTERN}" \) | head -n 1)"
        if [[ -n "$found" ]]; then
            printf "%s" "$found"
            return 0
        fi
    fi
    return 1
}

run_cwc_flash_core() {
    local target_dir="$1"
    local target_label="$2"
    local explicit_script="${3:-}"
    local flash_script=""

    if [[ ! -d "$target_dir" ]]; then
        fail E016
        pause_screen
        return 1
    fi

    if [[ -n "$explicit_script" && -f "$explicit_script" ]]; then
        flash_script="$explicit_script"
    else
        flash_script="$(resolve_cwc_script_in_dir "$target_dir")" || {
            fail E006
            pause_screen
            return 1
        }
    fi

    validate_executable_payload "$flash_script" E006 || { pause_screen; return 1; }
    check_disk_space "$target_dir"

    local script_name
    script_name="$(basename "$flash_script")"

    echo
    box_top "$VOID_PURPLE"
    box_row "$VOID_PURPLE" "$BOLD" "PAYLOAD LOCKED :: CWC NAND FIRMWARE"
    box_mid "$VOID_PURPLE"
    box_row "$VOID_PURPLE" "$PURE_WHITE" "TARGET_VER  : ${target_label}"
    box_row "$VOID_PURPLE" "$ICE_CYAN" "PAYLOAD_BIN : ${script_name}"
    box_row "$VOID_PURPLE" "$ASH_GRAY" "PAYLOAD_DIR : ${target_dir}"
    box_bot "$VOID_PURPLE"

    install_dependencies || { pause_screen; return 1; }
    setup_android_path || { pause_screen; return 1; }
    check_adb || { pause_screen; return 1; }

    if ! prompt_confirm "타겟을 EDL 모드로 전환하고 CWC 업데이트를 시작할까요?"; then
        fail E014
        pause_screen
        return 1
    fi

    step "SUDO PRIVILEGE ESCALATION"
    if ! sudo -v; then
        fail E012
        pause_screen
        return 1
    fi
    success "ROOT PRIVILEGE GRANTED"

    step "INJECTING EDL REBOOT VECTOR"
    progress_bar 20 "ELEVATING ADB DAEMON TO ROOT..."
    if ! adb root >> "$LOG_FILE" 2>&1; then
        echo
        error "ADB root 실행 실패 (장치 디버깅 권한 또는 빌드 타입 확인)"
        pause_screen
        return 1
    fi
    sleep 1

    progress_bar 50 "TRANSMITTING EDL REBOOT SIGNAL..."
    if ! adb shell reboot -f edl >> "$LOG_FILE" 2>&1; then
        echo
        error "EDL 전환 명령 전송 실패"
        pause_screen
        return 1
    fi

    local w
    for ((w=1; w<=10; w++)); do
        progress_bar $(( 50 + w * 5 )) "AWAITING USB RE-ENUMERATION..."
        sleep 0.5
    done

    check_qdl || { pause_screen; return 1; }
    select_serial_port || { pause_screen; return 1; }

    echo
    box_top "$WARN_AMBER"
    box_row "$WARN_AMBER" "$BOLD" "FINAL FLASHING CONFIRMATION [CWC NAND]"
    box_mid "$WARN_AMBER"
    box_row "$WARN_AMBER" "$PURE_WHITE" "TARGET : ${target_label}"
    box_row "$WARN_AMBER" "$ICE_CYAN" "BINARY : ${script_name}"
    box_row "$WARN_AMBER" "$ICE_CYAN" "TTY    : ${SERIAL_PORT}"
    box_bot "$WARN_AMBER"

    if ! prompt_confirm "지금 CWC NAND 펌웨어 플래싱을 실행하시겠습니까?"; then
        fail E014
        pause_screen
        return 1
    fi

    step "EXECUTING CWC NAND FLASH STREAM"
    local prev_dir="$PWD"
    if ! cd "$target_dir"; then
        fail E006
        pause_screen
        return 1
    fi

    local exec_cmd=()
    if [[ "$flash_script" == *.sh ]]; then
        exec_cmd=(sudo env "PATH=${PATH}" bash "$flash_script" "$SERIAL_PORT")
    elif [[ -x "$flash_script" ]]; then
        exec_cmd=(sudo env "PATH=${PATH}" "$flash_script" "$SERIAL_PORT")
    else
        exec_cmd=(sudo env "PATH=${PATH}" bash "$flash_script" "$SERIAL_PORT")
    fi

    if run_live_stream "$script_name" "${exec_cmd[@]}"; then
        echo
        dline
        success "CWC FIRMWARE DEPLOYMENT COMPLETE :: [${target_label}]"
        dline
    else
        fail E013
    fi

    cd "$prev_dir" 2>/dev/null || true
    pause_screen
}

build_version_glob() {
    local base_pattern="$1"
    local ver_input="$2"

    if [[ -z "$ver_input" ]]; then
        printf "%s" "$base_pattern"
        return 0
    fi

    local clean_ver="${ver_input#v}"
    clean_ver="${clean_ver#V}"

    if [[ "$base_pattern" == *"{VER}"* ]]; then
        printf "%s" "${base_pattern//\{VER\}/$clean_ver}"
        return 0
    fi

    if [[ "$base_pattern" == *"*"* ]]; then
        printf "*%s*%s" "$clean_ver" "$base_pattern"
        return 0
    fi

    printf "*%s*%s*" "$clean_ver" "$base_pattern"
}

matches_version_pattern() {
    local target_str="$1"
    local ver_input="$2"

    [[ -z "$ver_input" ]] && return 0

    local clean_ver="${ver_input#v}"
    clean_ver="${clean_ver#V}"

    if [[ "$ver_input" == *"*"* || "$ver_input" == *"?"* ]]; then
        [[ "${target_str,,}" == ${ver_input,,} ]] && return 0
    fi

    if [[ "${target_str,,}" == *"${ver_input,,}"* || "${target_str,,}" == *"${clean_ver,,}"* ]]; then
        return 0
    fi

    return 1
}

flow_cwc_version_select() {
    show_cwc_banner
    cyber_box "2. 업데이트 버전 선택 > 버전 입력 > 업데이트" "$VOID_PURPLE"

    info "검색할 버전 숫자 또는 문자열을 입력하세요 (예: 0.7.1.1, v0.7.1.1-002 / 전체 목록: Enter)"
    local raw_ver="" ver_query=""
    prompt_input "CWC VERSION QUERY" raw_ver || return 1
    ver_query="$(sanitize_input_str "$raw_ver")"

    if [[ -n "$ver_query" ]] && has_shell_injection "$ver_query"; then
        fail E015
        pause_screen
        return 1
    fi

    step "SCANNING LOCAL REPOSITORIES FOR CWC PACKAGES"

    local search_dirs=("$DEFAULT_AP_ROOT" "$PWD" "$HOME/Desktop" "$HOME/Documents" "$HOME/Downloads" "/tmp")
    local matched_scripts=()
    local dir res

    progress_bar 15 "INITIALIZING SCAN VECTORS..."
    local idx=0
    local total=${#search_dirs[@]}

    for dir in "${search_dirs[@]}"; do
        ((idx++))
        local pct=$(( 15 + (idx * 80 / total) ))
        progress_bar "$pct" "SCANNING: ${dir##*/}"

        [[ -d "$dir" ]] || continue
        if [[ ! -r "$dir" || ! -x "$dir" ]]; then
            warn "[EXCEPTION] 권한 부족으로 경로 건너뜀: ${dir}"
            continue
        fi

        while IFS= read -r res; do
            [[ -n "$res" ]] || continue
            local base_name parent_name full_check
            base_name="$(basename "$res")"
            parent_name="$(basename "$(dirname "$res")")"
            full_check="${parent_name}/${base_name}"

            if matches_version_pattern "$full_check" "$ver_query" || matches_version_pattern "$res" "$ver_query"; then
                if [[ -r "$res" ]]; then
                    matched_scripts+=("$res")
                else
                    warn "[EXCEPTION] 스크립트 읽기 권한 없음: ${res}"
                fi
            fi
        done < <(find "$dir" -maxdepth 5 -type f \( -name "flash_image-mini*" -o -name "${CWC_FILE_PATTERN}" \) 2>/dev/null)
    done
    progress_bar 100 "CWC PACKAGE SCAN COMPLETE"

    local unique_scripts=()
    local s u dup
    for s in "${matched_scripts[@]}"; do
        dup=0
        for u in "${unique_scripts[@]}"; do
            [[ "$s" == "$u" ]] && dup=1 && break
        done
        [[ $dup -eq 0 ]] && unique_scripts+=("$s")
    done

    if [[ ${#unique_scripts[@]} -eq 0 ]]; then
        error "[EXCEPTION] 입력한 버전('${ver_query:-ALL}')에 일치하는 CWC 패키지를 찾지 못했습니다."
        fail E006
        pause_screen
        return 1
    fi

    echo
    echo -e "  ${PURE_WHITE}${BOLD}[ MATCHED CWC PAYLOADS (QUERY: ${ver_query:-ALL}) ]${RESET}"
    sline
    local i=1
    local pkg_dir ver_label
    for s in "${unique_scripts[@]}"; do
        pkg_dir="$(dirname "$s")"
        ver_label="$(basename "$(dirname "$pkg_dir")") / $(basename "$pkg_dir")"
        echo -e "   ${VOID_PURPLE}${BOLD}[${i}]${RESET} ${PURE_WHITE}${ver_label}${RESET}"
        echo -e "       ${GHOST_GRAY}├── FILE: ${s##*/}${RESET}"
        echo -e "       ${GHOST_GRAY}└── PATH: ${s}${RESET}"
        ((i++))
    done

    local choice=""
    prompt_input "SELECT TARGET INDEX (1~${#unique_scripts[@]}, ABORT: 0)" choice || return 1
    choice="$(sanitize_input_str "$choice")"

    if [[ "$choice" == "0" ]]; then
        warn "[EXCEPTION] 오퍼레이터에 의해 선택이 취소되었습니다."
        pause_screen
        return 1
    fi

    if [[ -z "$choice" || ! "$choice" =~ ^[0-9]+$ ]]; then
        error "[EXCEPTION] 숫자만 입력해야 합니다. (입력값: '${choice}')"
        pause_screen
        return 1
    fi

    if (( choice < 1 || choice > ${#unique_scripts[@]} )); then
        error "[EXCEPTION] 선택 범위(1~${#unique_scripts[@]})를 벗어났습니다. (입력값: ${choice})"
        pause_screen
        return 1
    fi

    local chosen_script="${unique_scripts[$((choice - 1))]}"
    local chosen_dir
    chosen_dir="$(dirname "$chosen_script")"
    local chosen_ver
    chosen_ver="$(basename "$(dirname "$chosen_dir")")/$(basename "$chosen_dir")"

    success "TARGET LOCKED: ${chosen_ver}"
    sleep 1

    run_cwc_flash_core "$chosen_dir" "$chosen_ver" "$chosen_script"
}

flow_cwc_path_inject() {
    show_cwc_banner
    cyber_box "3. 파일 경로 삽입 > 파일경로 입력 > 업데이트" "$VOID_PURPLE"

    echo
    info "CWC 패키지 폴더 경로 또는 'flash_image-mini' / 'flash_nand_only_linux.sh' 경로를 입력하세요."
    info "기본 경로(Enter): ${DEFAULT_CWC_SCRIPT}"

    local raw_path=""
    prompt_path_input "CWC TARGET PATH" raw_path "$DEFAULT_CWC_SCRIPT" || return 1

    raw_path="$(sanitize_input_str "$raw_path")"
    raw_path="${raw_path/#\~/$HOME}"

    if [[ -z "$raw_path" ]]; then
        error "[EXCEPTION] 경로가 입력되지 않았습니다."
        pause_screen
        return 1
    fi

    if has_shell_injection "$raw_path"; then
        fail E015
        pause_screen
        return 1
    fi

    step "VALIDATING INJECTED CWC PAYLOAD PATH"
    simulate_progress 0.5 "VERIFYING TARGET PAYLOAD..."

    local resolved_dir=""
    local resolved_script=""
    if [[ -f "$raw_path" ]]; then
        resolved_dir="$(cd "$(dirname "$raw_path")" 2>/dev/null && pwd)" || { fail E016; pause_screen; return 1; }
        resolved_script="${resolved_dir}/$(basename "$raw_path")"
    elif [[ -d "$raw_path" ]]; then
        resolved_dir="$(cd "$raw_path" 2>/dev/null && pwd)" || { fail E016; pause_screen; return 1; }
        resolved_script="$(resolve_cwc_script_in_dir "$resolved_dir")" || {
            fail E016
            pause_screen
            return 1
        }
    else
        fail E016
        pause_screen
        return 1
    fi

    local custom_label="CWC ($(basename "$resolved_dir"))"

    success "PAYLOAD VERIFIED: ${resolved_script}"
    sleep 1

    run_cwc_flash_core "$resolved_dir" "$custom_label" "$resolved_script"
}

flow_cwc_quick_preset() {
    show_cwc_banner
    cyber_box "1. 기본 지정 CWC 타겟 즉시 실행 (${CWC_TAG})" "$VOID_PURPLE"

    if [[ ! -f "$DEFAULT_CWC_SCRIPT" ]]; then
        error "[EXCEPTION] 지정된 기본 CWC 파일을 찾을 수 없습니다: ${DEFAULT_CWC_SCRIPT}"
        fail E006
        pause_screen
        return 1
    fi

    local resolved_dir
    resolved_dir="$(cd "$DEFAULT_CWC_DIR" 2>/dev/null && pwd)" || { fail E016; pause_screen; return 1; }
    local label="${DEFAULT_CWC_SCRIPT#"$DEFAULT_AP_ROOT/"}"

    success "PRESET PAYLOAD LOCKED: ${DEFAULT_CWC_SCRIPT}"
    sleep 1

    run_cwc_flash_core "$resolved_dir" "$label" "$DEFAULT_CWC_SCRIPT"
}

menu_cwc() {
    while true; do
        show_cwc_banner

        echo
        echo -e "  ${VOID_PURPLE}${BOLD}[ CWC UPDATE :: SELECT INJECTION MODE ]${RESET}"
        sline
        echo -e "   ${MATRIX_GREEN}${BOLD}[1]${RESET} ${PURE_WHITE}기본 CWC 경로 즉시 업데이트${RESET} ${GHOST_GRAY}(${CWC_TAG} / ${DEFAULT_CWC_SCRIPT##*/})${RESET}"
        echo -e "   ${VOID_PURPLE}${BOLD}[2]${RESET} ${PURE_WHITE}업데이트 버전 선택${RESET}"
        echo -e "   ${VOID_PURPLE}${BOLD}[3]${RESET} ${PURE_WHITE}파일 경로 삽입${RESET}"
        sline
        echo -e "   ${GHOST_GRAY}${BOLD}[0]${RESET} ${PURE_WHITE}메인 메뉴로 복귀${RESET}"
        line

        local sub_choice=""
        prompt_input "CWC MODE (1 / 2 / 3 / 0)" sub_choice || return 0
        sub_choice="$(sanitize_input_str "$sub_choice")"

        case "$sub_choice" in
            1) flow_cwc_quick_preset ;;
            2) flow_cwc_version_select ;;
            3) flow_cwc_path_inject ;;
            0) return 0 ;;
            *)
                error "잘못된 입력입니다. 1, 2, 3 또는 0을 입력하세요."
                sleep 1
                ;;
        esac
    done
}

launch_external_ivi_terminal() {
    local target_dir="$1"
    local target_script="$2"
    local status_file="$3"
    local term_log_file="$4"
    local script_name
    script_name="$(basename "$target_script")"

    local runner_script="${LOG_DIR}/ivi_ext_runner_${SESSION_ID}_$$.sh"
    cat > "$runner_script" <<'RUNNER_EOF'
#!/usr/bin/env bash
set -u

T_DIR="$1"
T_SCRIPT="$2"
S_FILE="$3"
L_FILE="$4"

RESET='\033[0m'
BOLD='\033[1m'
GREEN='\033[38;2;0;255;65m'
CYAN='\033[38;2;0;240;255m'
AMBER='\033[38;2;255;184;0m'
RED='\033[38;2;255;36;66m'
WHITE='\033[38;2;245;250;255m'

clear
echo -e "${CYAN}${BOLD}======================================================================${RESET}"
echo -e "${CYAN}${BOLD}  BLACKICE EXTERNAL IVI FLASH EXECUTION TERMINAL${RESET}"
echo -e "${CYAN}${BOLD}======================================================================${RESET}"
echo -e "${WHITE}  TARGET DIR    : ${T_DIR}${RESET}"
echo -e "${WHITE}  TARGET SCRIPT : ${T_SCRIPT}${RESET}"
echo -e "${WHITE}  SESSION LOG   : ${L_FILE}${RESET}"
echo -e "${CYAN}${BOLD}----------------------------------------------------------------------${RESET}"

if [[ ! -d "$T_DIR" ]]; then
    echo -e "${RED}${BOLD}[-] ERROR: 대상 디렉터리를 찾을 수 없습니다: ${T_DIR}${RESET}"
    echo "FAIL:MISSING_DIR" > "$S_FILE"
    exit 1
fi

if [[ ! -f "$T_SCRIPT" ]]; then
    echo -e "${RED}${BOLD}[-] ERROR: 대상 스크립트를 찾을 수 없습니다: ${T_SCRIPT}${RESET}"
    echo "FAIL:MISSING_SCRIPT" > "$S_FILE"
    exit 1
fi

if ! cd "$T_DIR"; then
    echo -e "${RED}${BOLD}[-] ERROR: 디렉터리 이동 실패: ${T_DIR}${RESET}"
    echo "FAIL:CD_FAILED" > "$S_FILE"
    exit 1
fi

chmod +x "$T_SCRIPT" 2>/dev/null || true

echo -e "${GREEN}${BOLD}[*] sudo 권한 인증 및 ./ff_all.sh 실행을 시작합니다...${RESET}"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] [EXT_TERM] START dir=${T_DIR} script=${T_SCRIPT}" >> "$L_FILE" 2>/dev/null || true

if sudo -v; then
    if command -v stdbuf >/dev/null 2>&1; then
        stdbuf -oL -eL bash "$T_SCRIPT" 2>&1 | tee -a "$L_FILE"
        rc=${PIPESTATUS[0]}
    else
        bash "$T_SCRIPT" 2>&1 | tee -a "$L_FILE"
        rc=${PIPESTATUS[0]}
    fi
else
    echo -e "${RED}${BOLD}[-] ERROR: sudo 권한 인증에 실패했습니다.${RESET}"
    rc=12
fi

echo
echo -e "${CYAN}${BOLD}----------------------------------------------------------------------${RESET}"
if [[ $rc -eq 0 ]]; then
    echo -e "${GREEN}${BOLD}[+] ./ff_all.sh 프로세스가 종료 코드 0으로 완료되었습니다.${RESET}"
    echo "SUCCESS:0" > "$S_FILE"
else
    echo -e "${RED}${BOLD}[-] ./ff_all.sh 실행 중 오류가 발생했습니다. (EXIT_CODE: ${rc})${RESET}"
    echo "FAIL:${rc}" > "$S_FILE"
fi
echo -e "${AMBER}${BOLD}[*] 이 터미널 창을 닫거나 Enter를 누른 뒤, 기존 콘솔에서 Y/N 완료 여부를 입력하세요.${RESET}"
read -r _ || true
RUNNER_EOF

    chmod +x "$runner_script" || return 1

    local quoted_runner
    printf -v quoted_runner '%q %q %q %q %q' "$runner_script" "$target_dir" "$target_script" "$status_file" "$term_log_file"

    local launched=0

    if [[ -n "${BI_INLINE:-}" ]]; then
        # xp2console 앱: 같은 탭에서 실행해야 진행 현황(fastboot 단계)이 앱 화면에 잡힌다
        bash -c "$quoted_runner"
        launched=1
    elif [[ -n "${DISPLAY:-}" || -n "${WAYLAND_DISPLAY:-}" ]]; then
        if command -v gnome-terminal >/dev/null 2>&1; then
            gnome-terminal --title="BLACKICE // IVI FLASH (${script_name})" -- bash -lc "$quoted_runner" >> "$LOG_FILE" 2>&1 &
            launched=1
        elif command -v konsole >/dev/null 2>&1; then
            konsole --new-tab -e bash -lc "$quoted_runner" >> "$LOG_FILE" 2>&1 &
            launched=1
        elif command -v xfce4-terminal >/dev/null 2>&1; then
            xfce4-terminal --title="BLACKICE // IVI FLASH (${script_name})" -e "bash -lc ${quoted_runner@Q}" >> "$LOG_FILE" 2>&1 &
            launched=1
        elif command -v tilix >/dev/null 2>&1; then
            tilix -e "bash -lc ${quoted_runner@Q}" >> "$LOG_FILE" 2>&1 &
            launched=1
        elif command -v mate-terminal >/dev/null 2>&1; then
            mate-terminal --title="BLACKICE // IVI FLASH (${script_name})" -e "bash -lc ${quoted_runner@Q}" >> "$LOG_FILE" 2>&1 &
            launched=1
        elif command -v x-terminal-emulator >/dev/null 2>&1; then
            x-terminal-emulator -e bash -lc "$quoted_runner" >> "$LOG_FILE" 2>&1 &
            launched=1
        elif command -v xterm >/dev/null 2>&1; then
            xterm -T "BLACKICE // IVI FLASH (${script_name})" -e bash -lc "$quoted_runner" >> "$LOG_FILE" 2>&1 &
            launched=1
        fi
    fi

    if [[ $launched -eq 0 ]] && command -v tmux >/dev/null 2>&1 && [[ -n "${TMUX:-}" ]]; then
        tmux new-window -n "ivi_flash" "$quoted_runner" >> "$LOG_FILE" 2>&1 && launched=1
    fi

    if [[ $launched -eq 0 ]]; then
        warn "GUI 터미널 에뮬레이터를 감지하지 못해 백그라운드 외부 서브셸로 실행합니다. (로그: ${term_log_file})"
        setsid bash -lc "$quoted_runner" < /dev/null >> "$LOG_FILE" 2>&1 &
        launched=1
    fi

    sleep 0.5
    rm -f "$runner_script" 2>/dev/null || true
    return 0
}

prompt_ivi_completion_yn() {
    local status_file="$1"
    local auto_status=""
    if [[ -f "$status_file" ]]; then
        auto_status="$(cat "$status_file" 2>/dev/null || true)"
    fi

    echo
    box_top "$ICE_CYAN"
    box_row "$ICE_CYAN" "$BOLD" "EXTERNAL IVI TERMINAL COMPLETION CHECK [Y/N]"
    box_mid "$ICE_CYAN"
    if [[ -n "$auto_status" ]]; then
        box_row "$ICE_CYAN" "$MATRIX_GREEN" "TERM_SIGNAL : ${auto_status}"
    else
        box_row "$ICE_CYAN" "$WARN_AMBER" "TERM_SIGNAL : RUNNING / AWAITING OPERATOR INPUT"
    fi
    box_row "$ICE_CYAN" "$ASH_GRAY" "별도 터미널에서 IVI 업데이트 완료 여부를 Y 또는 N으로 입력하세요."
    box_bot "$ICE_CYAN"

    local yn=""
    while true; do
        echo -ne "  ${ICE_CYAN}└─ IVI 업데이트가 정상 완료되었습니까? ${PURE_WHITE}[Y/N]${ICE_CYAN} » ${RESET}"
        if ! IFS= read -r yn; then
            echo
            return 1
        fi
        yn="$(sanitize_input_str "$yn")"
        case "${yn^^}" in
            Y|YES)
                rm -f "$status_file" 2>/dev/null || true
                return 0
                ;;
            N|NO)
                rm -f "$status_file" 2>/dev/null || true
                return 1
                ;;
            *)
                error "Y 또는 N만 입력해 주십시오. (입력값: '${yn}')"
                ;;
        esac
    done
}

run_ivi_flash_core() {
    local target_script="$1"
    local target_label="$2"

    validate_executable_payload "$target_script" E007 || { pause_screen; return 1; }

    local target_dir
    target_dir="$(cd "$(dirname "$target_script")" 2>/dev/null && pwd)" || { fail E016; pause_screen; return 1; }
    check_disk_space "$target_dir"

    echo
    box_top "$ICE_CYAN"
    box_row "$ICE_CYAN" "$BOLD" "PAYLOAD LOCKED :: IVI SYSTEM FIRMWARE"
    box_mid "$ICE_CYAN"
    box_row "$ICE_CYAN" "$PURE_WHITE" "TARGET_VER  : ${target_label}"
    box_row "$ICE_CYAN" "$ASH_GRAY" "SCRIPT_PATH : ${target_script}"
    box_bot "$ICE_CYAN"

    install_dependencies || { pause_screen; return 1; }
    setup_android_path || { pause_screen; return 1; }
    check_adb || { pause_screen; return 1; }

    if ! prompt_confirm "타겟을 Bootloader 모드로 전환하고 IVI 업데이트를 시작할까요?"; then
        fail E014
        pause_screen
        return 1
    fi

    step "INJECTING BOOTLOADER REBOOT VECTOR"
    progress_bar 20 "VERIFYING ADB ROOT PRIVILEGE..."
    if ! adb root >> "$LOG_FILE" 2>&1; then
        warn "ADB root 권한 요청 생략됨 (장치 정책)."
    fi
    sleep 1

    progress_bar 50 "TRANSMITTING BOOTLOADER REBOOT SIGNAL..."
    if ! adb reboot bootloader >> "$LOG_FILE" 2>&1; then
        echo
        error "Bootloader 전환 명령 전송 실패"
        pause_screen
        return 1
    fi

    local w
    for ((w=1; w<=10; w++)); do
        progress_bar $(( 50 + w * 5 )) "AWAITING FASTBOOT INTERFACE..."
        sleep 0.5
    done

    check_fastboot || { pause_screen; return 1; }

    echo
    box_top "$WARN_AMBER"
    box_row "$WARN_AMBER" "$BOLD" "FINAL FLASHING CONFIRMATION [IVI SYSTEM]"
    box_mid "$WARN_AMBER"
    box_row "$WARN_AMBER" "$PURE_WHITE" "TARGET : ${target_label}"
    box_row "$WARN_AMBER" "$ICE_CYAN" "SCRIPT : ${target_script##*/}"
    box_bot "$WARN_AMBER"

    if ! prompt_confirm "지금 IVI 시스템 펌웨어 플래싱을 실행하시겠습니까?"; then
        fail E014
        pause_screen
        return 1
    fi

    step "SUDO PRIVILEGE ESCALATION"
    if ! sudo -v; then
        fail E012
        pause_screen
        return 1
    fi
    success "ROOT PRIVILEGE GRANTED"

    step "LAUNCHING EXTERNAL TERMINAL FOR IVI FLASH"
    local status_file="/tmp/ivi_flash_status_${SESSION_ID}_$$.txt"
    rm -f "$status_file" 2>/dev/null || true

    if ! launch_external_ivi_terminal "$target_dir" "$target_script" "$status_file" "$LOG_FILE"; then
        rm -f "$status_file" 2>/dev/null || true
        fail E013
        pause_screen
        return 1
    fi

    success "별도 터미널 창에서 IVI 플래싱(${target_script##*/})이 실행 중입니다."
    info "작업 디렉터리: ${target_dir}"
    info "외부 터미널 작업이 끝나면 아래에서 완료 여부(Y/N)를 입력하세요."

    if prompt_ivi_completion_yn "$status_file"; then
        echo
        dline
        success "IVI FIRMWARE DEPLOYMENT CONFIRMED [Y] :: [${target_label}]"
        dline
    else
        echo
        dline
        fail E013
        dline
    fi

    pause_screen
}

flow_ivi_version_select() {
    show_ivi_banner
    cyber_box "2. 업데이트 버전 선택 > 버전 입력 > 업데이트" "$ICE_CYAN"

    info "검색할 IVI 버전 숫자 또는 문자열을 입력하세요 (예: 0.7.1.1, v0.7.1.1-001 / 전체 목록: Enter)"
    local raw_ver="" ver_query=""
    prompt_input "IVI VERSION QUERY" raw_ver || return 1
    ver_query="$(sanitize_input_str "$raw_ver")"

    if [[ -n "$ver_query" ]] && has_shell_injection "$ver_query"; then
        fail E015
        pause_screen
        return 1
    fi

    step "SCANNING LOCAL REPOSITORIES FOR IVI PACKAGES"

    local search_dirs=("$DEFAULT_AP_ROOT" "$PWD" "$HOME/Desktop" "$HOME/Documents" "$HOME/Downloads" "/tmp")
    local matched_scripts=()
    local dir res

    progress_bar 15 "INITIALIZING SCAN VECTORS..."
    local idx=0
    local total=${#search_dirs[@]}

    for dir in "${search_dirs[@]}"; do
        ((idx++))
        local pct=$(( 15 + (idx * 80 / total) ))
        progress_bar "$pct" "SCANNING: ${dir##*/}"

        [[ -d "$dir" ]] || continue
        if [[ ! -r "$dir" || ! -x "$dir" ]]; then
            warn "[EXCEPTION] 권한 부족으로 경로 건너뜀: ${dir}"
            continue
        fi

        while IFS= read -r res; do
            [[ -n "$res" ]] || continue
            local base_name parent_name full_check
            base_name="$(basename "$res")"
            parent_name="$(basename "$(dirname "$res")")"
            full_check="${parent_name}/${base_name}"

            if matches_version_pattern "$full_check" "$ver_query" || matches_version_pattern "$res" "$ver_query"; then
                if [[ -r "$res" ]]; then
                    matched_scripts+=("$res")
                else
                    warn "[EXCEPTION] 스크립트 읽기 권한 없음: ${res}"
                fi
            fi
        done < <(find "$dir" -maxdepth 5 -type f \( -name "$(build_version_glob "$IVI_FILE_PATTERN" "$ver_query")" -o -name "${IVI_FILE_PATTERN}" \) 2>/dev/null)
    done
    progress_bar 100 "IVI PACKAGE SCAN COMPLETE"

    local unique_scripts=()
    local s u dup
    for s in "${matched_scripts[@]}"; do
        dup=0
        for u in "${unique_scripts[@]}"; do
            [[ "$s" == "$u" ]] && dup=1 && break
        done
        [[ $dup -eq 0 ]] && unique_scripts+=("$s")
    done

    if [[ ${#unique_scripts[@]} -eq 0 ]]; then
        error "[EXCEPTION] 입력한 버전('${ver_query:-ALL}')에 일치하는 IVI 스크립트를 찾지 못했습니다."
        fail E007
        pause_screen
        return 1
    fi

    echo
    echo -e "  ${PURE_WHITE}${BOLD}[ MATCHED IVI PAYLOADS (QUERY: ${ver_query:-ALL}) ]${RESET}"
    sline
    local i=1
    local pkg_dir ver_label
    for s in "${unique_scripts[@]}"; do
        pkg_dir="$(dirname "$s")"
        ver_label="$(basename "$(dirname "$pkg_dir")") / $(basename "$pkg_dir")"
        echo -e "   ${ICE_CYAN}${BOLD}[${i}]${RESET} ${PURE_WHITE}${ver_label}${RESET}"
        echo -e "       ${GHOST_GRAY}├── SCRIPT: ${s##*/}${RESET}"
        echo -e "       ${GHOST_GRAY}└── PATH  : ${s}${RESET}"
        ((i++))
    done

    local choice=""
    prompt_input "SELECT TARGET INDEX (1~${#unique_scripts[@]}, ABORT: 0)" choice || return 1
    choice="$(sanitize_input_str "$choice")"

    if [[ "$choice" == "0" ]]; then
        warn "[EXCEPTION] 오퍼레이터에 의해 선택이 취소되었습니다."
        pause_screen
        return 1
    fi

    if [[ -z "$choice" || ! "$choice" =~ ^[0-9]+$ ]]; then
        error "[EXCEPTION] 숫자만 입력해야 합니다. (입력값: '${choice}')"
        pause_screen
        return 1
    fi

    if (( choice < 1 || choice > ${#unique_scripts[@]} )); then
        error "[EXCEPTION] 선택 범위(1~${#unique_scripts[@]})를 벗어났습니다. (입력값: ${choice})"
        pause_screen
        return 1
    fi

    local chosen_script="${unique_scripts[$((choice - 1))]}"
    pkg_dir="$(dirname "$chosen_script")"
    local chosen_ver
    chosen_ver="$(basename "$(dirname "$pkg_dir")")/$(basename "$pkg_dir")"

    success "TARGET LOCKED: ${chosen_ver}"
    sleep 1

    run_ivi_flash_core "$chosen_script" "$chosen_ver"
}

flow_ivi_path_inject() {
    show_ivi_banner
    cyber_box "3. 파일 경로 삽입 > 파일경로 입력 > 업데이트" "$ICE_CYAN"

    echo
    info "IVI 패키지 폴더 경로 또는 'ff_all.sh' 스크립트 경로를 입력하세요."
    info "기본 경로(Enter): ${DEFAULT_IVI_DIR}"

    local raw_path=""
    prompt_path_input "IVI TARGET PATH" raw_path "$DEFAULT_IVI_DIR" || return 1

    raw_path="$(sanitize_input_str "$raw_path")"
    raw_path="${raw_path/#\~/$HOME}"

    if [[ -z "$raw_path" ]]; then
        error "[EXCEPTION] 경로가 입력되지 않았습니다."
        pause_screen
        return 1
    fi

    if has_shell_injection "$raw_path"; then
        fail E015
        pause_screen
        return 1
    fi

    step "VALIDATING INJECTED IVI PAYLOAD PATH"
    simulate_progress 0.5 "VERIFYING TARGET PAYLOAD..."

    local resolved_script=""
    if [[ -f "$raw_path" && "$(basename "$raw_path")" == "ff_all.sh" ]]; then
        resolved_script="$raw_path"
    elif [[ -d "$raw_path" && -f "${raw_path}/ff_all.sh" ]]; then
        resolved_script="${raw_path}/ff_all.sh"
    elif [[ -d "${raw_path}/image" && -f "${raw_path}/image/ff_all.sh" ]]; then
        resolved_script="${raw_path}/image/ff_all.sh"
    else
        fail E016
        pause_screen
        return 1
    fi

    local script_dir
    script_dir="$(cd "$(dirname "$resolved_script")" 2>/dev/null && pwd)" || { fail E016; pause_screen; return 1; }
    resolved_script="${script_dir}/ff_all.sh"
    local custom_label="IVI ($(basename "$(dirname "$script_dir")")/$(basename "$script_dir"))"

    success "PAYLOAD VERIFIED: ${resolved_script}"
    sleep 1

    run_ivi_flash_core "$resolved_script" "$custom_label"
}

flow_ivi_quick_preset() {
    show_ivi_banner
    cyber_box "1. 기본 지정 IVI 타겟 즉시 실행 (${IVI_TAG})" "$ICE_CYAN"

    local target_script=""
    if [[ -f "$DEFAULT_IVI_SCRIPT" ]]; then
        target_script="$DEFAULT_IVI_SCRIPT"
    elif [[ -d "$DEFAULT_IVI_DIR" ]]; then
        target_script="$(find "$DEFAULT_IVI_DIR" -maxdepth 1 -type f -name "${IVI_FILE_PATTERN}" | head -n 1)"
    fi

    if [[ -z "$target_script" || ! -f "$target_script" ]]; then
        error "[EXCEPTION] 지정된 기본 IVI 스크립트를 찾을 수 없습니다: ${DEFAULT_IVI_SCRIPT}"
        fail E007
        pause_screen
        return 1
    fi

    local script_dir
    script_dir="$(cd "$(dirname "$target_script")" 2>/dev/null && pwd)" || { fail E016; pause_screen; return 1; }
    target_script="${script_dir}/$(basename "$target_script")"
    local label="${DEFAULT_IVI_DIR#"$DEFAULT_AP_ROOT/"}"

    success "PRESET PAYLOAD LOCKED: ${target_script}"
    sleep 1

    run_ivi_flash_core "$target_script" "$label"
}

menu_ivi() {
    while true; do
        show_ivi_banner

        echo
        echo -e "  ${ICE_CYAN}${BOLD}[ IVI UPDATE :: SELECT INJECTION MODE ]${RESET}"
        sline
        echo -e "   ${MATRIX_GREEN}${BOLD}[1]${RESET} ${PURE_WHITE}기본 IVI 경로 즉시 업데이트${RESET} ${GHOST_GRAY}(${IVI_TAG} / ${DEFAULT_IVI_SCRIPT##*/})${RESET}"
        echo -e "   ${ICE_CYAN}${BOLD}[2]${RESET} ${PURE_WHITE}업데이트 버전 선택${RESET}"
        echo -e "   ${ICE_CYAN}${BOLD}[3]${RESET} ${PURE_WHITE}파일 경로 삽입${RESET}"
        sline
        echo -e "   ${GHOST_GRAY}${BOLD}[0]${RESET} ${PURE_WHITE}메인 메뉴로 복귀${RESET}"
        line

        local sub_choice=""
        prompt_input "IVI MODE (1 / 2 / 3 / 0)" sub_choice || return 0
        sub_choice="$(sanitize_input_str "$sub_choice")"

        case "$sub_choice" in
            1) flow_ivi_quick_preset ;;
            2) flow_ivi_version_select ;;
            3) flow_ivi_path_inject ;;
            0) return 0 ;;
            *)
                error "잘못된 입력입니다. 1, 2, 3 또는 0을 입력하세요."
                sleep 1
                ;;
        esac
    done
}

system_diagnostic() {
    show_header "SYSTEM ENVIRONMENT DIAGNOSTICS"

    step "HOST & KERNEL TELEMETRY"
    check_os

    step "CONFIGURED TARGET PAYLOAD PATHS"
    if [[ -f "$DEFAULT_CWC_SCRIPT" ]]; then
        success "CWC_TARGET_OK  :: ${DEFAULT_CWC_SCRIPT}"
    else
        warn "CWC_TARGET_N/A :: ${DEFAULT_CWC_SCRIPT}"
    fi

    if [[ -f "$DEFAULT_IVI_SCRIPT" ]]; then
        success "IVI_TARGET_OK  :: ${DEFAULT_IVI_SCRIPT}"
    elif [[ -d "$DEFAULT_IVI_DIR" ]]; then
        warn "IVI_DIR_OK (ff_all.sh 미확인) :: ${DEFAULT_IVI_DIR}"
    else
        warn "IVI_TARGET_N/A :: ${DEFAULT_IVI_DIR}"
    fi

    step "TOOLCHAIN BINARY AUDIT"
    simulate_progress 0.6 "AUDITING ADB / FASTBOOT BINARIES..."
    if command -v adb >/dev/null 2>&1; then
        success "ADB_READY      :: $(command -v adb)"
    else
        error "ADB_MISSING"
        error_help E001
    fi

    if command -v fastboot >/dev/null 2>&1; then
        success "FASTBOOT_READY :: $(command -v fastboot)"
    else
        error "FASTBOOT_MISSING"
        error_help E008
    fi

    step "TTY SERIAL & PERMISSION GROUPS"
    ls -l /dev/ttyUSB* /dev/ttyACM* 2>/dev/null || warn "활성화된 시리얼 노드가 없습니다."
    info "USER_GROUPS :: $(groups)"

    pause_screen
}

check_usb_menu() {
    show_header "USB BUS INTERFACE SCANNER"
    step "ENUMERATING USB CONTROLLERS (LSUSB)"
    if command -v lsusb >/dev/null 2>&1; then
        simulate_progress 0.5 "SCANNING USB HOST BUS..."
        echo
        lsusb | sed "s/^/  ${MATRIX_GREEN}»${RESET} /"
        echo
        success "USB BUS ENUMERATION COMPLETE"
    else
        fail E001
    fi
    pause_screen
}

show_logs() {
    show_header "OPERATION LOG ARCHIVE"
    step "LOG DIRECTORY INSPECTOR"
    info "ARCHIVE_DIR :: ${LOG_DIR}"
    sline
    ls -lh "$LOG_DIR" 2>/dev/null | sed 's/^/  /' || warn "로그 디렉터리를 읽을 수 없습니다."
    sline

    if prompt_confirm "현재 세션의 오퍼레이션 로그를 열람하시겠습니까?"; then
        if [[ -f "$LOG_FILE" ]]; then
            if command -v less >/dev/null 2>&1; then
                less "$LOG_FILE"
            else
                cat "$LOG_FILE"
                pause_screen
            fi
        else
            warn "로그 파일이 아직 생성되지 않았습니다."
            pause_screen
        fi
    fi
}

boot_sequence() {
    clear
    echo
    echo -e "  ${DARK_MATRIX}[0x00] MOUNTING KERNEL & USB SUBSYSTEMS...${RESET}"
    echo -e "  ${DARK_MATRIX}[0x01] LOADING FLASH PAYLOAD HANDLERS [SID:${SESSION_ID}]...${RESET}"
    simulate_progress 0.6 "INITIALIZING BLACKICE OPS CONSOLE v${APP_VERSION}..."
    sleep 0.15
}

main() {
    acquire_session_lock
    log_write "SESSION STARTED (Version ${APP_VERSION}, SID=${SESSION_ID})"
    boot_sequence

    while true; do
        show_menu

        local choice=""
        if ! prompt_input "CMD_VECTOR (0~5)" choice; then
            echo
            dline
            success "EOF DETECTED :: SESSION TERMINATED [SID:${SESSION_ID}]"
            dline
            exit 0
        fi
        choice="$(sanitize_input_str "$choice")"

        case "$choice" in
            1) menu_cwc ;;
            2) menu_ivi ;;
            3) system_diagnostic ;;
            4) check_usb_menu ;;
            5) show_logs ;;
            0)
                echo
                dline
                success "SESSION TERMINATED [SID:${SESSION_ID}]. LOG SAVED AT: ${LOG_FILE}"
                dline
                echo
                exit 0
                ;;
            *)
                error "INVALID COMMAND VECTOR."
                sleep 1
                ;;
        esac
    done
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
