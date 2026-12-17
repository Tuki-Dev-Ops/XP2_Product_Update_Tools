#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/theme.sh"
TOTAL=10
DONE=0
FAILED=0
PASSES=0
WAITING=0
CURRENT='초기화'
LAST_ERROR=''
NAMES=(); STATES=(); DETAILS=(); PLAN=(); WARNINGS=0
LOG=$(mktemp "${TMPDIR:-/tmp}/system-setup-XXXXXXXX.log") || exit 1
exec > >(tee >(sed $'s/\033\[[0-9;]*m//g' >> "$LOG")) 2>&1
section(){ heading "$1"; }
diagnostic(){ LAST_ERROR="$1: $2 / $3 / $4"; printf '\n'; rule; printf '%s  오류 %s | %s%s\n' "$RED" "$1" "$2" "$RESET"; printf '  발생 근거\n    %s\n  권장 조치\n    %s\n' "$3" "$4"; rule; }
banner(){ brand; printf '  로그: %s\n' "$LOG"; }
bar(){ local i; printf '\n  %s진행률%s  %3d%%  %02d/%02d\n  %s' "$BOLD" "$RESET" "$((DONE*100/TOTAL))" "$DONE" "$TOTAL" "$BLUE"; for ((i=0;i<30;i++)); do if ((i<DONE*30/TOTAL)); then printf '━'; else printf '░'; fi; done; printf '%s\n  %s완료 %02d%s   %s실패 %02d%s   대기 %02d   미진행 %02d\n' "$RESET" "$GREEN" "$PASSES" "$RESET" "$RED" "$FAILED" "$RESET" "$WAITING" "$((TOTAL-DONE))"; }
step(){ CURRENT=$1; NAMES[$DONE]=$CURRENT; LAST_ERROR=''; section "단계 $(printf '%02d' "$((DONE+1))") / $TOTAL  |  $CURRENT"; printf '%s  [진행 중]%s %s\n' "$BLUE" "$RESET" "$CURRENT"; }
pass(){ STATES[$DONE]=PASS; DETAILS[$DONE]=${1:-작업 완료}; DONE=$((DONE+1)); PASSES=$((PASSES+1)); printf '%s  [완료]%s %s\n' "$GREEN" "$RESET" "$CURRENT"; bar; }
waiting(){ STATES[$DONE]=WAITING; DETAILS[$DONE]=${1:-장비 검증 대기}; DONE=$((DONE+1)); WAITING=$((WAITING+1)); printf "%s  [대기]%s %s | %s\n" "$AMBER" "$RESET" "$CURRENT" "${1:-장비 검증 대기}"; bar; }
fail(){ STATES[$DONE]=FAIL; DETAILS[$DONE]=${LAST_ERROR:-E999}; NAMES[$DONE]=$CURRENT; FAILED=$((FAILED+1)); DONE=$((DONE+1)); printf '%s  [실패 %s]%s %s\n' "$RED" "${LAST_ERROR%%:*}" "$RESET" "$CURRENT"; bar; }
report(){ local i state color name detail label; section '최종 검증 현황'; printf '  순번  '; pad '검증 항목' 42; printf '  결과\n'; rule
 for ((i=0;i<TOTAL;i++)); do
  name=${NAMES[i]:-${PLAN[i]:-미도달 단계}}; state=${STATES[i]:-SKIP}; detail=${DETAILS[i]:-선행 작업 중단으로 미수행}; color=$DIM; label=건너뜀
  case $state in PASS) color=$GREEN; label=완료;; FAIL) color=$RED; label=실패;; WAITING) color=$AMBER; label=대기;; WARNING) color=$AMBER; label=주의;; esac
  printf '  %02d    ' "$((i+1))"; pad "$name" 42; printf '  %s%s%s\n' "$color" "$label" "$RESET"
  printf '        %s└ %s%s\n' "$DIM" "$detail" "$RESET"
 done
 rule; bar
 printf '  주의 %02d | 건너뜀 %02d\n' "$WARNINGS" "$((TOTAL-DONE))"
 printf '  로그: %s\n' "$LOG"
}
warning(){ STATES[$DONE]=WARNING; DETAILS[$DONE]=$1; WARNINGS=$((WARNINGS+1)); DONE=$((DONE+1)); printf '%s  [주의]%s %s | %s\n' "$AMBER" "$RESET" "$CURRENT" "$1"; bar; }
finish(){ local rc=${1:-$?}; trap - EXIT; if ((rc!=0 && rc!=130 && FAILED==0 && DONE<TOTAL)); then fail; fi; report; printf '  최종 결과: %s | 종료 코드: %s\n' "$(if ((rc==130)); then echo 취소; elif ((rc!=0 || FAILED)); then echo 실패; elif ((WAITING)); then echo 대기; elif ((DONE<TOTAL)); then echo 미완료; elif ((WARNINGS)); then echo 주의; else echo 완료; fi)" "$rc"; exit "$rc"; }
banner
trap finish EXIT
