#!/usr/bin/env bash
# XP2 Console — 단일 실행 파일 (build @ID@)
#   ./start_update              처음이면 설치(필요 패키지 · 앱 메뉴 · 바탕화면 아이콘) 후 앱 실행
#   ./start_update gui|ad|mcu…  xp2console 명령 그대로 (설치 없이)
#   ./start_update --install    설치만     --uninstall  제거(로그는 남김)
set -u
ID=@ID@
SELF=$(readlink -f "$0")
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
HOME_DIR=$DATA/xp2console
CACHE=${XDG_CACHE_HOME:-$HOME/.cache}/xp2console
D=$CACHE/$ID
GUI_OK=$([ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && echo 1)

# 안내: 터미널이 아니면(더블클릭·앱 메뉴) zenity 창으로
say(){
 if [ -n "$GUI_OK" ] && [ ! -t 0 ] && command -v zenity >/dev/null; then
  zenity --"$1" --title='XP2 Console' --width=440 --text="$2" 2>/dev/null
 else
  printf '\n  %b\n' "$2"
  if [ "$1" = question ]; then printf '  [y/N] ❯ '; read -r a; [ "$a" = y ] || [ "$a" = Y ]; fi
 fi
}

extract(){
 [ -f "$D/.ok" ] && return 0
 mkdir -p "$D" && sed '1,/^__PAYLOAD__$/d' "$SELF" | tar xz -C "$D" && touch "$D/.ok" || { say error "압축 해제에 실패했습니다: $D"; exit 1; }
 for o in "$CACHE"/*/; do   # 이전 빌드만 정리 (.ok 표시가 있는 폴더 — logs · t32 작업 폴더는 그대로)
  o=${o%/}; [ "${o##*/}" = "$ID" ] || [ ! -f "$o/.ok" ] && continue
  pgrep -f -- "$o/" >/dev/null && continue   # 아직 열려 있는 이전 앱 · 작업이 쓰는 폴더는 남김
  rm -r -- "$o"
 done
 return 0
}

gui_deps(){ python3 -c 'import gi; gi.require_version("Gtk", "3.0"); gi.require_version("Vte", "2.91"); from gi.repository import Gtk, Vte' 2>/dev/null; }

deps(){
 local miss="" p
 gui_deps || miss="python3-gi gir1.2-gtk-3.0 gir1.2-vte-2.91 librsvg2-common"
 for p in script:util-linux adb:adb fastboot:fastboot lsusb:usbutils sshpass:sshpass pigz:pigz ip:iproute2 udevadm:udev zenity:zenity; do
  command -v "${p%%:*}" >/dev/null || miss="$miss ${p#*:}"
 done
 [ -z "$miss" ] && return 0
 if say question "필요한 패키지가 없습니다:\n\n   $miss\n\n지금 설치할까요? (관리자 비밀번호 필요)"; then
  if [ -t 0 ]; then sudo sh -c "apt-get update && apt-get install -y $miss"
  else pkexec sh -c "apt-get update && apt-get install -y $miss"; fi \
   || say error "패키지 설치에 실패했습니다. 터미널에서 직접 설치하세요:\n\nsudo apt install $miss"
 fi
 gui_deps || { say error "GUI 실행에 필요한 패키지(python3-gi · gir1.2-vte-2.91)가 없어 앱을 열 수 없습니다.\n\nsudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-vte-2.91"; return 1; }
}

install(){
 local target=$HOME_DIR/start_update icons=$DATA/icons/hicolor desk
 mkdir -p "$HOME_DIR" "$icons/scalable/apps" "$DATA/applications"
 [ "$SELF" = "$target" ] || cp -f "$SELF" "$target"   # 원본을 옮기거나 지워도 아이콘이 계속 동작하도록 복사본을 씀
 rm -f -- "$HOME_DIR/XP2Console.run"   # 이전 이름으로 설치된 복사본
 chmod +x "$target"
 cp -f "$D/assets/xp2console.svg" "$icons/scalable/apps/"
 gtk-update-icon-cache -q "$icons" 2>/dev/null || true
 cat > "$DATA/applications/xp2console.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=XP2 Console
Comment=AD · IVI · CWC · MCU 업데이트 · Version Check · Ping · SDV Console
Exec="$target" gui
Icon=xp2console
Terminal=false
Categories=Development;
StartupWMClass=xp2console
EOF
 chmod +x "$DATA/applications/xp2console.desktop"
 desk=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
 if [ -d "$desk" ]; then
  cp -f "$DATA/applications/xp2console.desktop" "$desk/" && chmod +x "$desk/xp2console.desktop"
  gio set "$desk/xp2console.desktop" metadata::trusted true 2>/dev/null || true
 fi
}

uninstall(){
 local desk; desk=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
 rm -f -- "$DATA/applications/xp2console.desktop" "$desk/xp2console.desktop" "$DATA/icons/hicolor/scalable/apps/xp2console.svg" "$HOME_DIR/start_update" "$HOME_DIR/XP2Console.run"
 rmdir -- "$HOME_DIR" 2>/dev/null || true
 echo "  XP2 Console을 제거했습니다. (로그: $CACHE/logs)"
}

case ${1:-} in
 --uninstall) uninstall; exit 0;;
 --install) extract && install && echo "  ✔ 설치 완료 — 앱 메뉴 / 바탕화면: XP2 Console"; exit;;
 "")   # 더블클릭 · 처음 실행: 확인 → 설치(또는 갱신) → 앱
  extract
  if [ -n "$GUI_OK" ]; then
   deps || exit 1
   cmp -s "$SELF" "$HOME_DIR/start_update" || install
   exec "$D/xp2console" gui
  fi
  exec "$D/xp2console";;   # 화면 없는 SSH 접속이면 터미널 메뉴
 *) extract; exec "$D/xp2console" "$@";;
esac
__PAYLOAD__
