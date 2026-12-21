#!/usr/bin/env bash
# 버전 폴더 탐색 자가검증: 최신 버전 자동 선택 · 저장된 버전 우선 · AD/CWC flash_tool 혼동 없음
set -eu
X="$(cd "$(dirname "$0")/.." && pwd)/xp2console"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export XP2_LOCK_DIR=$T   # 실제 업데이트가 쥔 장비 잠금과 겹치지 않게
for v in 0.7.1.1 0.10.0.2; do
 for p in AD/ext.v$v-003/flash_image-ext/flash_tool CWC/mini.v$v-002/flash_image-mini/flash_full_image.sh CWC/mini.v$v-002/flash_image-mini/flash_sa525m-nand-image-bsp/flash_nand_only_linux.sh IVI/gen4.v$v-001/image/ff_all.sh; do
  d="$v Version"; [[ $v == 0.10.0.2 ]] && d="${v}_Version"   # '<버전>_Version' 폴더도 같은 버전으로
  mkdir -p "$T/$d/${p%/*}"; install -m755 /dev/null "$T/$d/$p"; done
done
export AP_BASE=$T XDG_CONFIG_HOME=$T/cfg
out=$("$X" status)
grep -q 'SW 0.10.0.2' <<<"$out" || { echo "FAIL 최신 버전"; exit 1; }
grep -q 'AD/ext.v0.10.0.2-003' <<<"$out" && grep -q 'CWC/mini.v0.10.0.2-002' <<<"$out" || { echo "FAIL 실행파일"; exit 1; }
# 장비 메뉴(CWC): 2 Version Change → 1번(0.7.1.1) → 1 Start가 그 버전 파일을 잡고, n 으로 실행 안 함
vc=$(printf '2\n1\n1\nn\n' | BI_INLINE=1 "$X" cwc 2>&1) && { echo "FAIL Stop 은 exit 130"; exit 1; } || [[ $? == 130 ]]   # AD 는 VLAN 확인이 먼저라 CWC 로 검증
grep -q 'CWC/mini.v0.7.1.1-002/flash_image-mini/flash_full_image.sh' <<<"$vc" || { echo "FAIL 버전 변경"; exit 1; }
# Version Change → Path(3번 = 버전 2개 다음) → 2번 패키지(0.10.0.2) → Start → n
pc=$(printf '2\n3\n2\n1\nn\n' | BI_INLINE=1 "$X" cwc 2>&1) && { echo "FAIL Stop 은 exit 130"; exit 1; } || [[ $? == 130 ]]
grep -q 'CWC/mini.v0.10.0.2-002/flash_image-mini/flash_full_image.sh' <<<"$pc" || { echo "FAIL Path 선택"; exit 1; }
# T32: 대상별 이미지 매핑 · 실패 경로는 END (ENDDO 면 중첩 DO 에서 계속 진행됨)
M="$T/mcu/0.10.0.2Version"; mkdir -p "$M"
for f in GCS_K324_M7_RH_slotA.elf GCS_K324_M7_RR_slotA.elf GrayVIP_IVT_GCS_N01RH_Blob.bin GrayVIP_IVT_XVC_N01_Blob.bin mcu-cwc-S32k358_slotA.elf \
         GrayVIP_IVT_GCS_A01LH_Blob.bin; do : >"$M/$f"; done   # A01LH: 가이드 표기(GrayVIP_IVT_GCS_A01RR_Blob.bin) 이름도 찾는지
B="$T/t32/bin/pc_linux64"; mkdir -p "$B" "$T/t32/cmm/XP2_cmm/ivt/deploy" "$T/t32/cmm/XP2_cmm/Gcs"
install -m755 /dev/null "$B/t32marm"; install -m755 /dev/null "$B/t32marm64"
: >"$T/t32/cmm/XP2_cmm/Gcs/s32k3.cmm"; : >"$T/t32/cmm/s32k358_test.cmm"; : >"$T/t32/cmm/XP2_cmm/ivt/deploy/Write_IVT_Blob.cmm"
t32=$(bash -c 'source "$1/lib/theme.sh"; newest(){ local d=$1; shift; find "$d" -type f "$@" | sort -V | tail -1; }; err(){ :; }
 T32_BIN=$3 MCU_BASE=$2; source "$1/lib/t32.sh"; MCU_ROOT="$2/0.10.0.2Version"
 t32_plan RH; t32_plan XVC; t32_plan CWC; t32_plan LH; t32_ready RR && echo RR-ready; t32_ready LH || echo LH-missing; t32_cmm gcs /i.elf /l.log 3' _ "${X%/*}" "$T/mcu" "$B")
# GCS K = 가이드의 s32k3.cmm (ReProgram.ALL → /DIFF 검증)
for want in 'ivt.*N01RH_Blob' 'gcs.*_RH_slotA.elf' 'ivt.*XVC_N01_Blob' 'cwc.*mcu-cwc-S32k358_slotA.elf' 'ivt.*A01LH_Blob' 'LH-missing' '\[Step 3\]' \
            'DO ".*/XP2_cmm/Gcs/s32k3.cmm" PREPAREONLY' 'FLASH.ReProgram.ALL' 'Data.LOAD.auto "/i.elf" /DIFF' '\[CMD\] Data.LOAD.auto /i.elf /MACRO' \
            'SYStem.DETECT.CPU' '^WinCLEAR$' 'S32K358",0)!=-1' '^xp2_wrongcpu:' 'XP2_DONE WRONG'; do
 grep -q "$want" <<<"$t32" || { echo "FAIL t32: $want"; exit 1; }; done
grep -q RR-ready <<<"$t32" && { echo "FAIL t32: RR blob 없는데 ready"; exit 1; }
[[ $(grep -A4 '^xp2_end:' <<<"$t32" | tail -1) == END ]] || { echo "FAIL t32: 실패 경로 END"; exit 1; }
# MCU 메뉴(가이드 순서 XVC·RH·CWC): Start → 2 RH → 1 K → 확인 화면(K · RH slotA) → n(Stop). 가짜 TRACE32 트리로 실제 장비/PowerView 안 건드림
export T32_BIN=$B MCU_BASE=$T/mcu DISPLAY=${DISPLAY:-:0}
mc=$(printf '1\n2\n1\nn\n3\n' | "$X" mcu 2>&1) || { echo "FAIL mcu: Stop 후 Exit 는 0"; exit 1; }
grep -qE 'RH +K +.*GCS_K324_M7_RH_slotA.elf' <<<"$mc" || { echo "FAIL mcu: RH K 선택"; exit 1; }
grep -q 'LH — 이미지 없음' <<<"$mc" || { echo "FAIL mcu: 없는 대상 표시"; exit 1; }
"$X" mcu ZZ:ivt >/dev/null 2>&1 && { echo "FAIL mcu: 없는 대상은 실패"; exit 1; }
"$X" status-kv | grep -q '^MCU' || { echo "FAIL mcu: 상태 키"; exit 1; }
"$X" status-kv | grep -qP '^NET\t(ok|warn|bad)\t' || { echo "FAIL status: NET 키"; exit 1; }
# All = 가이드 순서 (XVC → RH K → RH N → CWC), 단계마다 JTAG 연결 안내
al=$(printf '1\n4\nn\n3\n' | "$X" mcu 2>&1)
[[ $(grep -oE '^  (XVC|RH|CWC) +(N|K|CWC) ' <<<"$al" | tr -s ' ' | tr '\n' '|') == ' XVC N | RH K | RH N | CWC CWC |' ]] || { echo "FAIL mcu: All 순서"; exit 1; }
# gzip shim: pigz 정상 · pigz 실패 시 파일이면 gzip 으로 재시도 · 표준입력이면 실패 코드 전달
SH="${X%/*}/lib/shim"; mkdir -p "$T/zb"; printf '#!/bin/sh\nexit 3\n' >"$T/zb/pigz"; chmod +x "$T/zb/pigz"
head -c 100000 /dev/urandom >"$T/z1"; cp "$T/z1" "$T/z2"
PATH="$SH:$PATH" gzip -f "$T/z1" && gzip -t "$T/z1.gz" || { echo "FAIL shim: pigz"; exit 1; }
PATH="$SH:$T/zb:$PATH" gzip -f "$T/z2" 2>/dev/null && gzip -t "$T/z2.gz" || { echo "FAIL shim: gzip 재시도"; exit 1; }
rc=0; echo x | PATH="$SH:$T/zb:$PATH" gzip -c >/dev/null 2>&1 || rc=$?; [[ $rc == 3 ]] || { echo "FAIL shim: stdin 실패 코드"; exit 1; }
echo "selftest OK"
