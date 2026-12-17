#!/usr/bin/env bash
# PING XP2 — XP2_connection_test.sh 개선판: 고정 순서 · 병렬 · 경로(VLAN) 진단
set -u
source "$(dirname "$(readlink -f "$0")")/../lib/theme.sh"

TARGETS=(
 'AD(main)  10.0.11.0'  'AD(sub)   10.0.12.0'  'VC        10.0.5.0'
 'CWC       10.0.0.61'  'IVI(PVM)  10.0.13.0'  'IVI(GVM)  10.0.14.0'
 'GCS_LH    10.42.31.4' 'GCS_RH    10.42.38.4' 'GCS_RR    10.42.72.4'
)
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

# 2회 중 1회만 응답해도 OK (한 패킷 유실로 '실패' 뜨던 문제)
for i in "${!TARGETS[@]}"; do
 read -r _ ip <<<"${TARGETS[i]}"
 ( out=$(ping -n -c 2 -i 0.3 -W 1 "$ip" 2>/dev/null) && grep -oE 'time=[0-9.]+' <<<"$out" | tail -1 | cut -d= -f2 > "$tmp/$i" ) &
done
wait

heading 'PING XP2'
printf '  %-10s %-13s %-8s %s\n' 'Target' 'IP' 'Result' 'Route'
rule
fail=0
for i in "${!TARGETS[@]}"; do
 read -r name ip <<<"${TARGETS[i]}"
 dev=$(ip -o route get "$ip" 2>/dev/null | grep -oE 'dev [^ ]+' | cut -d' ' -f2)
 if [[ -s $tmp/$i ]]; then
  printf '  %-10s %-13s %sOK%s %6sms  %s\n' "$name" "$ip" "$GREEN" "$RESET" "$(cat "$tmp/$i")" "${dev:--}"
 else
  printf '  %-10s %-13s %sFAIL%s      %s\n' "$name" "$ip" "$RED" "$RESET" "${dev:-경로 없음}"; fail=$((fail+1))
 fi
done
rule
if ((fail == 0)); then printf '%s  ✔ 9/9 연결 OK%s\n' "$GREEN" "$RESET"; exit 0; fi
printf '%s  ✖ %d/%d 응답 없음%s\n' "$RED" "$fail" "${#TARGETS[@]}" "$RESET"
# 전부 실패면 대개 차량 쪽이 아니라 PC 네트워크 문제 — 원인 힌트
dev=$(ip -o route get 10.0.11.0 2>/dev/null | grep -oE 'dev [^ ]+' | cut -d' ' -f2)
if ((fail == ${#TARGETS[@]})); then
 case $dev in
  *.129|vlan129) echo '  → VLAN은 있습니다. 케이블 · 차량 전원(IG) · 스위치를 확인하세요.';;
  CloudflareWARP) echo '  → 차량 대역이 Cloudflare WARP 터널로 나갑니다. WARP 분할 터널에서 10.0.0.0/8 · 10.42.0.0/16을 제외하세요.';;
  *) echo "  → 10.0.x 경로가 VLAN이 아닙니다(${dev:-없음}). 메인 메뉴 7 VLAN 129에서 설정하세요.";;
 esac
fi
exit 1
