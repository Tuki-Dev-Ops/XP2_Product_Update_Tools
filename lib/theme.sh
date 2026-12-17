#!/usr/bin/env bash
BLUE='' GREEN='' RED='' AMBER='' DIM='' RESET='' BOLD=''
if [[ -t 1 && ${TERM:-dumb} != dumb && -z ${NO_COLOR:-} ]]; then
 BLUE=$'\033[1;36m'; GREEN=$'\033[1;32m'; RED=$'\033[1;31m'; AMBER=$'\033[1;33m'; DIM=$'\033[2m'; RESET=$'\033[0m'; BOLD=$'\033[1m'
fi
PURPLE=${BLUE:+$'\033[1;35m'}
WIDTH=68
if [[ ${COLUMNS:-} =~ ^[0-9]+$ ]]; then WIDTH=$(( COLUMNS<68 ? COLUMNS : 68 )); fi
rule(){ local i; printf '%s' "$BLUE"; for ((i=0;i<WIDTH;i++)); do printf '━'; done; printf '%s\n' "$RESET"; }
heading(){ printf '\n'; rule; printf '%s  %s%s\n' "$BOLD" "$1" "$RESET"; rule; }
brand(){ heading 'SYSTEM SETUP MANAGER  /  시스템 설정 관리자'; printf '  작업자     홍성범\n  작업일자   2026.12.04\n  작업버전   0.0.014version\n'; rule; }
ask(){ local message=$1; shift; printf '\n  %s%s%s\n%s  ❯ %s' "$BOLD" "$message" "$RESET" "$BLUE" "$RESET"; read -r "$@"; }
# Korean Hangul is two terminal columns; ASCII is one.
pad(){ local s=$1 target=$2 i ch n=0; for ((i=0;i<${#s};i++)); do ch=${s:i:1}; case $ch in [가-힣]|[ㄱ-ㅎ]|[ㅏ-ㅣ]) n=$((n+2));; *) n=$((n+1));; esac; done; printf '%s' "$s"; if ((n<target)); then printf '%*s' "$((target-n))" ''; fi; }
