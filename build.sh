#!/usr/bin/env bash
# dist/start_update 단일 실행파일(자기압축해제) 생성 + 앱 메뉴/바탕화면 아이콘 등록
# Linux 전용 '.run' (Windows .exe 아님 — 사용자 확인 2026-12-16). 다른 PC 에는 이 파일 하나만 복사해 실행
set -eu
cd "$(dirname "$(readlink -f "$0")")"
chmod +x xp2console tools/* setup/*.sh lib/*.sh lib/shim/*
for f in xp2console tools/*.sh setup/*.sh lib/*.sh; do bash -n "$f"; done
bash tests/selftest.sh          # 한 줄에 && 로 묶으면 set -e 가 앞 명령 실패를 무시한다 — 줄을 나눈다
python3 tests/test_progress.py
if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then python3 tests/test_gui_safety.py; fi   # GTK 가 필요한 GUI 검사
python3 -m py_compile tools/vcheck gui/xp2gui.py gui/progress.py
rm -rf tools/__pycache__ gui/__pycache__
mkdir -p dist
OUT=dist/start_update
GUIDES=$(find packages -name README.md | sort)   # packages/ 는 안내 README 만 (넣은 패키지 파일은 수백 GB)
ID=$(tar c xp2console lib tools setup gui assets $GUIDES | sha1sum | cut -c1-12)
{
sed "s/@ID@/$ID/" setup/run-stub.sh   # 실행부(설치 · 의존성 확인 · 실행) — 끝줄 __PAYLOAD__ 뒤가 압축본
tar cz xp2console lib tools setup gui assets $GUIDES
} > "$OUT"
chmod +x "$OUT"

mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/xp2console"
echo "$PWD/packages" > "${XDG_CONFIG_HOME:-$HOME/.config}/xp2console/packages_dir"   # 앱(캐시에서 실행)이 업데이트 파일 넣는 곳을 알도록
"$OUT" --install >/dev/null   # 다른 PC 와 같은 설치 경로: ~/.local/share/xp2console + 앱 메뉴 · 바탕화면
echo "✔ $PWD/$OUT  ($(du -h "$OUT" | cut -f1))"
echo "✔ 앱 메뉴/바탕화면: XP2 Console"
echo "✔ 업데이트 파일 넣는 곳: $PWD/packages  (폴더별 README 참고)"
