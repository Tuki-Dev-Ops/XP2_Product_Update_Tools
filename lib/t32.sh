# MCU 업데이트(TRACE32) — xp2console 에서 source 됨 (T32_BIN · VER · newest · err · ask 사용)
# 원본 .cmm 은 건드리지 않는다: 팝업(DIALOG.*) 단계만 생성 스크립트가 대신 수행하고, 연결/flash 선언은 원본을 PREPAREONLY 로 호출.
T32_ROOT="${T32_ROOT:-$(cd "$T32_BIN/../.." 2>/dev/null && pwd)}"
MCU_BASE="${MCU_BASE:-$HOME/Documents/MCU}"            # 그 아래 '<버전> Version' (AP 와 같은 버전)
T32_WORK="$HOME/.cache/xp2console/t32"
T32_TIMEOUT="${T32_TIMEOUT:-2400}"                      # 25MB IVT blob 을 JTAG 로 쓰는 시간 여유
GCS_CMM="$T32_ROOT/cmm/s32k358_1.cmm"                   # K: 수동 절차와 같은 스크립트 — S32K358-M7 · 0x400000–0xBFFFFF erase
CWC_CMM="$T32_ROOT/cmm/XP2_cmm/s32k358_cwc.cmm"         # S32K358 (CWC)  — slot 영역 0x600000–0xBFFFFF 만 erase
IVT_CMM="$T32_ROOT/cmm/XP2_cmm/ivt/deploy/Write_IVT_Blob.cmm"  # N: XP2_cmm/Gcs/run/GrayVIP_StartGrayVIPMenu 의 [Write IVT] 버튼이 부르는 것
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
 echo '; xp2console 생성 — 매 실행마다 다시 만들어짐'
 echo 'ON ERROR GOTO xp2_fail'
 case $kind in
  ivt)
   s "S32N55 connect + IVT blob write ${img##*/}"
   echo "DO $IVT_CMM $img"   # 인자 없이 부르면 파일 선택 팝업 → 이미지를 인자로 넘겨 대신함
   w '"[+] IVT blob written @0x10000000"'
   echo 'SYStem.Down'
   w '"[!] system down - power cycle the board to boot the new IVT"';;
  gcs|cwc)
   local cmm=$GCS_CMM; [[ $kind == cwc ]] && cmm=$CWC_CMM
   s "$(t32_chip "$kind") connect + flash declare"
   echo "DO $cmm PREPAREONLY"
   w '"[+] system up  cpu=" CPU()'
   s "flash ${img##*/}"
   if [[ $kind == gcs ]]; then   # s32k358_1.cmm 의 YESNO=yes 이후와 동일 (파일 선택 팝업 → 이미지 경로)
    printf '%s\n' 'Data.Set ASD:0x40270000 %Long 0xff000040' 'FLASH.Erase 0x00400000--0x00BFFFFF' 'FLASH.ReProgram 0x00400000--0x00BFFFFF' \
     "Data.LOAD.auto $img" 'FLASH.ReProgram OFF' 'IF !sYmbol.EXIST(main)' '  GOTO xp2_nosym'
    w '"[+] FLASH ok"'
   else                           # s32k358_cwc.cmm 의 YESNO=yes 이후와 동일 (slot A 영역만)
    printf '%s\n' 'FLASH.Erase 0x00600000--0x00BFFFFF' 'FLASH.ReProgram 0x00600000--0x00BFFFFF' "Data.LOAD.auto $img" 'FLASH.ReProgram OFF' \
     'IF !sYmbol.EXIST(_start)' '  GOTO xp2_nosym'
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
 echo 'xp2_nosym:';  w '"[-] image load fail - entry symbol not found"'; echo 'GOTO xp2_end'
 echo 'xp2_fail:';   w '"[-] TRACE32 error - see PowerView message line"'
 echo 'xp2_end:';    w '"XP2_DONE FAIL"'; echo 'END'   # END = 중첩 DO 전체 중단 (ENDDO 는 호출한 쪽으로 돌아가 계속 진행됨). PowerView 는 열어 둠
}

# t32_stage <kind> <이미지> <step 시작번호> : PowerView 를 생성 스크립트로 띄우고 로그를 따라 출력
t32_stage(){
 local kind=$1 src=$2 img log cmm n=0 lines res='' t0=$SECONDS l
 mkdir -p "$T32_WORK/img"
 img="$T32_WORK/img/${src##*/}"; ln -sfn "$src" "$img"   # 'x.y Version' 공백 → PRACTICE 인자가 깨지지 않게
 log="$T32_WORK/$(date +%Y%m%d_%H%M%S)_$kind.log"; cmm="$T32_WORK/xp2_$kind.cmm"; : >"$log"
 t32_cmm "$kind" "$img" "$log" "$3" >"$cmm"
 ( cd "$T32_BIN" && exec setsid ./t32marm ${T32_CFG:+-c "$T32_CFG"} -s "$cmm" </dev/null >>"$T32_WORK/powerview.out" 2>&1 ) &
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
  FAIL) err "실패했습니다 — PowerView 창은 열어 두었습니다. 메시지를 확인한 뒤 직접 닫으세요. 로그: $log";;
  GONE) err "PowerView가 완료 표시 없이 종료되었습니다: $T32_WORK/powerview.out";;
  TIMEOUT) err "${T32_TIMEOUT}초가 지났습니다 — PowerView 창을 확인하세요.";;
 esac
 return 1
}

# ── MCU 메뉴: AD · IVI 와 같은 형태 (1 Start · 2 Version Change · 3 Exit) ─────────────
MCU_IMG=( \( -name '*IVT_*_Blob.bin' -o -name 'GCS_*_slotA.elf' -o -name 'mcu-cwc-*slotA.elf' \) )
mcu_has(){ [[ -n $(find "$1" -maxdepth 1 -type f "${MCU_IMG[@]}" 2>/dev/null | head -1) ]]; }
mcu_dirs(){ find "$MCU_BASE" -type f "${MCU_IMG[@]}" -printf '%h\n' 2>/dev/null | sort -uV; }   # 이미지가 있는 모든 폴더
mcu_versions(){ find "$MCU_BASE" -mindepth 1 -maxdepth 1 -type d -name '* Version' -printf '%f\n' 2>/dev/null | sed 's/ Version$//' | sort -V; }
mcu_label(){ local r=${MCU_ROOT#"$MCU_BASE"/}; echo "${r% Version}"; }
# AP 와 같은 버전 폴더가 기본, 없거나 비었으면 이미지가 있는 가장 최신 폴더
mcu_root_default(){ MCU_ROOT="$MCU_BASE/$VER Version"; mcu_has "$MCU_ROOT" || { local d; d=$(mcu_dirs | tail -1); [[ -n $d ]] && MCU_ROOT=$d; }; }

mcu_check(){
 [[ -x $T32_BIN/t32marm ]] || { err "TRACE32(t32marm)가 없습니다: $T32_BIN"; return 1; }
 [[ -n ${DISPLAY:-}${WAYLAND_DISPLAY:-} ]] || { err 'GUI 세션(DISPLAY)이 없어 PowerView를 띄울 수 없습니다.'; return 1; }
 local f; for f in "$GCS_CMM" "$CWC_CMM" "$IVT_CMM"; do [[ -f $f ]] || { err "TRACE32 스크립트가 없습니다: $f"; return 1; }; done
}

# Version Change: MCU 버전 폴더를 바로 보여 주고(이미지 없는 버전은 표시만) 맨 아래 Path
mcu_version(){
 local vs=() ok=() ds=() v i c n
 mapfile -t vs < <(mcu_versions)
 screen 'MCU  Version Change' "now $(mcu_label)"
 for v in "${vs[@]}"; do if mcu_has "$MCU_BASE/$v Version"; then ok+=("$v"); else printf '  %s%s — 이미지 없음%s\n' "$DIM" "$v" "$RESET"; fi; done
 ((${#ok[@]} < ${#vs[@]})) && echo
 for i in "${!ok[@]}"; do item $((i+1)) "${ok[i]}"; done
 n=$(( ${#ok[@]} + 1 )); item "$n" 'Path'
 ask '선택' c || return 0
 [[ $c =~ ^[0-9]+$ ]] || return 0
 if (( c >= 1 && c < n )); then MCU_ROOT="$MCU_BASE/${ok[c-1]} Version"; return 0; fi
 (( c == n )) || return 0
 mapfile -t ds < <(mcu_dirs)
 screen 'MCU  Path' "${MCU_BASE/#"$HOME"/\~}"
 ((${#ds[@]})) || { err "MCU 이미지 폴더가 없습니다: $MCU_BASE"; pause; return 0; }
 for i in "${!ds[@]}"; do item $((i+1)) "${ds[i]#"$MCU_BASE"/}"; done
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
 ask '시작할까요? [y/N]' c || return 1
 [[ $c == [yY]* ]]
}

# plan 실행: 디버거 확인 → 단계마다 JTAG 연결 확인 → PowerView
mcu_run(){
 local i t k f c done=0 skip=0 step=1
 pgrep -x t32marm >/dev/null && { err 'PowerView(t32marm)가 이미 실행 중입니다. 닫고 다시 실행하세요. (디버거 충돌 방지)'; return 1; }
 [[ -n ${T32_CFG:-} ]] || lsusb 2>/dev/null | grep -q ' 0897:' || { err 'Lauterbach 디버거 USB가 연결되지 않았습니다.'; return 1; }
 mkdir -p "$T32_WORK" || { err "작업 폴더를 만들 수 없습니다: $T32_WORK"; return 1; }
 for i in "${!plan[@]}"; do IFS=$'\t' read -r t k f <<<"${plan[i]}"
  screen "MCU  $((i+1)) / ${#plan[@]}  $t $(t32_chip "$k")" "${f##*/}"
  printf '  연결  %s\n' "$(t32_hint "$t" "$k")"
  item 1 '진행'; item 2 '건너뛰기'; item 3 '중단'
  ask 'JTAG를 연결한 뒤 선택' c || break
  case $c in 3|[qQ]*) break;; 2|[sS]*) skip=$((skip+1)); continue;; 1) ;; *) break;; esac
  [[ -r $f ]] || { err "이미지를 읽을 수 없습니다: $f"; break; }
  screen "MCU  $t $(t32_chip "$k")" "${f##*/}"
  t32_stage "$k" "$f" "$step" || break
  step=$T32_NEXT; done=$((done+1))
 done
 printf '\n  완료 %d · 건너뜀 %d / 전체 %d\n' "$done" "$skip" "${#plan[@]}"
 (( done + skip == ${#plan[@]} )) || return 1
 printf '%s  [!] MCU 업데이트를 모두 마쳤다면 차량을 리셋(비상등 + 트렁크 버튼)한 뒤 AP 업데이트를 진행하세요.%s\n' "$AMBER" "$RESET"
}

run_t32(){
 mcu_check || return 1
 mcu_root_default
 local plan=() c t k f2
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
