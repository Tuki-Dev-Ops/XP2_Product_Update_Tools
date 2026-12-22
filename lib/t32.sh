# MCU 업데이트(TRACE32) — xp2console 에서 source 됨 (T32_BIN · VER · newest · err · ask 사용)
# 원본 .cmm 은 건드리지 않는다: 팝업(DIALOG.*) 단계만 생성 스크립트가 대신 수행하고, 연결/flash 선언은 원본을 PREPAREONLY 로 호출.
T32_ROOT="${T32_ROOT:-$(cd "$T32_BIN/../.." 2>/dev/null && pwd)}"
MCU_BASE="${MCU_BASE:-$HOME/Documents/MCU}"            # 그 아래 '<버전> Version' (AP 와 같은 버전)
T32_WORK="$HOME/.cache/xp2console/t32"
# 실행 파일: 수동 절차와 같이 bin/pc_linux64/t32marm64 (경고만 출력하고 t32marm 을 exec — 프로세스 이름은 t32marm)
T32_EXE=t32marm64; [[ -x $T32_BIN/$T32_EXE ]] || T32_EXE=t32marm
T32_TIMEOUT="${T32_TIMEOUT:-2400}"                      # 25MB IVT blob 을 JTAG 로 쓰는 시간 여유
# 가이드의 T32 스크립트 — 기본 위치에 없으면 TRACE32 폴더 아래 XP2_cmm 에서 찾는다
# 그래도 없으면 PC 스캔에서 찾은 XP2_cmm 폴더들 (TRACE32 와 따로 복사해 둔 PC)
t32_cmm_path(){
 [[ -f $T32_ROOT/cmm/$1 ]] && { echo "$T32_ROOT/cmm/$1"; return; }
 local r; r=$(find "$T32_ROOT" -type f -path "*XP2_cmm*" -name "${1##*/}" 2>/dev/null | sort | head -1)
 [[ -n $r ]] || r=$(dev_find CMM | while IFS= read -r d; do find "$d" -type f -name "${1##*/}" 2>/dev/null; done | sort | head -1)
 echo "$r"
}
GCS_CMM=$(t32_cmm_path XP2_cmm/Gcs/s32k3.cmm)            # GCS K (가이드: s32k3.cmm) — S32K3x4 · ReProgram.ALL + /DIFF 검증
CWC_CMM=$(t32_cmm_path s32k358_test.cmm)                  # CWC: s32k358_test.cmm (S32K358 · JTAG) — 0x400000–0xBFFFFF erase
IVT_CMM=$(t32_cmm_path XP2_cmm/ivt/deploy/Write_IVT_Blob.cmm)  # XVC · GCS N (가이드: GrayVIP_StartGrayVIPMenu.cmm 의 [Write IVT] 버튼이 부르는 스크립트)
T32_ALL=(XVC RR RH LH CWC)   # 가이드 순서: XVC → RR K → RR N → RH K → RH N → LH K → LH N → CWC

# t32_plan <대상> → "kind<TAB>이미지" 줄들 (GCS 는 S32N IVT → S32K324 순)
t32_plan(){
 local m=$MCU_ROOT
 case $1 in
  RH|RR|LH) printf 'gcs\t%s\n' "$(newest "$m" -name "GCS_*_$1_slotA.elf")"      # K 먼저, 그다음 N (가이드)
            printf 'ivt\t%s\n' "$(newest "$m" -name "*IVT_GCS_*$1_Blob.bin")";;
  XVC) printf 'ivt\t%s\n' "$(newest "$m" -name '*IVT_XVC*_Blob.bin')";;
  CWC) printf 'cwc\t%s\n' "$(newest "$m" -name 'mcu-cwc-*slotA.elf')";;
 esac
}
t32_ready(){ local k f; while IFS=$'\t' read -r k f; do [[ -n $f ]] || return 1; done < <(t32_plan "$1"); }
t32_chip(){ case $1 in ivt) echo 'N';; gcs) echo 'K';; cwc) echo 'CWC';; esac; }
# 단계마다 연결할 디버그 케이블 (가이드)
t32_hint(){
 case $2 in
  ivt) if [[ $1 == XVC ]]; then echo '조수석 — A sample: XVC 또는 HPVC JTAG · B sample: S32N(노란색) JTAG'; else echo "$1 S32N JTAG"; fi;;
  gcs) echo "$1 S32K JTAG";;
  cwc) echo '운전석 회색 커넥터';;
 esac
}

# t32_cmm <kind> <이미지(공백 없는 경로)> <log> <첫 step 번호>
t32_cmm(){
 local kind=$1 img=$2 log=$3 n=$4
 w(){ printf 'OPEN #1 "%s" /Append\nWRITE #1 %s\nCLOSE #1\n' "$log" "$1"; }
 s(){ w "\"=== [Step $n] $1 ===\""; n=$((n+1)); }
 c(){ w "\"[CMD] ${1//\"/}\""; echo "$1"; }   # 명령을 로그(GUI 실시간 명령)에 남기고 실행
 echo '; xp2console 생성 — 매 실행마다 다시 만들어짐'
 printf '%s\n' 'ON ERROR GOTO xp2_start' 'WinCLEAR' 'xp2_start:'   # TRACE32 시작 팝업(Welcome 등) 모두 닫기 — 실패해도 그냥 진행
 echo 'ON ERROR GOTO xp2_fail'
 # 연결 칩 확인: 다른 칩 계열로 확실히 읽힐 때만 막는다 (못 읽거나 애매하면 경고만 하고 진행)
 local bad; case $kind in
  ivt) bad='STRing.SCAN(CPU(),"S32K",0)!=-1';;                                          # N 자리에 K 선
  gcs) bad='(STRing.SCAN(CPU(),"S32N",0)!=-1)||(STRing.SCAN(CPU(),"S32K358",0)!=-1)';;  # K324 자리에 N · CWC 선
  cwc) bad='(STRing.SCAN(CPU(),"S32N",0)!=-1)||(STRing.SCAN(CPU(),"S32K32",0)!=-1)';;   # K358 자리에 N · GCS K 선
 esac
 s "check cable (expect $(t32_chip "$kind"))"
 echo 'ON ERROR GOTO xp2_nodetect'; c 'SYStem.Down'; echo 'SYStem.RESet'; c 'SYStem.DETECT.CPU'; echo 'ON ERROR GOTO xp2_fail'
 w '"[+] detected cpu=" CPU()'
 printf 'IF %s\n  GOTO xp2_wrongcpu\nGOTO xp2_detected\n' "$bad"
 echo 'xp2_nodetect:'; echo 'ON ERROR GOTO xp2_fail'; w '"[!] cpu detect unavailable - continuing"'
 echo 'xp2_detected:'; echo 'SYStem.RESet'   # 가이드 스크립트가 CPU 를 다시 설정하도록 초기화
 case $kind in
  ivt)   # 가이드: GrayVIP_StartGrayVIPMenu.cmm → [Write IVT] → 이미지 선택. 메뉴는 STOP 으로 멈추므로 버튼이 부르는 스크립트를 바로
   s "GrayVIP_StartGrayVIPMenu → [Write IVT] ${img##*/}"
   c "DO \"$IVT_CMM\" $img"   # 이미지를 인자로 = 파일 선택 팝업 대신 (공백 없는 링크 경로)
   w '"[+] IVT blob written @0x10000000"'
   echo 'SYStem.Down'
   w '"[!] system down - power cycle the board to boot the new IVT"';;
  gcs|cwc)
   local cmm=$GCS_CMM; [[ $kind == cwc ]] && cmm=$CWC_CMM
   local real; real=$(readlink -f "$img" 2>/dev/null || echo "$img")   # 실제 파일 경로 — 따옴표로 감싸 공백('0.6.3 Version')도 그대로
   s "$(t32_chip "$kind") connect + flash declare (${cmm##*/})"
   c "DO \"$cmm\" PREPAREONLY"   # 가이드 스크립트 먼저 실행 (연결 · flash 선언)
   w '"[+] system up  cpu=" CPU()'
   s "flash ${img##*/}"
   if [[ $kind == gcs ]]; then   # s32k3.cmm 의 YESNO=yes 이후와 동일 (파일 선택 팝업 → 이미지 경로)
    c 'SYStem.Down'; c 'SYStem.Up'; c 'FLASH.ReProgram.ALL'
    c "Data.LOAD.auto \"$real\" /MACRO"; c 'FLASH.ReProgram.off'; c "Data.LOAD.auto \"$real\" /DIFF"
    printf '%s\n' 'IF FOUND()' '  GOTO xp2_verify' 'IF !sYmbol.EXIST(main)' '  GOTO xp2_nosym'
    w '"[+] FLASH ok (verify)"'
   else                           # s32k358_test.cmm 의 YESNO=yes 이후와 동일 (SWT_0 watchdog off → 0x400000–0xBFFFFF)
    c 'Data.Set ASD:0x40270000 %Long 0xff000040'
    c 'FLASH.Erase 0x00400000--0x00BFFFFF'; c 'FLASH.ReProgram 0x00400000--0x00BFFFFF'
    c "Data.LOAD.auto \"$real\""; c 'FLASH.ReProgram OFF'
    printf '%s\n' 'IF !sYmbol.EXIST(_start)' '  GOTO xp2_nosym'
    w '"[+] FLASH ok"'
   fi
   w '"[+] image load ok (symbols found)"'
   s 'reset + run'
   printf '%s\n' 'SYStem.Down' 'SYStem.Up' 'SYStem.Option DUALPORT ON' 'SYStem.MemAccess DAP' 'Trace.DISable' 'ETM.OFF' 'ITM.OFF' 'Go.direct main' 'WAIT !STATE.RUN() 10.s'
   w '"[+] reached main  pc=" Register(PC)'
   printf '%s\n' 'Go' 'WAIT 1.s' 'IF STATE.RUN()' '('; w '"[+] state: running"'; printf '%s\n' ')' 'ELSE' '('; w '"[!] state: stopped"'; echo ')'
   echo 'SYStem.Down'
   w '"[+] debugger detached (system down)"';;
 esac
 w '"XP2_DONE OK"'; echo 'QUIT'
 echo 'xp2_verify:'; w '"[-] verify fail - flash differs from image"'; echo 'GOTO xp2_end'
 echo 'xp2_nosym:';  w '"[-] image load fail - entry symbol not found"'; echo 'GOTO xp2_end'
 echo 'xp2_wrongcpu:'; w "\"[-] wrong cable: expected $(t32_chip "$kind"), detected \" CPU()"; w '"XP2_DONE WRONG"'; echo 'QUIT'   # 플래시 전 — PowerView 닫고 선 교체 후 재시도
 echo 'xp2_fail:'; echo 'ON ERROR GOTO xp2_end'   # 저장이 또 실패해도 무한 반복 없이 끝으로
 printf 'AREA.SAVE "%s.area"\n' "$log"   # PowerView 메시지(AREA) 창 → 앱에 원인 표시
 w '"[-] TRACE32 error - see PowerView message line"'
 echo 'xp2_end:';    w '"XP2_DONE FAIL"'; echo 'END'   # END = 중첩 DO 전체 중단 (ENDDO 는 호출한 쪽으로 돌아가 계속 진행됨). PowerView 는 열어 둠
}

# t32_stage <kind> <이미지> <step 시작번호> : PowerView 를 생성 스크립트로 띄우고 로그를 따라 출력
t32_stage(){
 local kind=$1 src=$2 img log cmm n=0 lines res='' t0=$SECONDS l
 mkdir -p "$T32_WORK/img"
 img="$T32_WORK/img/${src##*/}"; ln -sfn "$src" "$img"   # 'x.y Version' 공백 → PRACTICE 인자가 깨지지 않게
 log="$T32_WORK/$(date +%Y%m%d_%H%M%S)_$kind.log"; cmm="$T32_WORK/xp2_$kind.cmm"; : >"$log"
 t32_cmm "$kind" "$img" "$log" "$3" >"$cmm"
 for l in {1..20}; do pgrep -x t32marm >/dev/null || break; sleep 0.5; done   # 앞 단계 PowerView 종료 대기 (디버거 충돌 방지)
 cmd "( cd $T32_BIN && ./$T32_EXE ${T32_CFG:+-c $T32_CFG }-s $cmm )"
 ( cd "$T32_BIN" && exec setsid "./$T32_EXE" ${T32_CFG:+-c "$T32_CFG"} -s "$cmm" </dev/null >>"$T32_WORK/powerview.out" 2>&1 ) &
 while [[ -z $res ]]; do
  lines=$(wc -l <"$log")
  if (( lines > n )); then
   while IFS= read -r l; do [[ $l == XP2_DONE* ]] && { res=${l#XP2_DONE }; break; }; printf '%s\n' "$l"; done < <(sed -n "$((n+1)),${lines}p" "$log")
   n=$lines
  elif (( SECONDS - t0 > 8 )) && ! pgrep -x t32marm >/dev/null; then res=GONE
  elif (( SECONDS - t0 > T32_TIMEOUT )); then res=TIMEOUT
  else sleep 0.5; fi
 done
 T32_NEXT=$(( $3 + $(grep -c '=== \[Step' "$log") ))
 case $res in
  OK) return 0;;
  WRONG) return 2;;
  FAIL) [[ -s $log.area ]] && { printf '  PowerView 메시지:\n'; grep -v '^\s*$' "$log.area" | tail -15 | sed 's/^/  │ /'; }
        err "실패했습니다 — PowerView 창은 열어 두었습니다. 메시지를 확인한 뒤 직접 닫으세요. 로그: $log";;
  GONE) err "PowerView가 완료 표시 없이 종료되었습니다: $T32_WORK/powerview.out";;
  TIMEOUT) err "${T32_TIMEOUT}초가 지났습니다 — PowerView 창을 확인하세요.";;
 esac
 return 1
}

# ── MCU 메뉴: AD · IVI 와 같은 형태 (1 Start · 2 Version Change · 3 Exit) ─────────────
MCU_IMG=( \( -name '*IVT_*_Blob.bin' -o -name 'GCS_*_slotA.elf' -o -name 'mcu-cwc-*slotA.elf' \) )
mcu_has(){ [[ -n $(find "$1" -maxdepth 1 -type f "${MCU_IMG[@]}" 2>/dev/null | head -1) ]]; }
# 이미지 폴더는 PC 어디에 있어도 카탈로그(xp2console catalog)로 찾는다
mcu_dirs(){ dev_find MCU; }
mcu_versions(){ dev_vers MCU; }
mcu_label(){ local v; v=$(pkg_ver "$MCU_ROOT"); echo "${v:-${MCU_ROOT##*/}}"; }
# 고른 버전의 폴더만 쓴다. 버전을 안 골랐을 때만 이미지가 있는 가장 최신 폴더
mcu_root_default(){
 local v=${MCU_VER:-$VER} d
 MCU_ROOT=$(dev_at MCU "$v"); [[ -n $MCU_ROOT ]] && mcu_has "$MCU_ROOT" && return 0
 [[ -n $MCU_VER ]] && { err "선택한 버전($MCU_VER)의 MCU 이미지 폴더를 PC에서 찾지 못했습니다"; return 1; }   # 다른 버전 파일로 플래시하지 않게
 d=$(mcu_dirs | tail -1); [[ -n $d ]] && MCU_ROOT=$d; return 0
}

mcu_check(){
 [[ -x $T32_BIN/$T32_EXE && -x $T32_BIN/t32marm ]] || { err "TRACE32(t32marm64)가 없습니다: $T32_BIN"; return 1; }
 [[ -n ${DISPLAY:-}${WAYLAND_DISPLAY:-} ]] || { err 'GUI 세션(DISPLAY)이 없어 PowerView를 띄울 수 없습니다.'; return 1; }
 local n; for n in "GCS_CMM s32k3.cmm" "CWC_CMM s32k358_test.cmm" "IVT_CMM Write_IVT_Blob.cmm"; do
  set -- $n; [[ -f ${!1} ]] || { err "TRACE32 스크립트($2)가 없습니다: $T32_ROOT/cmm/XP2_cmm"; return 1; }
 done
}

# Version Change: MCU 버전 폴더를 바로 보여 주고(이미지 없는 버전은 표시만) 맨 아래 Path
mcu_version(){
 local vs=() ok=() ds=() v i c n
 mapfile -t vs < <(mcu_versions)
 screen 'MCU  Version Change' "now $(mcu_label)"
 for v in "${vs[@]}"; do if [[ -n $(dev_at MCU "$v") ]]; then ok+=("$v"); else printf '  %s%s — 이미지 없음%s\n' "$DIM" "$v" "$RESET"; fi; done
 ((${#ok[@]} < ${#vs[@]})) && echo
 for i in "${!ok[@]}"; do item $((i+1)) "${ok[i]}"; done
 n=$(( ${#ok[@]} + 1 )); item "$n" 'Path'
 ask '선택' c || return 0
 [[ $c =~ ^[0-9]+$ ]] || return 0
 if (( c >= 1 && c < n )); then MCU_ROOT=$(dev_at MCU "${ok[c-1]}"); return 0; fi
 (( c == n )) || return 0
 mapfile -t ds < <(mcu_dirs)
 screen 'MCU  Path' 'PC 전체'
 ((${#ds[@]})) || { err "MCU 이미지 폴더를 PC에서 찾지 못했습니다"; pause; return 0; }
 for i in "${!ds[@]}"; do item $((i+1)) "${ds[i]/#"$HOME"/\~}"; done
 ask '선택' c || return 0
 [[ $c =~ ^[0-9]+$ ]] && (( c >= 1 && c <= ${#ds[@]} )) && MCU_ROOT=${ds[c-1]}
 return 0
}

# Start: 대상 → (RH·RR·LH 면 N/K) → Start/Stop. 호출한 쪽의 plan 배열을 채운다. 취소면 1
mcu_pick(){
 local i t k f c want ok=() n
 screen 'MCU  Target' "$(mcu_label)"
 for t in "${T32_ALL[@]}"; do if t32_ready "$t"; then ok+=("$t"); else printf '  %s%s — 이미지 없음%s\n' "$DIM" "$t" "$RESET"; fi; done
 ((${#ok[@]})) || { err "업데이트 이미지가 없습니다: $MCU_ROOT"; pause; return 1; }
 ((${#ok[@]} < ${#T32_ALL[@]})) && echo
 for i in "${!ok[@]}"; do item $((i+1)) "${ok[i]}"; done
 n=$(( ${#ok[@]} + 1 )); item "$n" 'All'   # 가이드 순서 전체
 ask '선택' c || return 1
 [[ $c =~ ^[0-9]+$ ]] && (( c >= 1 && c <= n )) || return 1
 if (( c == n )); then
  for t in "${T32_ALL[@]}"; do while IFS=$'\t' read -r k f; do [[ -n $f ]] && plan+=("$t	$k	$f"); done < <(t32_plan "$t"); done
  t=All
 else
  t=${ok[c-1]}; want='ivt gcs cwc'
  if [[ $t == @(RH|RR|LH) ]]; then   # GCS는 K(S32K)·N(S32N) JTAG 연결이 따로
   screen "MCU  $t" "$(mcu_label)"
   item 1 'K'; item 2 'N'; item 3 'K → N'
   ask '선택' c || return 1
   case $c in 1) want=gcs;; 2) want=ivt;; 3) want='gcs ivt';; *) return 1;; esac
  fi
  while IFS=$'\t' read -r k f; do [[ " $want " == *" $k "* ]] && plan+=("$t	$k	$f"); done < <(t32_plan "$t")
 fi
 screen "MCU  $t" "$(mcu_label)"
 for i in "${!plan[@]}"; do IFS=$'\t' read -r t k f <<<"${plan[i]}"; printf '  %-3s %-3s  %s%s%s\n' "$t" "$(t32_chip "$k")" "$DIM" "${f##*/}" "$RESET"; done
 printf '\n  %s[!] 차량이 A sample인지 B sample인지 먼저 확인하세요.%s\n' "$AMBER" "$RESET"
 if [[ ${XP2_UPDATE_CONFIRMED:-} != 1 ]]; then
  ask '시작할까요? [y/N]' c || return 1
  [[ $c == [yY]* ]]
 fi
}

# plan 실행: 디버거 확인 → 단계마다 JTAG 연결 확인 → PowerView
t32_usb(){ [[ -n ${T32_CFG:-} ]] || lsusb 2>/dev/null | grep -q ' 0897:'; }   # Lauterbach 디버거 USB
mcu_run(){
 local i t k f c r sig n=0 wm= done=0 skip=0 step=1
 pgrep -x t32marm >/dev/null && { err 'PowerView(t32marm)가 이미 실행 중입니다. 닫고 다시 실행하세요. (디버거 충돌 방지)'; return 1; }
 [[ -n ${T32_CFG:-} ]] || t32_usb || { err 'Lauterbach 디버거 USB가 연결되지 않았습니다.'; return 1; }
 mkdir -p "$T32_WORK" || { err "작업 폴더를 만들 수 없습니다: $T32_WORK"; return 1; }
 printf '  진행률 0%% — MCU 업데이트 준비 0/%d\n' "${#plan[@]}"
 for i in "${!plan[@]}"; do IFS=$'\t' read -r t k f <<<"${plan[i]}"
  while :; do
   screen "MCU  $((i+1)) / ${#plan[@]}  $t $(t32_chip "$k")" "${f##*/}"
   printf '  연결  %s\n' "$(t32_hint "$t" "$k")"
   [[ -n $wm ]] && printf '%s  [!] %s%s\n\n' "$AMBER" "$wm" "$RESET"; wm=
   item 1 '진행'; item 2 '건너뛰기'; item 3 '중단'
   ask 'JTAG를 연결한 뒤 선택' c || break 2
   case $c in
    3|[qQ]*) break 2;;
    2|[sS]*) skip=$((skip+1)); printf '  진행률 %d%% — MCU 건너뜀 %d/%d\n' "$(( (done+skip)*100/${#plan[@]} ))" "$((done+skip))" "${#plan[@]}"; continue 2;;
    1) ;;
    *) break 2;;
   esac
   [[ -r $f ]] || { err "이미지를 읽을 수 없습니다: $f"; break 2; }
   screen "MCU  $t $(t32_chip "$k")" "${f##*/}"
   sig=$(usb_sig)
   t32_stage "$k" "$f" "$step"; r=$?
   if (( r == 1 )) && { ! t32_usb || [[ $(usb_sig) != "$sig" ]]; }; then   # 디버거 USB 가 빠졌다 붙음 → 홀드 후 이 단계 다시
    retry_ok n || break
    hold 'Lauterbach 디버거 USB (0897)' t32_usb
    pkill -x t32marm; sleep 2   # 실패 메시지용으로 열어 둔 PowerView (이 업데이트가 띄운 것 — 시작 전 다른 PowerView 없음을 확인함)
    wm="연결이 끊겼다 다시 연결됐습니다 — '진행'을 누르면 이 단계부터 다시 시작합니다 ($n/$HOLD_MAX)."
    continue
   fi
   (( r == 2 )) || break
   wm="연결된 선이 $(t32_chip "$k") 가 아닙니다 — 플래시하지 않았습니다. 선을 바꾼 뒤 '진행'을 누르세요."
  done
  (( r == 0 )) || break
   step=$T32_NEXT; done=$((done+1))
   printf '  진행률 %d%% — MCU 완료 %d/%d\n' "$(( (done+skip)*100/${#plan[@]} ))" "$((done+skip))" "${#plan[@]}"
 done
 printf '\n  완료 %d · 건너뜀 %d / 전체 %d\n' "$done" "$skip" "${#plan[@]}"
 (( done + skip == ${#plan[@]} )) || return 1
 printf '%s  [!] MCU 업데이트를 모두 마쳤다면 차량을 리셋(비상등 + 트렁크 버튼)한 뒤 AP 업데이트를 진행하세요.%s\n' "$AMBER" "$RESET"
}

run_t32(){
 mcu_check || return 1
 dev_lock MCU || return 1
 mcu_root_default || return 1
 local plan=() c t k f2
 if [[ ${XP2_UPDATE_CONFIRMED:-} == 1 ]] && (( $# == 0 )); then
  mcu_pick || return 1
  mcu_run
  return
 fi
 if (( $# )); then   # 비대화식: 대상:종류 (예: RH:ivt RH:gcs XVC:ivt)
  for c in "$@"; do t=${c%%:*} k=${c#*:}
   f2=$(t32_plan "$t" | awk -F'\t' -v k="$k" '$1==k{print $2}')
   [[ -n $f2 ]] || { err "$c 이미지가 없습니다 ($(mcu_label))"; return 1; }
   plan+=("$t	$k	$f2")
  done
  mcu_run; return
 fi
 while :; do
  screen 'MCU' "$(mcu_label)"
  item 1 'Start'; item 2 'Version Change'; item 3 'Exit'
  ask '선택' c || return 0
  case $c in
   1) plan=(); mcu_pick || continue; mcu_run; return;;
   2) mcu_version;;
   3|0|q) return 0;;
  esac
 done
}
