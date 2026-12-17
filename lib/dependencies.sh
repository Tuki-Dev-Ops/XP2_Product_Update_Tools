#!/usr/bin/env bash
# command:Ubuntu package mapping; install only missing commands.
ensure_dependencies(){
 local entry cmd pkg answer rc=0; local -a missing=() packages=() elevate=()
 section '필수 패키지 검사'
 for entry in "$@"; do
  cmd=${entry%%:*}; pkg=${entry#*:}
  if command -v "$cmd" >/dev/null; then printf '  [완료] %-16s %s\n' "$cmd" "$pkg"; else
   printf '  [미설치] %-13s %s\n' "$cmd" "$pkg"; missing+=("$entry")
   if [[ " ${packages[*]} " != *" $pkg "* ]]; then packages+=("$pkg"); fi
  fi
 done
 ((${#missing[@]})) || return 0
 if ! command -v apt-get >/dev/null || ! grep -Eq '^ID=ubuntu$|^ID="ubuntu"$' /etc/os-release; then diagnostic P101 '자동 설치 미지원' 'Ubuntu apt-get 필요' '표시된 패키지를 직접 설치하세요.'; return 1; fi
 if ((EUID!=0)); then
  command -v sudo >/dev/null || { diagnostic P102 'sudo 누락' '관리자 권한 획득 불가' '관리자에게 sudo 및 필수 패키지 설치 요청'; return 1; }; elevate=(sudo)
 fi
 printf '  설치 대상 패키지: %s\n' "${packages[*]}"
 ask '누락 패키지를 설치할까요? [Y/n]' answer || return 130
 [[ -z $answer || $answer =~ ^[Yy]$ ]] || return 130
 section '패키지 설치'
 if ! "${elevate[@]}" apt-get -o Acquire::Retries=2 -o Acquire::http::Timeout=30 -o Acquire::https::Timeout=30 update; then
  diagnostic P103 '저장소 갱신 실패' '위 apt 출력 확인' '인터넷, DNS, 프록시 및 저장소 확인'; return 1
 fi
 if ! "${elevate[@]}" apt-get -o DPkg::Lock::Timeout=60 -o Acquire::Retries=2 install -y --no-remove "${packages[@]}"; then
  diagnostic P104 '패키지 설치 실패' 'apt 비정상 종료' 'apt 로그, 디스크 공간 및 잠금 확인 후 재시도'; return 1
 fi
 hash -r
 section '패키지 설치 검증'
 for entry in "${missing[@]}"; do cmd=${entry%%:*}; if command -v "$cmd" >/dev/null; then echo "  [완료] $cmd 설치 완료"; else echo "  [실패] $cmd 여전히 사용 불가"; rc=1; fi; done
 if ((rc)); then diagnostic P105 '필수 패키지 검증 실패' '필수 명령어 여전히 누락' '패키지 설치 및 PATH 확인'; fi
 return "$rc"
}
