#!/usr/bin/env bash
# 버전 폴더 탐색 자가검증: 최신 버전 자동 선택 · 저장된 버전 우선 · AD/CWC flash_tool 혼동 없음
set -eu
X="$(cd "$(dirname "$0")/.." && pwd)/xp2console"
T=$(mktemp -d); trap 'rm -rf "$T" "$T-sail"' EXIT
export XP2_LOCK_DIR=$T   # 실제 업데이트가 쥔 장비 잠금과 겹치지 않게
for v in 0.7.1.1 0.10.0.2; do
 for p in AD/ext.v$v-003/flash_image-ext/flash_tool CWC/mini.v$v-002/flash_image-mini/flash_full_image.sh CWC/mini.v$v-002/flash_image-mini/flash_sa525m-nand-image-bsp/flash_nand_only_linux.sh IVI/gen4.v$v-001/image/ff_all.sh; do
  d="$v Version"; [[ $v == 0.10.0.2 ]] && d="${v}_Version"   # '<버전>_Version' 폴더도 같은 버전으로
  mkdir -p "$T/$d/${p%/*}"; install -m755 /dev/null "$T/$d/$p"; done
done
export AP_BASE=$T XP2_ROOTS=$T XDG_CONFIG_HOME=$T/cfg   # 실제 PC 의 패키지는 섞지 않게
out=$("$X" status)
grep -q 'SW 0.10.0.2' <<<"$out" || { echo "FAIL 최신 버전"; exit 1; }
grep -q 'AD/ext.v0.10.0.2-003' <<<"$out" && grep -q 'CWC/mini.v0.10.0.2-002' <<<"$out" || { echo "FAIL 실행파일"; exit 1; }
# 장비 메뉴(CWC): 2 Version Change → 1번(0.7.1.1) → 1 Start가 그 버전 파일을 잡고, n 으로 실행 안 함
vc=$(printf '2\n1\n1\nn\n' | BI_INLINE=1 "$X" cwc 2>&1) && { echo "FAIL Stop 은 exit 130"; exit 1; } || [[ $? == 130 ]]   # AD 는 VLAN 확인이 먼저라 CWC 로 검증
grep -q 'CWC/mini.v0.7.1.1-002/flash_image-mini/flash_full_image.sh' <<<"$vc" || { echo "FAIL 버전 변경"; exit 1; }
# Version Change → Path(3번 = 버전 2개 다음) → 2번 패키지(0.10.0.2) → Start → n
pc=$(printf '2\n3\n2\n1\nn\n' | BI_INLINE=1 "$X" cwc 2>&1) && { echo "FAIL Stop 은 exit 130"; exit 1; } || [[ $? == 130 ]]
grep -q 'CWC/mini.v0.10.0.2-002/flash_image-mini/flash_full_image.sh' <<<"$pc" || { echo "FAIL Path 선택"; exit 1; }
# CWC_MODE=2: 방식 메뉴 없이 SSH emmc 로 바로 → 확인에서 n
sc=$(printf '1\nn\n' | CWC_MODE=2 BI_INLINE=1 "$X" cwc 2>&1) && { echo "FAIL Stop 은 exit 130"; exit 1; } || [[ $? == 130 ]]
grep -q 'SSH 연결 확인 → emmc' <<<"$sc" && ! grep -q '업데이트 방식' <<<"$sc" || { echo "FAIL CWC 자동 SSH"; exit 1; }
# Nav: PC 에서 apk 찾기 (최근 파일 먼저) → 선택 → 확인에서 n (가짜 adb · 가짜 HOME — 실제 설치 없음)
mkdir -p "$T/h/Downloads" "$T/h/Documents/nav" "$T/ab"; printf '#!/bin/sh\nexit 0\n' >"$T/ab/adb"; chmod +x "$T/ab/adb"
: >"$T/h/Downloads/navi42-old.apk"; touch -d '1 day ago' "$T/h/Downloads/navi42-old.apk"; : >"$T/h/Documents/nav/navi42-new.apk"
nv=$(printf '1\nn\n' | HOME=$T/h PATH=$T/ab:$PATH "$X" nav 2>&1) && { echo "FAIL nav: n 은 exit 130"; exit 1; } || [[ $? == 130 ]]
grep -q '1.*navi42-new.apk' <<<"$nv" && grep -q "파일  $T/h/Documents/nav/navi42-new.apk" <<<"$nv" || { echo "FAIL nav: apk 선택"; exit 1; }
nv=$(HOME=$T/h NAV_APK='none*.apk' PATH=$T/ab:$PATH "$X" nav 2>&1) && { echo "FAIL nav: apk 없으면 실패"; exit 1; }
grep -q 'apk를 찾지 못했습니다' <<<"$nv" || { echo "FAIL nav: 없음 안내"; exit 1; }
# packages/NAV 에 넣은 apk 도 찾는다 (저장소의 '업데이트 파일 넣는 곳')
mkdir -p "$T/pk/NAV"; : >"$T/pk/NAV/navi42-pkg.apk"
nv=$(printf '1\nn\n' | HOME=$T/h XP2_PKG_DIR=$T/pk PATH=$T/ab:$PATH "$X" nav 2>&1) || true
grep -q 'navi42-pkg.apk' <<<"$nv" || { echo "FAIL nav: packages 폴더"; exit 1; }
# CWC nand 성공 판정: 종료 코드가 아니라 fh_loader 로그 (실제 실패 로그 2026-12-22 11:35 기준)
eval "$(sed -n '/^nand_ok()/,/; }$/p' "$X")"
printf 'fh_loader a\n# fh_loader 주석\nfh_loader b\n' >"$T/nand.sh"   # fh_loader 2단계
printf '{All Finished Successfully}\n' >"$T/n0"; nand_ok "$T/n0" "$T/nand.sh" && { echo "FAIL nand: 2단계 중 1개만 성공인데 통과"; exit 1; }
printf '{All Finished Successfully}\n{All Finished Successfully}\n' >"$T/n0"; nand_ok "$T/n0" "$T/nand.sh" || { echo "FAIL nand: 모든 단계 성공"; exit 1; }
printf '{All Finished Successfully}\n' >"$T/n1"; nand_ok "$T/n1" || { echo "FAIL nand: 성공"; exit 1; }
printf 'ERROR: function: sahara_main:1269 Sahara protocol error\n{ERROR: WritePort:5619 Could not write\nPress any key to exit\n' >"$T/n2"; nand_ok "$T/n2" && { echo "FAIL nand: Sahara 실패"; exit 1; }
printf '{All Finished Successfully}\n{ERROR: WritePort:5619 Could not write\n' >"$T/n3"; nand_ok "$T/n3" && { echo "FAIL nand: 중간 실패"; exit 1; }
: >"$T/n4"; nand_ok "$T/n4" && { echo "FAIL nand: 빈 로그"; exit 1; }
# EDL 구분: CWC(CID:0443) · IVI(그 외) — 둘 다 05c6:9008 (CWC nand 가 IVI 를 잡거나 PCAT 이 CWC 를 잡으면 안 된다)
eval "$(grep -E '^(CWC_EDL_CID=|cwc_edl\(\)|ivi_edl\(\))' "$X")"
edl_devs(){ printf '4-1\tQUSB_BULK_CID:0443_SN:BC05CC6E\n'; }; cwc_edl && ! ivi_edl || { echo "FAIL edl: CWC 만"; exit 1; }
edl_devs(){ printf '3-2\tQUSB_BULK_CID:0461_SN:12345678\n'; }; ivi_edl && ! cwc_edl || { echo "FAIL edl: IVI 만"; exit 1; }
edl_devs(){ :; }; ! ivi_edl && ! cwc_edl || { echo "FAIL edl: 없음"; exit 1; }
unset -f edl_devs
# IVI 복구(PCAT): 범위 1(UFS만) → 파일 역할 표시 → 확인에서 n (실제 qdl · EDL 없음). AD 의 PCAT_BIN_DIR 은 후보가 아니다
for s in 0_UFS_PROVISIONING_if_necessary 1_CDT_FUSING_BIN 2_SPINOR_SAIL_NOR 3_UFS_FUSING_BIN; do mkdir -p "$T/h/Documents/ivi/pcat/$s"; : >"$T/h/Documents/ivi/pcat/$s/prog_firehose_ddr.elf"; done
mkdir -p "$T/h/Documents/x/AD/PCAT_BIN_DIR/3_UFS_FUSING_BIN"; : >"$T/h/Documents/x/AD/PCAT_BIN_DIR/3_UFS_FUSING_BIN/prog_firehose_ddr.elf"
pc=$(printf '1\nn\n' | HOME=$T/h "$X" pcat 2>&1) && { echo "FAIL pcat: n 은 exit 130"; exit 1; } || [[ $? == 130 ]]
grep -q "UFS   $T/h/Documents/ivi/pcat/3_UFS_FUSING_BIN" <<<"$pc" && grep -q "SAIL  $T/h/Documents/ivi/pcat/2_SPINOR_SAIL_NOR" <<<"$pc" \
 && ! grep -q 'PCAT 선택' <<<"$pc" && ! grep -q 'EDL 모드 전환' <<<"$pc" || { echo "FAIL pcat: 역할 표시 · AD 제외 · 확인 전 진행"; printf '%s\n' "$pc" | tail -12; exit 1; }
# 폴더 이름이 달라도 파일 내용으로: SAIL_ 라벨 → sail · provision xml → prov · 나머지 rawprogram → ufs
eval "$(sed -n '/^pcat_role()/,/^}/p' "$X")"
mkdir -p "$T/r/a" "$T/r/b" "$T/r/c"; echo '<program label="SAIL_DLP" filename="x"/>' >"$T/r/a/rawprogram0.xml"; : >"$T/r/b/provision_default.xml"
echo '<program label="xbl_a" filename="x"/>' >"$T/r/c/rawprogram0.xml"; echo '<program label="SAIL_HYP"/>' >"$T/r/c/rawprogram9.xml"
[[ $(pcat_role "$T/r/a") == sail && $(pcat_role "$T/r/b") == prov && $(pcat_role "$T/r/c") == ufs ]] || { echo "FAIL pcat: 내용으로 역할"; exit 1; }
# 전체(2)는 Provisioning · CDT · SAIL 이 다 있어야 시작
mv "$T/h/Documents/ivi/pcat/2_SPINOR_SAIL_NOR" "$T-sail"   # 스캔 범위(XP2_ROOTS=$T) 밖으로
pc=$(printf '2\n' | HOME=$T/h "$X" pcat 2>&1) && { echo "FAIL pcat: SAIL 없으면 전체는 실패"; exit 1; }
grep -q '전체 복구에 필요한 SAIL' <<<"$pc" || { echo "FAIL pcat: 전체 누락 안내"; exit 1; }
# T32: 대상별 이미지 매핑 · 실패 경로는 END (ENDDO 면 중첩 DO 에서 계속 진행됨)
M="$T/mcu/0.10.0.2Version"; mkdir -p "$M"
for f in GCS_K324_M7_RH_slotA.elf GCS_K324_M7_RR_slotA.elf GrayVIP_IVT_GCS_N01RH_Blob.bin GrayVIP_IVT_XVC_N01_Blob.bin mcu-cwc-S32k358_slotA.elf \
         GrayVIP_IVT_GCS_A01LH_Blob.bin; do : >"$M/$f"; done   # A01LH: 가이드 표기(GrayVIP_IVT_GCS_A01RR_Blob.bin) 이름도 찾는지
B="$T/t32/bin/pc_linux64"; mkdir -p "$B" "$T/t32/cmm/XP2_cmm/ivt/deploy" "$T/t32/cmm/XP2_cmm/Gcs"
install -m755 /dev/null "$B/t32marm"   # 새 TRACE32 는 t32marm 만 있음
: >"$T/t32/cmm/XP2_cmm/Gcs/s32k3.cmm"; : >"$T/t32/cmm/s32k358_test.cmm"; : >"$T/t32/cmm/XP2_cmm/ivt/deploy/Write_IVT_Blob.cmm"
t32=$(bash -c 'source "$1/lib/theme.sh"; newest(){ local d=$1; shift; find "$d" -type f "$@" | sort -V | tail -1; }; err(){ :; }
 T32_BIN=$3 MCU_BASE=$2; source "$1/lib/t32.sh"; MCU_ROOT="$2/0.10.0.2Version"
 t32_plan XVC; t32_plan CWC; t32_plan RH | grep -q . && echo RH-planned; t32_cmm cwc /i.elf /l.log 3' _ "${X%/*}" "$T/mcu" "$B")
# CWC = 가이드의 s32k358_test.cmm (쓴 뒤 /DIFF 검증) · GCS RH · RR · LH 는 업데이트에서 뺐다
for want in 'ivt.*XVC_N01_Blob' 'cwc.*mcu-cwc-S32k358_slotA.elf' '\[Step 3\]' \
            'DO ".*/s32k358_test.cmm" PREPAREONLY' 'Data.LOAD.auto "/i.elf" /DIFF' '^xp2_verify:' '^WinCLEAR$'; do
 grep -q "$want" <<<"$t32" || { echo "FAIL t32: $want"; exit 1; }; done
grep -q RH-planned <<<"$t32" && { echo "FAIL t32: GCS RH 가 아직 업데이트 대상"; exit 1; }
grep -q 'DETECT' <<<"$t32" && { echo "FAIL t32: 연결 전 CPU DETECT (가이드 스크립트가 멈춤)"; exit 1; }
[[ $(grep -A4 '^xp2_end:' <<<"$t32" | tail -1) == END ]] || { echo "FAIL t32: 실패 경로 END"; exit 1; }
# MCU 메뉴(XVC · CWC): Start → 2 CWC → 확인 화면(CWC slotA) → n(Stop). 가짜 TRACE32 트리로 실제 장비/PowerView 안 건드림
export T32_BIN=$B MCU_BASE=$T/mcu DISPLAY=${DISPLAY:-:0}
mc=$(printf '1\n2\nn\n3\n' | "$X" mcu 2>&1) || { echo "FAIL mcu: Stop 후 Exit 는 0"; exit 1; }
grep -qE 'CWC +CWC +.*mcu-cwc-S32k358_slotA.elf' <<<"$mc" || { echo "FAIL mcu: CWC 선택"; exit 1; }
grep -qE '^ *[0-9] +(RH|RR|LH)' <<<"$mc" && { echo "FAIL mcu: GCS 가 메뉴에 남음"; exit 1; }
"$X" mcu ZZ:ivt >/dev/null 2>&1 && { echo "FAIL mcu: 없는 대상은 실패"; exit 1; }
"$X" status-kv | grep -q '^MCU' || { echo "FAIL mcu: 상태 키"; exit 1; }
"$X" status-kv | grep -qP '^NET\t(ok|warn|bad)\t' || { echo "FAIL status: NET 키"; exit 1; }
"$X" status-kv | grep -qP '^SDV\t(ok|bad)\t' || { echo "FAIL status: SDV 키"; exit 1; }
# T32 미연결: 커널 로그에서 마지막 인식 시각 · 포트 (디버거가 꽂혀 있으면 건너뜀)
mkdir -p "$T/jb"; printf '#!/bin/sh\necho "Dec 21 19:46:18 pc kernel: usb 4-2: New USB device found, idVendor=0897, idProduct=0005"\n' >"$T/jb/journalctl"; chmod +x "$T/jb/journalctl"
mk=$(PATH=$T/jb:$PATH "$X" status-kv | grep '^MCU')
[[ $mk != MCU$'\t'bad* ]] || grep -q '마지막 인식 19:46 · 포트 4-2' <<<"$mk" || { echo "FAIL t32: 마지막 인식"; exit 1; }
# All = 가이드 순서 (XVC → CWC)
al=$(printf '1\n3\nn\n3\n' | "$X" mcu 2>&1)
[[ $(grep -oE '^  (XVC|CWC) +(N|CWC) ' <<<"$al" | tr -s ' ' | tr '\n' '|') == ' XVC N | CWC CWC |' ]] || { echo "FAIL mcu: All 순서"; exit 1; }
# gzip shim: pigz 정상 · pigz 실패 시 파일이면 gzip 으로 재시도 · 표준입력이면 실패 코드 전달
SH="${X%/*}/lib/shim"; mkdir -p "$T/zb"; printf '#!/bin/sh\nexit 3\n' >"$T/zb/pigz"; chmod +x "$T/zb/pigz"
head -c 100000 /dev/urandom >"$T/z1"; cp "$T/z1" "$T/z2"
PATH="$SH:$PATH" gzip -f "$T/z1" && gzip -t "$T/z1.gz" || { echo "FAIL shim: pigz"; exit 1; }
PATH="$SH:$T/zb:$PATH" gzip -f "$T/z2" 2>/dev/null && gzip -t "$T/z2.gz" || { echo "FAIL shim: gzip 재시도"; exit 1; }
rc=0; echo x | PATH="$SH:$T/zb:$PATH" gzip -c >/dev/null 2>&1 || rc=$?; [[ $rc == 3 ]] || { echo "FAIL shim: stdin 실패 코드"; exit 1; }
# 폴더 구조가 PC 마다 달라도: AD/IVI/CWC 폴더 · '<버전> Version' 없이 아무 데나 둔 패키지를 파일로 찾는다
Z=$T/other; for p in "다운로드/새 폴더/image-ext-sa8650-adas_flash_26X.v1.2.3-001/flash_image-ext/flash_tool" \
  "work/pkg/image-mini-sa525m_flash_26X.v1.2.3-rc4-002/flash_image-mini/flash_full_image.sh" \
  "work/pkg/image-mini-sa525m_flash_26X.v1.2.3-rc4-002/flash_image-mini/flash_tool" \
  "usb/gen4_gvm_26X.v1.2.3-001/image/ff_all.sh" "mcu files/MCU 1.2.3/GrayVIP_IVT_XVC_N01_Blob.bin"; do
 mkdir -p "$Z/${p%/*}"; install -m755 /dev/null "$Z/$p"; done
cg=$(XP2_ROOTS=$Z "$X" catalog)
for want in $'^AD\t1.2.3\t.*새 폴더' $'^CWC\t1.2.3-rc4\t' $'^IVI\t1.2.3\t.*usb/' $'^MCU\t1.2.3\t.*MCU 1.2.3$'; do
 grep -qP "$want" <<<"$cg" || { echo "FAIL catalog: $want"; echo "$cg"; exit 1; }; done
[[ $(grep -c '^AD' <<<"$cg") == 1 ]] || { echo "FAIL catalog: CWC 의 flash_tool 을 AD 로 봄"; exit 1; }
# 이름 · 폴더로 알 수 없는 패키지(버전 폴더 아래 a · b): 안에 든 파일로 AD · CWC 구분
Y=$T/plain; for p in "2.0.0 Version/a/flash_tool" "2.0.0 Version/a/flash_full_image.sh" "2.0.0 Version/a/PCAT_BIN_DIR/x" \
  "2.0.0 Version/b/flash_tool" "2.0.0 Version/b/flash_full_image.sh" "2.0.0 Version/b/flash_nand-bsp/flash_nand_only_linux.sh" \
  "2.0.0 Version/c/ff_all.sh"; do mkdir -p "$Y/${p%/*}"; install -m755 /dev/null "$Y/$p"; done
cg=$(XP2_ROOTS=$Y "$X" catalog)
for want in $'^AD\t2.0.0\t.*/a/flash_tool$' $'^CWC\t2.0.0\t.*/b/flash_full_image.sh$' $'^IVI\t2.0.0\t.*/c/ff_all.sh$'; do
 grep -qP "$want" <<<"$cg" || { echo "FAIL catalog 내용 구분: $want"; echo "$cg"; exit 1; }; done
[[ $(wc -l <<<"$cg") == 3 ]] || { echo "FAIL catalog 내용 구분: 중복"; echo "$cg"; exit 1; }
XP2_ROOTS=$Z VER=1.2.3-rc4 "$X" status | grep -q 'image-mini-sa525m_flash_26X.v1.2.3-rc4-002' || { echo "FAIL catalog: 버전 선택"; exit 1; }
# organize: 흩어진 패키지를 packages/<장비>/<버전>/ 으로 옮김 (미리보기는 안 옮김 · 다시 돌리면 할 일 없음)
P=$T/pk2; mkdir -p "$P" "$T/h2"
og=$(HOME=$T/h2 XP2_ROOTS="$Y $P" XP2_PKG_DIR=$P "$X" organize -n)
[[ -e "$Y/2.0.0 Version/a/flash_tool" ]] && grep -q '미리보기' <<<"$og" || { echo "FAIL organize: 미리보기"; exit 1; }
HOME=$T/h2 XP2_ROOTS="$Y $P" XP2_PKG_DIR=$P "$X" organize >/dev/null
[[ -x $P/AD/2.0.0/a/flash_tool && -x $P/CWC/2.0.0/b/flash_full_image.sh && -f $P/IVI/2.0.0/c/ff_all.sh && ! -e "$Y/2.0.0 Version" ]] || { echo "FAIL organize: 이동"; find "$P" "$Y"; exit 1; }
HOME=$T/h2 XP2_ROOTS="$Y $P" XP2_PKG_DIR=$P "$X" organize | grep -q '이미 정리됨' || { echo "FAIL organize: 두 번째는 할 일 없음"; exit 1; }
# prepare (앱 시작 화면): 넣는 곳 폴더 자동 생성 → 같은 디스크 패키지 정리 → 검수
Q=$T/pk3; mkdir -p "$T/s3/0.9.0 Version/a/PCAT_BIN_DIR" "$T/s3/0.9.0 Version/b"
install -m644 /dev/null "$T/s3/0.9.0 Version/a/flash_tool"; : >"$T/s3/0.9.0 Version/a/x.ext4"   # 정상 AD · 압축 풀며 실행 권한이 빠진 경우
install -m755 /dev/null "$T/s3/0.9.0 Version/b/ff_all.sh"                                       # 이미지 없는 IVI
pp=$(HOME=$T/h2 XP2_ROOTS="$T/s3 $Q" XP2_PKG_DIR=$Q "$X" prepare)
for d in AD IVI CWC MCU NAV PCAT; do [[ -d $Q/$d ]] || { echo "FAIL prepare: $d 폴더 생성"; exit 1; }; done
[[ -x $Q/AD/0.9.0/a/flash_tool && -f $Q/AD/0.9.0/README.md ]] || { echo "FAIL prepare: 정리 · 버전 폴더"; echo "$pp"; exit 1; }
grep -qP '^R\tok\tAD v0.9.0 · 정상' <<<"$pp" && grep -qP '^R\twarn\tIVI v0.9.0 · 이미지' <<<"$pp" && grep -qP '^P\t100\t' <<<"$pp" || { echo "FAIL prepare: 검수"; echo "$pp"; exit 1; }
# 버전 없는 폴더: 파일 안의 버전으로 (MCU 이미지 · IVI image.info) · MCU 는 이미지만 옮기고 섞인 다른 파일은 그대로
W=$T/raw; mkdir -p "$W/새 폴더 2026.12.01" "$W/ivi/image" "$T/pk5"
printf 'xx_26X_AB.v1.4.0-rc2\0yy' >"$W/새 폴더 2026.12.01/GrayVIP_IVT_XVC_N01_Blob.bin"; : >"$W/새 폴더 2026.12.01/메모.txt"
install -m755 /dev/null "$W/ivi/image/ff_all.sh"; printf 'Android ID: 26X_AB.v2.1.0\n' >"$W/ivi/image/image.info"; : >"$W/ivi/image/a.img"
cg=$(XP2_ROOTS=$W "$X" catalog)
grep -qP '^MCU\t1.4.0-rc2\t' <<<"$cg" && grep -qP '^IVI\t2.1.0\t' <<<"$cg" || { echo "FAIL catalog: 파일 안 버전"; echo "$cg"; exit 1; }
HOME=$T/h2 XP2_ROOTS="$W $T/pk5" XP2_PKG_DIR=$T/pk5 "$X" organize >/dev/null
[[ -f $T/pk5/MCU/1.4.0-rc2/GrayVIP_IVT_XVC_N01_Blob.bin && -f "$W/새 폴더 2026.12.01/메모.txt" && ! -e $T/pk5/MCU/1.4.0-rc2/메모.txt ]] || { echo "FAIL organize: MCU 이미지만"; find "$T/pk5" "$W"; exit 1; }
# T32: 설치 위치 · 스크립트 폴더가 PC 마다 달라도 (실행 파일 t32marm · XP2_cmm 폴더로)
V=$T/t32any; mkdir -p "$V/툴/Lauterbach 2024/bin/pc_linux64" "$V/받은 파일/XP2_cmm/Gcs"
install -m755 /dev/null "$V/툴/Lauterbach 2024/bin/pc_linux64/t32marm"; : >"$V/받은 파일/XP2_cmm/Gcs/s32k3.cmm"
cg=$(XP2_ROOTS=$V "$X" catalog)
grep -qP '^T32\t\t.*/Lauterbach 2024/bin/pc_linux64$' <<<"$cg" && grep -qP '^CMM\t\t.*/받은 파일/XP2_cmm$' <<<"$cg" || { echo "FAIL catalog: T32 위치"; echo "$cg"; exit 1; }
# 정리: PCAT 폴더 → PCAT/ · Nav → NAV/<버전>/ · MCU 이미지 → MCU/<버전>/ · T32 설치 폴더 안의 것은 그대로
O=$T/mix; K=$T/pk6; mkdir -p "$O/a/b/my pcat/1_CDT_FUSING_BIN" "$O/a/nav" "$O/a/T32/bin/pc_linux64" "$O/a/T32/demo/x" "$K"
: >"$O/a/b/my pcat/1_CDT_FUSING_BIN/prog_firehose_ddr.elf"; : >"$O/a/nav/navi42-real-release-9.1.0-rc2.apk"
install -m755 /dev/null "$O/a/T32/bin/pc_linux64/t32marm"; printf '_X_Y.v5.0.0' >"$O/a/T32/demo/x/GCS_K324_M7_RH_slotA.elf"
cg=$(XP2_ROOTS=$O "$X" catalog)
! grep -q '^MCU' <<<"$cg" && grep -q '^T32' <<<"$cg" || { echo "FAIL catalog: T32 폴더 안 이미지 제외"; echo "$cg"; exit 1; }
HOME=$T/h2 XP2_ROOTS="$O $K" XP2_PKG_DIR=$K "$X" organize >/dev/null
[[ -f "$K/PCAT/my pcat/1_CDT_FUSING_BIN/prog_firehose_ddr.elf" && -f $K/NAV/9.1.0-rc2/navi42-real-release-9.1.0-rc2.apk \
   && -f $O/a/T32/demo/x/GCS_K324_M7_RH_slotA.elf && -x $O/a/T32/bin/pc_linux64/t32marm ]] || { echo "FAIL organize: PCAT · Nav · T32 그대로"; find "$K" "$O"; exit 1; }
# 다른 디스크(USB 등): 원본은 두고 복사 · 임시 폴더가 남지 않음 (/dev/shm 이 다른 파일시스템일 때만)
U=/dev/shm/xp2test-$$
if mkdir -p "$U/0.8.0 Version/a/PCAT_BIN_DIR" 2>/dev/null && [[ $(stat -c %d "$U") != $(stat -c %d "$T") ]]; then
 install -m755 /dev/null "$U/0.8.0 Version/a/flash_tool"; R2=$T/pk4; mkdir -p "$R2"
 HOME=$T/h2 XP2_ROOTS="$U $R2" XP2_PKG_DIR=$R2 "$X" organize auto >/dev/null
 ok=0; [[ -x $R2/AD/0.8.0/a/flash_tool && -e "$U/0.8.0 Version/a/flash_tool" && -z $(find "$R2" -name '.xp2-copy-*') ]] && ok=1
 rm -r -- "$U"; ((ok)) || { echo "FAIL organize: 다른 디스크 복사"; find "$R2"; exit 1; }
fi
# AD: Main · Sub 둘 다 끝나야 완료 (flash_tool 은 한 번에 한 대상)
F=$T/adft; mkdir -p "$F"; printf '%s\n' '#!/bin/bash' 'n=$(($(cat cnt 2>/dev/null || echo 0)+1)); echo $n >cnt' \
 '[[ $n == 3 ]] && ip=10.0.12.0 || ip=10.0.11.0; echo "[x] [$ip]    [Step 5] All Flashing Complete." >flash_tool_$n.log' >"$F/flash_tool"; chmod +x "$F/flash_tool"
yes y | bash -c 'source <(sed -n "/^run_flash()/,/^}/p" "$1"); source "${1%/*}/lib/theme.sh"; heading(){ :; }; vtag(){ :; }; cmd(){ :; }; err(){ :; }; ensure_vlan(){ :; }; vlan_dev(){ :; }; cc_of(){ :; }; retry_ok(){ :; }
 XP2_UPDATE_CONFIRMED=1 run_flash AD "$2/flash_tool" x' _ "$X" "$F" >"$F/out" && [[ $(cat "$F/cnt") == 3 ]] || { echo "FAIL AD: Main · Sub 모두 끝나기 전에 완료"; exit 1; }
grep -q '\[AD NEXT\] 2' "$F/out" || { echo "FAIL AD: Main 뒤 Sub 자동 선택 표시"; exit 1; }
echo "selftest OK"
