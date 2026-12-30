#!/usr/bin/env bash
# VLAN 129 (10.0.128.10/24) 설정 — 단독 실행 가능(복사해서 어느 PC 에서든: bash vlan.sh)
#  · 유선 NIC 자동 감지: 온보드(eno/ens/enp/eth) · USB/USB-C/도크/Thunderbolt(enx) · usb0
#    Wi-Fi·WWAN·가상(docker·VPN)·VLAN 제외, 인터넷 기본 경로 NIC · SSH 접속 NIC 제외, 케이블 꽂힌 쪽 우선
#  · 데스크톱(NetworkManager) / 서버(networkd) 자동, netplan 없으면 ip 로 즉시 적용(재부팅 시 사라짐)
#  · 적용 전 /etc/netplan 백업, generate 실패 시 원복. 구 99-vlan.yaml(같은 VLAN) 정리
# 환경변수: IFACE=이름(직접 지정)  DRY=1(미리보기만)  VLAN_AUTO=1(확인 없이 — AD 시작 시 자동 설정)
set -eu
G=$'\033[32m' R=$'\033[31m' A=$'\033[33m' B=$'\033[1m' Z=$'\033[0m'
die(){ printf '%s  ✖ %s%s\n' "$R" "$1" "$Z"; exit 1; }
ask(){ printf '\n  %s%s%s\n  ❯ ' "$B" "$1" "$Z"; read -r "$2"; }
printf '\n  %sVLAN 129 설정%s\n\n' "$B" "$Z"

ssh_ip=${SSH_CONNECTION:+$(awk '{print $3}' <<<"$SSH_CONNECTION")}
pick(){ for n in /sys/class/net/*; do i=${n##*/}
  [[ -e $n/device && ! -e $n/wireless && ! -e $n/phy80211 && $(<"$n/type") == 1 && $i != ww* && $i != *.* ]] || continue
  ip -4 route show default dev "$i" | grep -q . && continue                              # 인터넷용 NIC 제외
  [[ -n $ssh_ip ]] && ip -4 -o addr show dev "$i" | grep -qF " $ssh_ip/" && continue     # SSH 접속 중인 NIC 제외
  echo "$(cat "$n/carrier" 2>/dev/null || echo 0) $i"; done | sort -rn | awk 'NR==1{print $2}'; }
IFACE=${IFACE:-$(pick)}
[[ -n $IFACE && -e /sys/class/net/$IFACE ]] || { ip -br link | sed 's/^/    /'; die '유선 LAN이 없습니다 — 케이블이나 USB(-C) LAN 어댑터를 꽂고 다시 실행하세요. (직접 지정: IFACE=이름, Wi-Fi는 VLAN 불가)'; }
ip -4 route show default dev "$IFACE" | grep -q . && die "$IFACE: 인터넷 기본 경로로 사용 중입니다 — 차량 전용 LAN을 꽂으세요."
VIF=$IFACE.129; ((${#VIF} > 15)) && VIF=vlan129                                          # 인터페이스 이름 15자 제한
printf '  인터페이스  %s → %s (10.0.128.10/24)\n  %s※ %s의 DHCP가 꺼집니다.%s\n' "$IFACE" "$VIF" "$A" "$IFACE" "$Z"

if command -v netplan >/dev/null; then
  systemctl is-active -q NetworkManager && RD=NetworkManager || RD=networkd               # 데스크톱=NM, 서버=networkd
  Y="network:
  version: 2
  renderer: $RD
  ethernets:
    $IFACE:
      dhcp4: no
  vlans:
    $VIF:
      id: 129
      link: $IFACE
      addresses: [10.0.128.10/24]
      routes:
        - {to: 10.0.0.0/16, scope: link, metric: 100}
        - {to: 10.42.0.0/16, scope: link, metric: 100}"
  [[ -n ${DRY:-} ]] && { echo "$Y"; exit 0; }
fi
[[ -n ${DRY:-} ]] && exit 0
if [[ -z ${VLAN_AUTO:-} ]]; then
  ask '적용할까요? [y/N]' a || exit 130
  [[ $a =~ ^[Yy]$ ]] || exit 130
fi
sudo -v || die 'sudo 인증에 실패했습니다.'

if [[ -n ${Y:-} ]]; then
  BK=/etc/netplan-backup-$(date +%Y%m%d_%H%M%S); sudo cp -a /etc/netplan "$BK"; echo "  백업: $BK"
  # 여기부터 어디서 실패해도(set -e 포함) 백업으로 되돌리고 다시 적용 — 네트워크 설정을 반쯤 바뀐 채로 두지 않는다
  rollback(){ printf '%s  ✖ 실패 — 백업으로 되돌립니다 (%s)%s\n' "$R" "$BK" "$Z"
    [[ -e $BK/99-vlan129.yaml ]] || sudo rm -f /etc/netplan/99-vlan129.yaml
    sudo cp -a "$BK"/. /etc/netplan/ && sudo netplan apply; }
  trap rollback EXIT
  for f in /etc/netplan/99-vlan.yaml /etc/netplan/*vlan129*.yaml; do                      # 구 · 다른 도구가 만든 같은 VLAN 설정과 충돌 방지 (백업에 남음)
    [[ -e $f && $f != /etc/netplan/99-vlan129.yaml ]] && { echo "  정리: $f"; sudo rm -f "$f"; }
  done
  printf '%s\n' "$Y" | sudo tee /etc/netplan/99-vlan129.yaml >/dev/null
  sudo chmod 600 /etc/netplan/99-vlan129.yaml
  sudo netplan generate || die '설정 오류 — 백업으로 되돌립니다. (변경 없음)'
  sudo netplan apply || die "netplan apply에 실패했습니다 — 백업으로 되돌립니다: $BK"
  trap - EXIT
else                                                                                       # netplan 없는 배포판
  sudo ip link add link "$IFACE" name "$VIF" type vlan id 129 2>/dev/null || true
  sudo ip addr replace 10.0.128.10/24 dev "$VIF"; sudo ip link set "$IFACE" up; sudo ip link set "$VIF" up
  sudo ip route replace 10.0.0.0/16 dev "$VIF" metric 100; sudo ip route replace 10.42.0.0/16 dev "$VIF" metric 100
fi
sleep 2
ip -br addr show "$VIF" | sed 's/^/  /'
ip route get 10.0.11.0 | head -1 | sed 's/^/  /'
printf '%s  ✔ VLAN 129 완료%s\n' "$G" "$Z"
