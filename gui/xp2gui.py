#!/usr/bin/env python3
"""XP2 Console 데스크톱 앱.

레이아웃: App Shell — 사이드바(장비 상태 + 도구) · 홈 대시보드 · 작업별 진행 현황 탭.
디자인: UI/UX Pro Max — Cyberpunk UI(터미널 · 모노 · 매트릭스 그린 · 각진 형태) + OLED Dark(깊은 검정 · 최소 글로우).
아이콘 없이 텍스트 태그([ OK ] [FAIL] …)로 상태를 표시하고, 진행 게이지 · 스캔 바 · 탭 전환 페이드로 움직임을 준다.
작업은 `script` 로 pty 를 붙여 실행하고 그 로그를 읽어 단계를 뽑는다(gui/progress.py).
입력이 필요하면 화면의 선택지를 버튼(Start/Stop · Yes/No · 메뉴)으로, 선택지가 없으면 값 입력 필드(비밀번호는 가림)로 보여 준다.
케이블·장치를 기다리는 동안은 '연결 대기', 값이나 선택을 기다리면 '입력 대기'로 표시한다.
의존성: python3-gi, gir1.2-vte-2.91, util-linux script (Ubuntu 기본).
"""
import json
import os
import re
import shlex
import signal
import stat
import subprocess
import sys
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Vte", "2.91")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, Gio, GLib, GObject, Pango, Vte  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from progress import LineFeed, Plan, auto_answer, classify, clean, hint, is_input_prompt, options, percentage, secret  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
CLI = os.path.join(HERE, "xp2console")
ICON = os.path.join(HERE, "assets", "xp2console.svg")
LOGO = os.path.join(HERE, "assets", "42dot-logo.svg")
MARK = os.path.join(HERE, "assets", "42dot-mark.png")  # 심볼, 투명도 3% 로 구워 둠
LOG_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "xp2console", "logs")
DUR_FILE = os.path.join(os.path.dirname(LOG_DIR), "durations.json")  # 단계별 소요 시간 (성공 기록)
VER_FILE = os.path.join(os.path.dirname(LOG_DIR), "installed.json")  # 장비별 마지막 성공 업데이트 버전

# 장비: (키, 명령, 실행 버튼 문구)
# MCU 는 T32 대상별 한 줄: (키, 화면 이름, xp2console mcu 인자). CWC MCU 는 AP 의 CWC 와 다른 장비 — 키를 따로 둔다
MCU_TARGETS = [("XVC", "XVC", "XVC:ivt"), ("MCU CWC", "CWC MCU", "CWC:cwc")]  # GCS RH · RR · LH 업데이트는 뺐다 (대시보드 버전 표시는 그대로)
DEVICES = [("AD", "ad", "업데이트"), ("IVI", "ivi", "업데이트"), ("CWC", "cwc", "업데이트")]  # MCU(XVC · CWC MCU) 업데이트는 화면에서 숨김 — 되살리려면 + [(k, f"mcu {a}", "run") for k, _, a in MCU_TARGETS]
DEVICE_KEYS = {"AD", "IVI", "CWC", "MCU"}  # status-kv 키
DEVICE_NAMES = {k: n for k, n, _ in MCU_TARGETS}
STATUS_OF = {k: "MCU" for k, _, _ in MCU_TARGETS}  # 연결 상태 · 버전 폴더는 MCU 하나를 같이 쓴다
SIDE_NAMES = {"MCU CWC": "CWC"}  # 사이드바는 MCU 머리말 아래라 CWC 로만
CONSOLE = {"sdv"}  # 대화형 콘솔 작업
MIRROR = {"vcheck", "ping"}  # 결과 화면(표 · 색)을 터미널 그대로 보여 줄 도구
# Lucide 아이콘 (assets/icons, ISC)
ICONS = {"AD": "car-front", "IVI": "monitor", "CWC": "radio-tower", **{k: "cpu" for k, _, _ in MCU_TARGETS},
         "vcheck": "badge-check", "ping": "activity", "sdv": "terminal", "vlan": "network", "nav": "navigation", "pcat": "life-buoy"}
# 사이드바 메뉴 — 설명 없이 이름만
# 도구 → 필요한 연결 (status-kv 키): 유선 랜(NET) · AD Main SSH(SDV) · IVI adb(NAV) · PCAT 이미지 · IVI 연결(PCAT)
GATE = {"vcheck": "NET", "ping": "NET", "sdv": "SDV", "nav": "NAV", "pcat": "PCAT"}  # VLAN 은 인식 전에도 설정할 수 있어야 해서 막지 않는다
# 사이드바 섹션: 업데이트 장비(DEVICES) 앞에 붙는 머리말 · 그 뒤 도구 메뉴 (명령, 작업 이름, 사이드바 문구)
DEVICE_SECTIONS = {"AD": "AP", "XVC": "MCU"}
MENU = [
    ("NAV", [("nav", "Navigation", None)]),
    ("RESTORATION", [("pcat", "IVI Restore", "IVI")]),  # 작업 이름은 IVI 업데이트와 달라야 한다 (같으면 서로를 종료)
    ("TOOLS", [("vlan", "VLAN", None), ("vcheck", "Version Check", None), ("ping", "Ping Test", None), ("sdv", "Console", None)]),
]

# 디자인 — 해커 터미널 톤: 순흑 배경 · 인광(phosphor) 녹색 글자 · 스캔라인 · 강조색 글로우 · 1px 선
T = {
    "bg": "#000000", "surface": "#1C1C1E", "raised": "#2C2C2E", "line": "#26262A", "border": "#3A3A3C",
    "fg": "#F5F5F7", "fg2": "#D1D1D6", "mutedfg": "#8E8E93", "faint": "#6E6E73",
    "green": "#FFFFFF", "red": "#FF453A", "amber": "#FFB020", "cyan": "#E5E5EA",  # 이름은 역할(정상·실패·대기·진행), 색은 흑백 계열
}
CSS = """
* { font-family: "Ubuntu Sans", "Noto Sans CJK KR", sans-serif; border-radius: 0; }
.splash { background: #000000; }
.hometabs button { background: transparent; background-image: none; box-shadow: none; }
.hometabs button:hover { color: @fg; }
.ddbtn { background: @raised; background-image: none; color: @fg; border: 1px solid alpha(white, 0.06); box-shadow: none;
         border-radius: 8px; padding: 2px 10px; min-height: 26px; font-size: 12px; font-weight: 600; }
.ddbtn:hover { background: #3A3A3C; border-color: alpha(white, 0.14); }
.ddbtn:checked { border-color: alpha(white, 0.24); }
.ddbtn:disabled, .ddbtn:disabled label { background: @surface; color: @fg2; opacity: 1; }  /* 작업 중 잠긴 버전도 읽혀야 한다 */
popover.ddpop { background: @surface; border: 1px solid alpha(white, 0.10); border-radius: 12px; padding: 6px;
                box-shadow: 0 14px 36px alpha(black, 0.65); }
.dditem { background: transparent; background-image: none; border: none; box-shadow: none; border-radius: 6px;
          color: @fg2; padding: 6px 14px 6px 8px; min-width: 120px; font-size: 12px; }
.dditem label { color: @fg2; }
.dditem:hover { background: alpha(white, 0.08); } .dditem:hover label { color: @fg; }
.dditem.on label { color: #FFFFFF; font-weight: 700; }
menu, .menu, .context-menu { background: @surface; color: @fg; border: 1px solid alpha(white, 0.10); padding: 4px; }
menu menuitem { color: @fg; padding: 6px 12px; } menu menuitem:hover { background: alpha(white, 0.08); }
.carver { color: @fg; font-size: 12px; font-weight: 700; }
.doneart { font-family: "Ubuntu Sans Mono", monospace; color: @fg; font-size: 12px; font-weight: 700; padding: 6px 0; }
window, .main { background: @bg; color: @fg; font-size: 13px; }
notebook > stack { background-color: @bg; }
.sidebar { background-color: @surface; }
decoration { border-radius: 0; box-shadow: 0 0 0 1px @line; }
headerbar, headerbar.titlebar { background: @bg; border-bottom: 1px solid @line; box-shadow: none; min-height: 38px; padding: 0 6px 0 16px; border-radius: 0; }
headerbar button { background: transparent; background-image: none; border: 1px solid transparent; box-shadow: none; color: @fg2; }
headerbar button:hover { background: @raised; }
.brand { font-weight: 700; color: @fg; }
.prompt { color: @mutedfg; }
.brandver { color: @mutedfg; }
.accent { color: @green; }

.sidebar { background: @surface; border-right: 1px solid @line; }
.section { color: @mutedfg; font-size: 11px; margin: 20px 18px 6px 18px; letter-spacing: 1px; }
.row { min-height: 32px; margin: 0; padding: 0 18px; background: transparent; background-image: none; border: none;
       border-left: 2px solid transparent; box-shadow: none; color: @fg2; transition: background-color 120ms ease-out; }
.row:hover { background: @raised; border-left-color: @green; color: @green; }
.row:active { background: @line; }
.blocked { opacity: 1; }
.key { font-weight: 700; color: @fg; }
button:disabled { opacity: 0.6; }
button:focus { outline-color: @green; outline-style: solid; outline-width: 1px; outline-offset: -2px; }

.dot { min-width: 6px; min-height: 6px; background: @faint; }
.dot.ok { background: @green; } .dot.bad { background: @red; } .dot.warn { background: @amber; }
.st { font-size: 11px; color: @mutedfg; }
.st.ok { color: @green; } .st.bad { color: @mutedfg; } .st.warn { color: @amber; }  /* 연결 안 됨은 경고가 아니다 — 빨간 점만 */

notebook > stack > * { background: transparent; }
notebook, notebook:focus, notebook > stack, notebook > header { outline: none; border: none; }
notebook header { background: @bg; border-bottom: 1px solid @line; }
notebook tab { padding: 4px 14px; color: @mutedfg; min-height: 26px; border-right: 1px solid @line; transition: color 120ms ease-out; }
notebook tab:hover { color: @fg2; }
notebook tab:checked { color: @green; background: @bg; box-shadow: inset 0 -2px @green; }
.tabclose { padding: 0 3px; min-width: 24px; min-height: 24px; border: none; background: transparent; background-image: none;
            box-shadow: none; color: @faint; font-size: 11px; }
.tabclose:hover { color: @red; }

.h1 { font-size: 15px; font-weight: 700; color: @green; }
.meta { color: @mutedfg; font-size: 11px; }
.thead { color: @mutedfg; font-size: 11px; padding: 0 0 8px 0; border-bottom: 1px solid @border; }
.trow { padding: 12px 0; border-bottom: 1px solid @line; }
.hint { color: @mutedfg; }
.act { background: transparent; background-image: none; color: @fg2; border: 1px solid @border; min-height: 26px; min-width: 64px;
       padding: 0 12px; box-shadow: none; transition: background-color 120ms ease-out, color 120ms ease-out, border-color 120ms ease-out; }
.act:hover { color: @bg; background: @green; border-color: @green; }
.targetver { color: @green; font-size: 11px; font-weight: 700; }
.pick { min-width: 52px; }
.pick:checked { color: @green; background: alpha(@green, 0.10); border-color: @green; }
.pick:checked:hover { color: @bg; background: @green; }
.go { min-width: 96px; }
.field { background: @surface; color: @fg; border: 1px solid @border; padding: 6px 10px; min-height: 28px; box-shadow: none; caret-color: @green; }
.field:focus { border-color: @green; }
.inbar { background: @bg; border-top: 1px solid @border; padding: 16px 28px 8px 28px; }
.inq { color: @amber; }
.inhint { color: @amber; font-size: 12px; padding: 8px 0 4px 0; }
button.start { color: @green; border-color: @green; }
button.start:hover { color: @bg; background: @green; }
button.stop { color: @red; border-color: alpha(@red, 0.6); }
button.stop:hover { color: @bg; background: @red; border-color: @red; }
.statusbar { background: @surface; border-top: 1px solid @line; padding: 3px 18px; }
.statusbar label { color: @mutedfg; font-size: 11px; }
/* 오른쪽 아래 동시 작업 패널 */
.dock { background: alpha(@surface, 0.97); border: 1px solid @border; padding: 8px 12px 10px 12px; }
.dockhead { color: @mutedfg; font-size: 11px; letter-spacing: 1px; }
.dockrow { padding: 7px 0 2px 0; border-top: 1px solid @line; }
.dockrow:hover .dockname { color: @green; }
.dockname { font-weight: 700; color: @fg; }
.dockmeta { color: @fg2; font-size: 11px; }
.dockstep { color: @mutedfg; font-size: 11px; }

.jobhead { padding: 22px 30px 18px 30px; border-bottom: 1px solid alpha(white, 0.06); }
.jobtitle { font-size: 15px; font-weight: 700; color: @green; }
.state { font-size: 11px; font-weight: 700; color: @mutedfg; }
.state.run { color: @cyan; } .state.ok { color: @green; }
.state.fail { color: @red; } .state.wait { color: @amber; } .state.stop { color: @amber; }
.kpi { margin-right: 34px; }
.kpicap { color: @faint; font-size: 10px; font-weight: 600; letter-spacing: 1px; }
.kpival { color: @fg; font-size: 15px; font-weight: 600; }
.bigpct { color: @fg; font-size: 30px; font-weight: 700; }
.liveeta { color: @mutedfg; font-size: 11px; }
.jobnow { color: @mutedfg; font-size: 11px; }
.pct { color: @green; font-size: 12px; font-weight: 700; }
.pct.fail { color: @red; }
.livepct { color: @fg; font-size: 13px; font-weight: 700; }
.livecommand { color: @cyan; font-size: 11px; }

progressbar trough { min-height: 6px; background: alpha(white, 0.08); border: none; border-radius: 999px; }
progressbar progress { min-height: 6px; background: #FFFFFF; border: none; border-radius: 999px; }
progressbar.big trough, progressbar.big progress { min-height: 10px; }
progressbar.thin trough, progressbar.thin progress { min-height: 4px; }
progressbar.fail progress { background: @red; }

list { background: transparent; }
list row { padding: 0; transition: background-color 120ms ease-out; }
list row:hover { background: alpha(@green, 0.04); }
.step { padding: 5px 26px; }
.step.run { background: alpha(@green, 0.05); }
.tag { font-weight: 700; }
.tag.ok { color: @green; } .tag.fail { color: @red; }
.tag.warn, .tag.wait { color: @amber; } .tag.run { color: @cyan; } .tag.info { color: @faint; }
.steptitle { color: @fg; }
.stepdetail { color: @mutedfg; font-size: 11px; }
.steptime { color: @faint; font-size: 12px; }

expander title { padding: 7px 26px; color: @mutedfg; }
expander title:hover { color: @fg; }
.console { background: transparent; color: @fg; font-family: "Ubuntu Sans Mono", "Noto Sans Mono CJK KR", monospace; }
.console text { background: transparent; color: @fg; }
vte-terminal { padding: 10px 16px; }
scrollbar slider { border-radius: 0; background: @border; min-width: 5px; }
scrollbar slider:hover { background: @green; }
selection, *:selected { background: @green; color: @bg; }
tooltip, tooltip * { background: @raised; color: @fg; border-radius: 0; }
"""
CSS += """
/* ── 애플 느낌: 둥근 카드 · 세그먼트 탭 · 알약 버튼 · 배지 */
.card { background: alpha(white, 0.025); border: none; border-radius: 12px; padding: 0 22px 4px 22px; margin-bottom: 26px; }
.card .thead { border-bottom: 1px solid alpha(white, 0.06); padding: 14px 0 10px 0; font-weight: 500; font-size: 10px;
               letter-spacing: 1px; color: @faint; }
.card .trow { border-bottom: 1px solid alpha(white, 0.035); padding: 14px 0; }
.card .key { font-weight: 600; }
.card .carver { font-weight: 400; font-size: 12px; color: @fg; }
.why { color: @mutedfg; font-size: 12px; }
.h2 { font-size: 20px; font-weight: 700; color: @fg; margin: 4px 0 12px 2px; }
.hometabs { background: @surface; border-radius: 10px; padding: 3px; border: 1px solid alpha(white, 0.06); }
.hometabs button { border-radius: 8px; border: none; padding: 5px 26px; min-height: 0; color: @fg2; }
.hometabs button:checked { background: @raised; color: @fg; border: none; box-shadow: 0 1px 4px alpha(black, 0.6); }
.act { border-radius: 8px; }
.pill { background: @fg; color: #000000; border: none; border-radius: 999px; font-weight: 600; min-width: 72px; }
.pill:hover { background: #FFFFFF; color: #000000; box-shadow: 0 0 0 4px alpha(white, 0.12); }
.pill.blocked { background: transparent; color: @mutedfg; border: 1px solid alpha(white, 0.10); }
.badge { color: @mutedfg; font-weight: 500; font-size: 12px; }
.badge.ok { color: #FFFFFF; } .badge.warn { color: @amber; } .badge.bad { color: @red; }
.liverow { border-left: none; border-radius: 10px; padding-left: 10px; padding-right: 10px; }
.liverow.liverun { background: alpha(white, 0.06); }
.liverow.livelast { opacity: 0.6; }
.statusbar, .sidebar { background: alpha(@surface, 0.92); }
"""
CSS = "".join(f"@define-color {k} {v};\n" for k, v in T.items()) + CSS
DOT = os.path.join(HERE, "assets", "dot.png")
if os.path.exists(MARK):  # 42dot 심볼을 본문 오른쪽 아래 배경에 은은하게 — 표 · 버튼은 그 위에 그대로
    # 그라데이션 대신 미리 그린 이미지만: CSS 그라데이션은 다시 그릴 때마다 계산돼 쉬는 동안에도 CPU 를 9% 먹었다
    CSS += ('.mainnb > stack { background-color: @bg; background-image: url("%s"), url("%s");'
            ' background-size: auto, auto; background-repeat: no-repeat, repeat;'
            ' background-position: 96%% 94%%, 0 0; }\n'  # dot 격자 = 42dot 의 'dot'
            '.splash { background-image: url("%s"); background-size: 900px auto; background-repeat: no-repeat;'
            ' background-position: center; }\n'
            % (GLib.filename_to_uri(MARK), GLib.filename_to_uri(DOT), GLib.filename_to_uri(MARK)))

PALETTE = ["#0A0A0A", "#FF4D4D", "#39FF6A", "#FFB020", "#4FC3F7", "#C792EA", "#2EE6D6", "#7FD68F",
           "#2C6236", "#FF7070", "#7CFF9C", "#FFCB5C", "#81D4FA", "#DDB3FF", "#6FF5E8", "#B8F5C4"]
TAG = {"ok": "[ OK ]", "fail": "[FAIL]", "warn": "[WARN]", "wait": "[WAIT]", "info": "[ ·· ]"}
SPIN = "|/-\\"
CHIP = {"run": "진행 중", "ok": "완료", "fail": "실패", "wait": "입력 대기", "stop": "중단됨"}
STATES = ("ok", "warn", "bad", "off", "info")


def animations_on():
    return Gtk.Settings.get_default().get_property("gtk-enable-animations")  # 시스템 '애니메이션 줄이기' 존중


def icon(name, color=None, size=16):
    """Lucide SVG → Gtk.Image. currentColor 를 토큰 색으로 바꿔 그린다. 없으면 빈 이미지."""
    try:
        with open(os.path.join(HERE, "assets", "icons", name + ".svg"), "rb") as f:
            data = f.read().replace(b"currentColor", (color or T["mutedfg"]).encode())
        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.set_size(size, size)
        loader.write(data)
        loader.close()
        return Gtk.Image.new_from_pixbuf(loader.get_pixbuf())
    except (OSError, GLib.Error):
        return Gtk.Image()


def rgba(hexstr):
    c = Gdk.RGBA()
    c.parse(hexstr)
    return c


def css(widget, *classes):
    for c in classes:
        widget.get_style_context().add_class(c)
    return widget


def restyle(widget, cls, choices):
    ctx = widget.get_style_context()
    for c in choices:
        ctx.remove_class(c)
    if cls:
        ctx.add_class(cls)


def label(text, *classes, xalign=0, **kw):
    return css(Gtk.Label(label=text, xalign=xalign, **kw), *classes)


def version_sort_key(value):
    return tuple((1, int(part)) if part.isdigit() else (0, part.casefold())
                 for part in re.split(r"(\d+)", value) if part)


_CATALOG = None


def catalog(fresh=False, reload=False):
    """xp2console catalog: PC 전체에서 찾은 업데이트 파일 [(장비, 버전, 경로)] — 폴더 구조와 무관 (CLI 와 같은 규칙).
    fresh: PC 를 다시 스캔 (느림) · reload: CLI 캐시만 다시 읽음 (빠름)"""
    global _CATALOG
    if fresh or reload or _CATALOG is None:
        env = dict(os.environ, XP2_FRESH="1") if fresh else None
        try:
            res = subprocess.run([CLI, "catalog"], capture_output=True, text=True, errors="replace", timeout=60, env=env)
        except (OSError, subprocess.SubprocessError):
            res = None
        if res is not None and res.returncode == 0:
            _CATALOG = [tuple(line.split("\t")) for line in res.stdout.splitlines() if line.count("\t") == 2]
        elif _CATALOG is None:
            _CATALOG = []  # 스캔 실패 · 시간 초과 — 이전 목록이 있으면 그대로 둔다
    return _CATALOG


def package_versions(device, fresh=False):
    """그 장비의 업데이트 파일이 있는 버전들 (오래된 것 → 최신)."""
    return sorted({v for d, v, _ in catalog(fresh) if d == device and v}, key=version_sort_key)


def display_version(version):
    if not version:
        return "—"
    return version if version.lower().startswith("v") else f"v{version}"


def installed_versions(path=None):
    try:
        with open(path or VER_FILE) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}  # 깨진 파일(목록 등)이면 새로


def save_installed(device, version, path=None):
    """성공한 업데이트의 버전을 기록 — 다음 LIVE UPDATES 의 PREV VER 로 보인다."""
    path = path or VER_FILE
    data = installed_versions(path)
    data[device] = version
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(data, f)
    os.replace(path + ".tmp", path)


HISTORY_FILE = os.path.join(os.path.dirname(LOG_DIR), "history.tsv")  # 업데이트 결과 한 줄씩: 시각 · 장비 · 버전 · 결과 · 걸린 초 · 이유


def save_history(device, version, result, seconds, why="", path=None):
    path = path or HISTORY_FILE
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            f.write("\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), device, version or "", result, str(int(seconds)),
                               re.sub(r"\s+", " ", why or "")]) + "\n")
    except OSError as error:
        GLib.warning(f"history.tsv: {error}")


def device_name(device):
    return DEVICE_NAMES.get(device, device)


def fade_in(widget, ms=180):
    """페이지 전환 페이드인."""
    if not animations_on():
        widget.set_opacity(1)
        return
    start = time.monotonic()
    widget.set_opacity(0)

    def step():
        t = min(1.0, (time.monotonic() - start) * 1000 / ms)
        widget.set_opacity(1 - (1 - t) ** 3)  # ease-out cubic
        return t < 1
    GLib.timeout_add(16, step)


class Dropdown(Gtk.MenuButton):
    """커스텀 드롭다운: 버튼 + 어두운 팝오버 목록 (기본 콤보 목록은 테마에 따라 흰 바탕 · 흰 글자로 안 보임).
    ComboBoxText 와 같은 remove_all · append · set_active_id · get_active_id · 'changed' 만 쓴다."""
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, **kw):
        super().__init__(**kw)
        css(self, "ddbtn")
        self.items, self.active = [], None
        box = Gtk.Box(spacing=8)
        self.lab = label("—")
        box.pack_start(self.lab, True, True, 0)
        box.pack_end(Gtk.Image.new_from_icon_name("pan-down-symbolic", Gtk.IconSize.MENU), False, False, 0)
        self.add(box)
        self.pop = css(Gtk.Popover(relative_to=self, position=Gtk.PositionType.BOTTOM), "ddpop")
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.pop.add(self.list)
        self.set_popover(self.pop)

    def _render(self):
        for child in self.list.get_children():
            child.destroy()
        for vid, text in self.items:
            on = vid == self.active
            b = css(Gtk.Button(label=("✓  " if on else "    ") + text, relief=Gtk.ReliefStyle.NONE), "dditem", *(["on"] if on else []))
            b.get_child().set_xalign(0)
            b.connect("clicked", self._pick, vid)
            self.list.pack_start(b, False, False, 0)
        self.list.show_all()
        self.lab.set_text(dict(self.items).get(self.active, "—"))

    def _pick(self, _b, vid):
        self.pop.popdown()
        self.set_active_id(vid)

    def remove_all(self):
        self.items, self.active = [], None
        self._render()

    def append(self, vid, text):
        self.items.append((vid, text))
        self._render()

    def set_active_id(self, vid):
        self.active = vid if vid in dict(self.items) else None
        self._render()
        self.emit("changed")

    def get_active_id(self):
        return self.active


class Gauge(Gtk.ProgressBar):
    """결정형이면 목표값까지 부드럽게 따라가고, 미정이면 펄스."""

    def __init__(self, *classes):
        super().__init__()
        css(self, *classes)
        self.target, self.pulsing = 0.0, False
        self.set_pulse_step(0.06)
        self.alive, self.timer = True, None
        self.connect("destroy", lambda *_: setattr(self, "alive", False))

    def _run(self):  # 움직일 때만 타이머 — 쉬는 게이지는 다시 그리지 않는다
        if self.alive and not self.timer:
            self.timer = GLib.timeout_add(30, self._tick)

    def set_target(self, f):
        self.pulsing, self.target = False, max(0.0, min(1.0, f))
        self._run()

    def pulse_mode(self):
        self.pulsing = True
        self._run()

    def _tick(self):
        if self.pulsing:
            if animations_on():
                self.pulse()
        else:
            cur = self.get_fraction()
            nxt = self.target if not animations_on() or abs(self.target - cur) < 0.002 else cur + (self.target - cur) * 0.18
            self.set_fraction(nxt)
            if nxt == self.target:
                self.timer = None
                return False
        if not self.alive:  # 탭을 닫아 위젯이 파괴되면 타이머 종료
            self.timer = None
        return self.alive


def kill_tree(pid):
    """작업(script)과 그 아래 프로세스 전부에 SIGTERM — 창을 닫았는데 플래시가 몰래 계속되지 않게."""
    kids = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                with open(f"/proc/{entry}/stat") as f:
                    ppid = int(f.read().rsplit(")", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                continue
            kids.setdefault(ppid, []).append(int(entry))
    todo, tree = [pid], []
    while todo:
        p = todo.pop()
        tree.append(p)
        todo.extend(kids.get(p, []))
    for p in tree:  # 부모부터 — 다음 단계(다음 플래시 명령)로 넘어가지 못하게
        try:
            os.kill(p, signal.SIGTERM)
        except OSError:  # 이미 끝났거나 root(sudo) 프로세스
            pass


def count_fastboot(path):
    """ff_all.sh 의 fastboot 기록 횟수 ≈ 진행률 분모."""
    try:
        text = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return None
    n = len(re.findall(r"^\s*fastboot flash ", text, re.M))
    # shortcut: GPT 루프(partition:$i, LUN 0..7 중 LUN3 제외)만 7회로 보정 — 스크립트 구조가 바뀌면 오차, 진행률은 완료 전 97%에서 멈춤
    if "partition:$i" in text:
        n += 6
    return n or None


class Step:
    """타임라인 한 줄: 상태 태그 · 제목 · 상세 · (진행 중이면) 게이지 · 시각."""

    def __init__(self, title, state):
        self.row = Gtk.ListBoxRow(activatable=False, selectable=False)
        self.box = css(Gtk.Box(spacing=16), "step")
        self.tag = label("", "tag", valign=Gtk.Align.START)
        self.tag.set_width_chars(6)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, valign=Gtk.Align.START)
        self.title = label(title, "steptitle")
        self.detail = label("", "stepdetail")
        for lab in (self.title, self.detail):
            lab.set_ellipsize(Pango.EllipsizeMode.END)
        self.detail.set_no_show_all(True)
        self.bar = Gauge("thin", "run")
        self.bar.set_no_show_all(True)
        self.meta = label("", "stepdetail")  # 단계 45% · 남음 ~2:10
        self.meta.set_no_show_all(True)
        col.pack_start(self.title, False, False, 0)
        col.pack_start(self.detail, False, False, 0)
        col.pack_start(self.bar, False, False, 2)
        col.pack_start(self.meta, False, False, 0)
        self.box.pack_start(label(time.strftime("%H:%M:%S"), "steptime", valign=Gtk.Align.START), False, False, 0)
        self.box.pack_start(self.tag, False, False, 0)
        self.box.pack_start(col, True, True, 0)
        self.row.add(self.box)
        self.row.show_all()
        self.frame = 0
        self.set(state)

    def set(self, state, detail=None):
        was_run = getattr(self, "state", None) == "run"
        self.state = state
        restyle(self.tag, state, ("run",) + tuple(TAG))
        restyle(self.box, "run" if state == "run" else None, ("run",))
        if state == "run":
            self.bar.pulse_mode()
            self.bar.show()
            self.spin()
            if not was_run:
                GLib.timeout_add(120, self.spin)
        else:
            self.tag.set_text(TAG[state])
            self.bar.hide()
            self.meta.hide()
        if detail and detail != self.title.get_text():
            self.detail.set_text(detail)
            self.detail.show()

    def spin(self):
        if self.state != "run":
            return False
        self.tag.set_text(f"[ {SPIN[self.frame % 4]}  ]")
        self.frame += 1
        return True


class Job(Gtk.Box):
    """작업 하나: 진행 현황(KPI · 전체 게이지 · 타임라인) + (접힌) 상세 로그/입력 터미널."""

    def __init__(self, app, title, cmd, total=None, target_version=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.app, self.name = app, title
        self.display_name = device_name(title)
        self.target_version = target_version
        car = getattr(app, "car", {}).get(CAR_KEYS.get(title))
        self.prev_version = short_ver(car) if car else installed_versions().get(title)  # 차량에서 읽은 값 우선
        self.mirror = cmd in MIRROR
        self.console = cmd in CONSOLE  # 대화형 콘솔: 타임라인 대신 출력 창 + 매 프롬프트마다 입력 바
        self.update = not (self.mirror or self.console or cmd == "vlan")  # 도구가 아닌 실제 업데이트
        self.running, self.cur, self.waiting = True, None, None
        self.closed = False
        self.input_secret = False
        self.asked = self.answered = ""
        self.pid = None  # 이미 답한 프롬프트 줄을 다시 묻지 않게
        self.explicit_pct = None
        self.stage, self.sub_units = None, 0  # stage: xp2console [Step i/N] — 전체 = 단계 예상 시간 비중 (Plan)
        self.plan = Plan(DUR_FILE, title)
        self.last_fail = None
        self.left = None  # 전체 남은 초 (모르면 None)
        command_args = shlex.split(cmd)
        if not command_args:
            raise ValueError("실행 명령이 비어 있습니다.")
        self.command = shlex.join([CLI, *command_args])
        version_prefix = f"VER={target_version} " if target_version else ""
        self.last_input = f"$ {version_prefix}{self.command}"
        self.counts = {"steps": 0, "ok": 0, "fail": 0}
        self.total, self.units = total, 0   # 진행률: 끝난 단위 수 / 전체 (모르면 펄스)
        self.start = time.time()
        self.last_data, self.last_line, self.offset = time.time(), "", 0
        self.feed = LineFeed()
        os.makedirs(LOG_DIR, mode=0o700, exist_ok=True)
        stamp = f"{time.strftime('%Y%m%d_%H%M%S')}_{time.time_ns()}"
        self.log = os.path.join(LOG_DIR, f"{stamp}_{command_args[0]}.log")
        try:
            os.chmod(LOG_DIR, 0o700)  # 로그에 장비 출력이 남으므로 본인만
            os.close(os.open(self.log, os.O_CREAT | os.O_WRONLY, 0o600))  # script 가 이 권한(600) 그대로 이어 씀
        except OSError as error:  # 권한을 못 바꿔도 작업은 진행 (script 가 로그를 새로 만든다)
            print(f"xp2console: 로그 권한 설정 실패: {error}", file=sys.stderr)
        self.ended = None  # 끝난 시각 — 오른쪽 아래 패널에 잠시 남겨 둠
        self.secrets = set()  # 이번 작업에서 입력한 비밀번호 — 메모리에만, 화면·로그에서 가림

        # ── 머리말: 제목 · 상태 칩 · KPI · 전체 게이지 · 최근 출력
        head = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12), "jobhead")
        top = Gtk.Box(spacing=14)
        top.pack_start(label(self.display_name, "jobtitle"), False, False, 0)
        self.chip = css(Gtk.Label(label=CHIP["run"], valign=Gtk.Align.CENTER), "state", "run")
        top.pack_start(self.chip, False, False, 0)
        if target_version:
            top.pack_start(label(f"TARGET  {display_version(target_version)}", "targetver"), False, False, 0)
        logbtn = css(Gtk.Button(label="log", image=icon("file-text", T["fg2"], 14), always_show_image=True), "act")
        logbtn.set_valign(Gtk.Align.CENTER)
        logbtn.set_tooltip_text(self.log)
        logbtn.connect("clicked", self.open_log)
        top.pack_end(logbtn, False, False, 0)
        head.pack_start(top, False, False, 0)
        self.started = time.strftime("%H:%M:%S")

        prog = Gtk.Box(spacing=18)
        self.bigpct = label("—", "bigpct")
        self.bigpct.set_width_chars(5)
        self.gauge = Gauge("run", "big")
        self.gauge.set_valign(Gtk.Align.CENTER)
        self.gauge.pulse_mode()
        self.pct = label("", "pct", xalign=1)
        self.pct.set_width_chars(14)
        prog.pack_start(self.bigpct, False, False, 0)
        prog.pack_start(self.gauge, True, True, 0)
        prog.pack_start(self.pct, False, False, 0)
        head.pack_start(prog, False, False, 0)
        kpis = Gtk.Box()
        self.kpi = {}
        for cap in ("경과", "남은 시간", "완료 예정", "단계", "결과", "시작"):
            k = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2), "kpi")
            k.pack_start(label(cap, "kpicap"), False, False, 0)
            self.kpi[cap] = label("—", "kpival")
            k.pack_start(self.kpi[cap], False, False, 0)
            kpis.pack_start(k, False, False, 0)
        head.pack_start(kpis, False, False, 0)

        self.now = label("", "jobnow")
        self.now.set_ellipsize(Pango.EllipsizeMode.END)
        head.pack_start(self.now, False, False, 0)
        self.done_art = label(DONE_ART, "doneart")
        self.done_art.set_no_show_all(True)  # 업데이트 성공 때만 보임
        head.pack_start(self.done_art, False, False, 0)
        self.pack_start(head, False, False, 0)

        # ── 진행 현황 타임라인
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.add(self.list)
        if self.console:  # 콘솔 출력은 읽기 전용 창으로 (입력은 아래 입력 바)
            self.out = css(Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                        wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=28, top_margin=12), "console")
            self.scroll.remove(self.list)
            self.scroll.add(self.out)
        if not self.mirror:
            self.pack_start(self.scroll, True, True, 0)

        # ── 작업용 pty: 화면에는 보이지 않는다. 출력은 로그 파일(log 버튼)로, 입력은 아래 입력 바로만
        self.term = Vte.Terminal()
        self.term.set_font(Pango.FontDescription.from_string("Noto Sans Mono CJK KR 10"))
        self.term.set_colors(rgba(T["fg"]), rgba(T["surface"]), [rgba(c) for c in PALETTE])
        self.term.set_scrollback_lines(20000)
        self.term.connect("child-exited", self.on_exit)
        if self.mirror:  # 화면 그대로 (버전 표 · 색 · 줄 맞춤)
            self.pack_start(self.term, True, True, 0)
        else:
            self.term.set_no_show_all(True)
            self.pack_end(self.term, False, False, 0)
        # 입력 대기 → 화면의 선택지를 버튼으로, 선택지가 없으면 값 입력 필드로
        self.inbar = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "inbar")
        self.inbar.set_no_show_all(True)
        self.pack_end(self.inbar, False, False, 0)
        self.recent = []

        self.add_step(f"실행 명령 · {self.last_input}", "info", unit=False)
        self.now.set_text(self.last_input)
        child_env = {k: v for k, v in os.environ.items() if k != "COLUMNS"}
        if target_version:
            child_env["VER"] = target_version
            child_env["XP2_UPDATE_CONFIRMED"] = "1"
        env = [f"{k}={v}" for k, v in child_env.items()] + ["TERM=xterm-256color", "BI_INLINE=1"]
        # script: 작업에 진짜 pty 를 주면서(-q 조용히, -f 즉시 기록, -e 종료코드 전달) 로그 파일로 남긴다
        argv = ["script", "-qfec", self.command, self.log]
        self.term.spawn_async(Vte.PtyFlags.DEFAULT, HERE, argv, env, GLib.SpawnFlags.SEARCH_PATH,
                              None, None, -1, None, self.on_spawn, None)
        GLib.timeout_add(200, self.poll)
        GLib.timeout_add(1000, self.tick)
        self.tick()

    # ── 진행률
    def progress(self):
        if self.stage:
            i, n = self.stage
            if self.explicit_pct is not None:
                sub = self.explicit_pct / 100.0
            else:  # IVI ff_all.sh: fastboot 기록 수 / 전체 · CWC nand: 파일 수 / 전체
                sub = min(self.sub_units / self.total, 1.0) if self.total else None
            s, f, step_left, self.left, guess = self.plan.estimate(sub, time.time())
            if self.cur and self.cur.state == "run" and (sub is not None or step_left is not None):
                self.cur.bar.set_target(s)  # 단계마다 자기 진행바 (실제 진행, 없으면 지난 기록 대비 시간)
                left = "" if step_left is None else (" · 곧 끝남" if step_left < 1 else f" · 남음 ~{clock(step_left)}")
                self.cur.meta.set_text(f"단계 {int(s * 100)}%{' (예상)' if guess else ''}{left}")
                self.cur.meta.show()
            f = min(f, 0.97 if self.running else 1.0)
            self.gauge.set_target(f)
            self.pct.set_text(f"{i}/{n} 단계  {int(f * 100)}%")
        elif self.explicit_pct is not None:
            f = self.explicit_pct / 100.0
            if self.cur:
                self.cur.bar.set_target(f)
            self.gauge.set_target(f)
            self.left = eta(time.time() - self.start, f)
            self.pct.set_text(f"{int(round(self.explicit_pct))}%")
        elif self.total:
            f = min(self.units / self.total, 0.97 if self.running else 1.0)
            self.gauge.set_target(f)
            self.pct.set_text(f"{min(self.units, self.total)}/{self.total}  {int(f * 100)}%")
        else:
            self.gauge.pulse_mode()
            self.pct.set_text(f"step {self.counts['steps'] - 1}")
        self.app.sync_job(self)

    def step_text(self):
        """홈 표 CURRENT STEP 한 줄: 지금 무슨 작업 중인지 (단계 · 입력 대기 · 결과)."""
        if not self.running:
            chip = self.chip.get_text()
            return "완료" if chip == CHIP["ok"] else "중단됨" if chip == CHIP["stop"] else f"실패 · {self.last_fail or '작업 탭 로그 확인'}"
        if self.waiting:
            return "입력 대기 · 작업 탭에서 선택"
        if self.cur and self.cur.state == "run":
            m = re.match(r"Step (\d+)(?:/(\d+))? · (.+)", self.cur.title.get_text())
            if m:
                return f"{m[1]}{'/' + m[2] if m[2] else ''} 단계 · {m[3]} 진행 중"
            return f"{self.cur.title.get_text()} 진행 중"
        return "준비 중"

    def eta_text(self):
        """홈 표 진행률 아래 한 줄: 남은 시간 · 완료 예정 시각 (끝나면 걸린 시간)."""
        if not self.running:
            return f"{clock((self.ended or time.time()) - self.start)} 걸림"
        if self.left is None:
            return "남은 시간 계산 중"
        return f"남은 ~{clock(self.left)} · {time.strftime('%H:%M', time.localtime(time.time() + self.left))} 완료 예정"

    def pct_text(self):
        """홈 표 PROGRESS: 숫자 % 만."""
        m = re.search(r"(\d+)%", self.pct.get_text())
        return f"{m[1]}%" if m else ("진행 중" if self.running else "—")

    def count(self, state, delta=1):
        if state in ("ok", "fail"):
            self.counts[state] += delta

    def add_step(self, title, state, unit=True):
        st = Step(title, state)
        st.row.set_opacity(0)
        self.list.add(st.row)
        fade_in(st.row, 220)
        self.counts["steps"] += 1
        self.count(state)
        if unit and state != "run" and state != "wait":
            self.units += 1  # 독립 결과 줄(PING 대상 등)은 바로 한 단위
        GLib.idle_add(self.scroll_end)
        return st

    def scroll_end(self):
        adj = self.scroll.get_vadjustment()
        adj.set_value(adj.get_upper())
        return False

    def finish(self, step, state, detail=None):
        self.count(step.state, -1)
        if step.state == "run":
            self.units += 1  # 진행 중이던 단계가 끝나면 한 단위
        step.set(state, detail)
        self.count(state)

    def finish_cur(self, state, detail=None):
        if self.cur:
            self.finish(self.cur, state, detail)
            self.cur = None

    def handle(self, line):
        ev = classify(line)
        if ev and ev[0] == "total":  # 이 단계의 항목 수 → 단계 진행바 분모
            self.total, self.sub_units = int(ev[1]), 0
            self.progress()
            return
        if ev and ev[0] == "sub":  # 단계 안 항목 하나 끝 (nand 파일)
            self.sub_units += 1
            if self.cur:
                self.cur.set("run", f"{self.sub_units}/{self.total or '?'}  {ev[1]}")
            self.now.set_text(f"$ {ev[1]}")
            self.progress()
            return
        if ev and ev[0] == "cmd":  # 실제로 실행된 명령 — 타임라인 · 머리말 · 홈 표 LAST COMMAND 에 바로
            self.last_input = f"$ {ev[1]}"
            self.add_step(self.last_input, "info", unit=False)
            self.now.set_text(self.last_input)
            self.app.sync_job(self)
            return
        m = re.search(r"단계 (\d+) / (\d+)", clean(line))  # setup 스크립트는 전체 단계 수를 알려준다
        if m:
            self.total, self.units = int(m[2]), int(m[1]) - 1
        step = re.search(r"\[Step\s*(\d+)(?:\s*/\s*(\d+))?\]", clean(line), re.I)
        if step and step[2]:
            self.stage, self.sub_units, self.explicit_pct = (int(step[1]), int(step[2])), 0, None
            self.plan.stage(int(step[1]), int(step[2]), time.time())
        elif step and not self.stage:
            step_no = int(step[1])
            if self.total is None or step_no > self.total:
                self.total = step_no
            self.units = max(0, step_no - 1)
        pct = None if step and step[2] else percentage(line)
        if pct is not None:
            self.explicit_pct = pct
        if not ev:
            self.app.sync_job(self)
            return
        kind, text = ev
        if kind == "step" and self.stage and not (step and step[2]):
            self.sub_units += 1
        if kind == "step":
            self.finish_cur("ok")
            self.cur = self.add_step(text, "run")
        elif kind in ("ok", "fail"):
            if kind == "fail":
                self.last_fail = text  # 실패하면 Terminal 에 이 이유를
            if self.cur:
                self.finish_cur(kind, text)
            else:
                self.add_step(text, kind)
        elif kind in ("row_ok", "row_fail"):
            self.add_step(text, kind[4:])
        elif kind == "warn":
            self.add_step(text, "warn", unit=False)
        elif self.cur:
            self.cur.set("run", text)
        self.now.set_text(f"$ {text}")
        self.last_line = text
        self.progress()

    def set_chip(self, state, text=None):
        self.chip.set_text(text or CHIP[state])
        restyle(self.chip, state, CHIP)
        restyle(self.gauge, {"run": "run", "wait": "run", "fail": "fail"}.get(state), ("run", "fail"))
        self.app.sync_job(self)

    def poll(self):
        try:
            return self._poll()
        except Exception as error:  # noqa: BLE001 — 한 줄 처리 오류로 작업 화면 전체가 멈추지 않게
            GLib.warning("job poll failed: %r" % (error,))
            return self.running and not self.closed

    def _poll(self):
        """로그 파일의 새 출력 → 단계 갱신. 줄바꿈 없이 멈춘 출력은 입력 대기로 본다."""
        if self.app.closing or self.closed:
            return False
        try:
            with open(self.log, "rb") as f:
                f.seek(self.offset)
                data = f.read()
                self.offset = f.tell()
        except OSError:
            data = b""
        if data:
            self.last_data = time.time()
            text = mask(data.decode("utf-8", "replace"), self.secrets)
            if "\x1b[2J" in text:
                self.recent.clear()  # 화면 지움 = 새 메뉴
                if self.console:
                    self.out.get_buffer().set_text("")
            lines = self.feed.feed(text)
            if self.console:
                self.console_out(lines)
            self.recent = (self.recent + [clean(l) for l in lines])[-40:]
            if lines and self.waiting:
                self.end_wait()
            for line in lines:
                self.handle(line)
            p = clean(self.feed.partial())
            if p:
                pct = percentage(p)
                if pct is not None:
                    self.explicit_pct = pct
                    self.progress()
                    self.now.set_text(f"$ {p}")
                    self.app.sync_job(self)
        elif self.running and not self.waiting and time.time() - self.last_data > 0.8:
            p = clean(self.feed.partial())
            last = self.recent[-1] if self.recent else ""
            if not p and last.strip() != self.answered and re.search(r"[?:>]\s*$", last) and time.time() - self.last_data > 2:
                p = last.strip()  # 줄바꿈으로 끝나는 프롬프트도 입력 대기로 (터미널 없이 입력할 길이 이것뿐)
            auto = auto_answer(self.recent, p) if p else None
            if auto:  # 확인용 질문은 앱이 답한다 — 사람에게는 업데이트 선택 · 비밀번호만
                try:
                    self.term.feed_child((auto[0] + "\r").encode("utf-8"))
                except GLib.Error:
                    auto = None
                else:
                    self.last_data = time.time()
                    self.last_input = f"자동 응답 · {auto[1]}"
                    self.add_step(self.last_input, "info", unit=False)
                    self.app.sync_job(self)
            if p and not auto and is_input_prompt(self.recent, p):
                text = p if re.search(r"[0-9A-Za-z가-힣]", p) else self.last_line  # └─# · ❯ 같은 기호만 있으면 앞 줄
                text = re.sub(r"\s*[\[(]\s*[yY]\s*/\s*[nN]\s*[\])]:?", "", text)  # 단계 제목에선 [y/N] 생략
                kind = "연결 대기" if re.search(r"연결|connect|JTAG", text, re.I) else "입력 대기"  # 케이블·장치 vs 값·선택
                self.waiting = self.add_step(f"{kind} — {text}", "wait")
                self.plan.hold(time.time())  # 사람이 입력하는 시간은 단계 예상 시간에서 뺀다
                self.now.set_text(f"대기: {text}")
                self.set_chip("wait")
                self.asked = p.strip()
                hide = secret(self.recent, p)
                self.show_inbar(text, [] if self.console else options(self.recent, p), hide)  # 콘솔은 항상 값 입력  # 선택지 없으면 값 입력 필드(sudo 비밀번호 등)
                self.app.sync_job(self)
        self.tick()
        return self.running

    def console_out(self, lines):
        buf = self.out.get_buffer()
        for line in lines:
            t = clean(line)
            if not re.search(r"COMMAND_EXIT_CODE=|^(?:Script|스크립트) (?:started|done|시작|끝남)", t):
                buf.insert(buf.get_end_iter(), t + "\n")
        GLib.idle_add(self.scroll_end)

    def show_inbar(self, prompt, opts, hide=False):
        """선택지를 장비 화면과 같은 표로: 머리줄 · 행(키 · 이름 · 오른쪽 버튼) · 1px 구분선."""
        for c in self.inbar.get_children():
            c.destroy()
        menu = bool(opts) and opts[0][0] not in ("y", "")  # y/N 확인 · Enter 가 아니면 메뉴
        head = css(Gtk.Box(), "thead")
        for w, text in ((60, "KEY" if opts else "INPUT"), (0, "SELECT" if menu else re.sub(r"\s*[\[(]\s*[yY]\s*/\s*[nN]\s*[\])]", "", prompt)[:60])):
            lab = label(text)
            lab.set_ellipsize(Pango.EllipsizeMode.END)
            if w:
                lab.set_size_request(w, -1)
            head.pack_start(lab, not w, not w, 0)
        self.inbar.pack_start(head, False, False, 0)
        tip = hint(self.recent, prompt)
        if tip:
            self.inbar.pack_start(label(f"› {tip}", "inhint"), False, False, 0)
        self.input_secret = hide
        for key, name in opts:
            row = css(Gtk.Box(), "trow")
            k = label(key or "↵", "hint")
            k.set_size_request(60, -1)
            row.pack_start(k, False, False, 0)
            n = label(name, *(("key",) if name in ("Start", "Stop", "Yes", "No") else ()))
            n.set_ellipsize(Pango.EllipsizeMode.END)
            row.pack_start(n, True, True, 0)
            act = {"Start": ("start", "start"), "Stop": ("stop", "stop"),
                   "Yes": ("yes", "start"), "No": ("no", "stop")}.get(name, ("select", None))
            b = css(Gtk.Button(label=act[0]), "act", *((act[1],) if act[1] else ()))
            b.set_valign(Gtk.Align.CENTER)
            b.set_tooltip_text(f"입력: {key or 'Enter'}")
            b.connect("clicked", lambda _b, kk=key, nn=name: self.send(kk, f"{kk or 'Enter'} ({nn})"))
            row.pack_end(b, False, False, 0)
            self.inbar.pack_start(row, False, False, 0)
        field = None
        if not opts:  # 자유 입력: 비밀번호는 가려서(로그에도 남지 않음 — sudo 가 에코를 끈다)
            secret = hide
            row = css(Gtk.Box(spacing=12), "trow")
            field = css(Gtk.Entry(visibility=not secret, hexpand=True), "field")
            field.set_placeholder_text("password" if secret else "value")
            if secret:
                field.set_input_purpose(Gtk.InputPurpose.PASSWORD)
            field.connect("activate", lambda e: self.send(e.get_text()))
            b = css(Gtk.Button(label="enter"), "act", "start")
            b.set_valign(Gtk.Align.CENTER)
            b.connect("clicked", lambda *_: self.send(field.get_text()))
            row.pack_start(field, True, True, 0)
            row.pack_end(b, False, False, 0)
            self.inbar.pack_start(row, False, False, 0)
        self.inbar.foreach(lambda w: w.show_all())
        self.inbar.show()  # no_show_all 이라 show_all() 은 무시됨
        fade_in(self.inbar, 160)
        if field:
            GLib.idle_add(field.grab_focus)

    def hide_inbar(self):
        self.inbar.hide()

    def open_log(self, *_):
        try:
            opened = Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(self.log), None)
        except GLib.Error as error:
            self.app.alert("로그를 열 수 없습니다", error.message)
            return
        if not opened:
            self.app.alert("로그를 열 수 없습니다", self.log)

    def end_wait(self):
        """입력 대기 단계를 끝냄 — 답한 뒤 줄바꿈 없이 다음 프롬프트만 와도 다시 감지되게"""
        self.hide_inbar()
        self.count(self.waiting.state, -1)
        self.waiting.set("ok")
        self.count("ok")
        self.waiting = None
        self.plan.release(time.time())
        self.set_chip("run")

    def send(self, key, display=None):
        if not self.running or not self.inbar.get_visible():
            return
        if self.input_secret:
            shown = "입력: 비밀번호 (가림)"
            if key:
                self.secrets.add(key)
        else:
            shown = f"입력: {display or key or 'Enter'}"
            if key and not self.waiting and not display:
                shown = f"명령: {key}"
        try:
            self.term.feed_child((key + "\r").encode("utf-8"))
        except GLib.Error as error:
            self.app.alert("입력을 전송할 수 없습니다", error.message)
            return
        self.last_input = shown
        self.answered = self.asked
        if self.waiting:
            self.end_wait()
            self.last_data = time.time()
        self.add_step(shown, "info", unit=False)
        self.now.set_text(shown)
        self.app.sync_job(self)
        self.input_secret = False
        self.hide_inbar()

    def tick(self):
        if self.running and self.stage and not self.app.closing and not self.closed:
            self.progress()  # 실제 % 가 없는 단계는 시간이 흐르는 대로
        c, left = self.counts, self.left if self.running else None
        for cap, val in (("경과", clock((self.ended or time.time()) - self.start)),
                         ("남은 시간", f"~{clock(left)}" if left is not None else ("계산 중" if self.running else "—")),
                         ("완료 예정", time.strftime("%H:%M", time.localtime(time.time() + left)) if left is not None else "—"),
                         ("단계", str(c["steps"])), ("결과", f"성공 {c['ok']} · 실패 {c['fail']}"), ("시작", self.started)):
            self.kpi[cap].set_text(val)
        self.bigpct.set_text(self.pct_text() if self.pct_text().endswith("%") else "—")
        if self.running:
            self.app.sync_job(self)  # 홈 표의 남은 시간도 매초
        return self.running and not self.app.closing and not self.closed

    def on_spawn(self, _term, pid, err, *_):
        if self.app.closing or self.closed:
            return
        if pid != -1 and not err:
            self.pid = pid
            return
        self.running = False
        self.finish_cur("fail")
        self.add_step("spawn failed", "fail", unit=False).set("fail", err.message if err else "")
        self.set_chip("fail", f"{CHIP['fail']} · 실행 못 함")
        self.tick()
        self.app.refresh_status(force=True)

    def redact_log(self):
        """입력한 비밀번호가 터미널 에코로 로그에 남았으면 ****** 로 바꾼다."""
        if not self.secrets:
            return
        tmp = self.log + ".tmp"
        try:
            with open(self.log, "rb") as f:
                data = f.read()
            text = data.decode("utf-8", "surrogateescape")
            masked = mask(text, self.secrets)
            if masked == text:
                return
            # 새 파일에 쓴 뒤 교체 — 아직 쓰고 있는 script 가 있어도 기존 파일을 덮어쓰다 깨지지 않게 (권한 600 유지)
            fd = os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(masked.encode("utf-8", "surrogateescape"))
            os.replace(tmp, self.log)
        except (OSError, UnicodeError) as error:
            print(f"xp2console: 로그 비밀번호 가림 실패: {error}", file=sys.stderr)
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def on_exit(self, _term, status):
        if self.app.closing or self.closed:
            self.running = False
            self.redact_log()
            return
        self.running = False
        self.ended = time.time()
        self.hide_inbar()
        self.poll()
        self.redact_log()
        for line in self.feed.feed("\n"):
            self.handle(line)
        rc = os.waitstatus_to_exitcode(status) if status >= 0 else status
        if self.waiting:
            wait_state = "ok" if rc == 0 else "warn" if rc == 130 else "fail"
            self.waiting.set(wait_state)
            if wait_state in ("ok", "fail"):
                self.count(wait_state)
            self.waiting = None
        if rc == 0:
            self.plan.commit(time.time())  # 성공한 실행만 다음 예상 시간에 반영
            if self.target_version:
                self.prev_version = installed_versions().get(self.name)  # 이번 작업의 PREV 는 그대로 보이게
                try:
                    save_installed(self.name, self.target_version)
                except OSError as error:  # 기록 실패로 성공한 업데이트를 실패처럼 보이게 하지 않는다
                    GLib.warning(f"installed.json: {error}")
            self.left = 0
            self.finish_cur("ok")
            self.add_step("done", "ok", unit=False)
            self.set_chip("ok")
            self.gauge.set_target(1.0)
            self.pct.set_text("100%")
        elif rc == 130:   # Stop / 취소 — 아무것도 쓰지 않고 끝남
            self.finish_cur("warn")
            self.add_step("cancelled", "warn", unit=False)
            self.set_chip("stop")
        else:
            self.finish_cur("fail")
            self.add_step(f"exit {rc}", "fail", unit=False)
            self.set_chip("fail", f"{CHIP['fail']} · 종료 코드 {rc}")
            f = min(self.units / self.total, 1.0) if self.total and not self.stage else self.gauge.target
            self.gauge.set_target(f)
            self.pct.set_text(f"{int(f * 100)}%")
            self.pct.get_style_context().add_class("fail")
        if self.update and self.name in self.app.target_versions:  # 장비 업데이트만 (Ping · Version Check 같은 도구는 빼고)
            save_history(self.name, self.target_version, "완료" if rc == 0 else "중단" if rc == 130 else "실패",
                         self.ended - self.start, "" if rc in (0, 130) else self.last_fail or f"종료 코드 {rc}")
        if rc == 0:
            self.app.term_log("ok", self.display_name, "DONE", done_text(self.display_name, self.target_version, self.update, self.ended - self.start))
            if self.update:
                self.done_art.show()
                self.app.car_due = True  # 다음 점검 때 바뀐 차량 버전을 다시 읽는다
        elif rc == 130:
            self.app.term_log("warn", self.display_name, "STOPPED", "사용자가 중단")
        else:
            self.app.term_log("bad", self.display_name, "FAIL", self.last_fail or f"종료 코드 {rc}")
        self.tick()
        self.app.sync_job(self)
        self.app.kick()  # 작업이 바꾼 연결(VLAN 설정 · 재부팅 등)을 바로 · 몇 초 뒤까지 다시 점검
        if rc == 0 and not any(job.running for job in self.app.jobs()):
            self.app.ask_next_update(self.name)


class App(Gtk.Window):
    def __init__(self):
        super().__init__(title="XP2 Console")
        self.set_default_size(1240, 800)
        self.closing = False
        self.live_jobs = {}
        self.live_views = {}
        if os.path.exists(ICON):
            self.set_icon_from_file(ICON)  # 작업 표시줄 아이콘만 유지
        self.devviews = {}   # 장비 -> [(카드, 태그, 근거)]  사이드바 + 홈 타일
        self.buttons = {}    # 장비 -> [실행 버튼]
        self.dev_state = {}  # 장비 · NET -> (state, val, why) 마지막 점검 결과
        self.files = {}      # 장비 -> 선택 버전의 실행 파일 경로
        self.version_options = {}
        self.target_versions = {}
        self.live_vers = {}
        self.live_rows = {}
        self.car, self.car_rows, self.car_busy, self.car_due = {}, [], False, False
        self.combo_state, self.filling = {}, False
        self.log_seen, self.log_last = {}, {}
        self.scanning = False

        self.hb = Gtk.HeaderBar(show_close_button=True)
        self.hb.set_custom_title(Gtk.Box())  # 가운데 제목 대신 왼쪽 정렬 브랜드
        brand = Gtk.Box(spacing=10)
        if os.path.exists(LOGO):
            brand.pack_start(Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(LOGO, 54, -1)), False, False, 0)
        brand.pack_start(label("XP2 Console", "brand"), False, False, 0)
        self.ver = label("", "brandver")
        brand.pack_start(self.ver, False, False, 6)
        self.hb.pack_start(brand)
        rescan = css(Gtk.Button(label="Rescan", image=icon("refresh-cw", T["fg2"], 14), always_show_image=True), "act")
        rescan.set_valign(Gtk.Align.CENTER)
        rescan.connect("clicked", self.rescan)
        self.hb.pack_end(rescan)
        self.set_titlebar(self.hb)

        outer = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "main")
        self.intro = None
        stage = Gtk.Overlay()  # 시작할 때 같은 창 안에서 42dot 로고 + 준비 게이지 → 서서히 사라짐
        stage.add(outer)
        self.add(stage)
        if os.path.exists(LOGO):
            stage.add_overlay(self.build_intro())

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        overlay = Gtk.Overlay()
        overlay.add(root)
        split = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL, wide_handle=True)
        split.pack1(overlay, True, False)
        split.pack2(self.build_terminal(), False, True)
        outer.pack_start(split, True, True, 0)
        GLib.idle_add(lambda: (split.set_position(max(split.get_allocated_height() - 170, 200)), False)[1])  # 아래 약 8줄
        overlay.add_overlay(self.build_dock())
        root.pack_start(self.build_sidebar(), False, False, 0)
        self.nb = css(Gtk.Notebook(scrollable=True), "mainnb")  # 배경 심볼은 이 영역에만 (Terminal 제외)
        self.nb.append_page(self.build_home(), Gtk.Label(label="Home"))
        self.nb.connect("switch-page", lambda _nb, page, _n: (fade_in(page), GLib.idle_add(lambda: self.update_dock() and False)))
        root.pack_start(self.nb, True, True, 0)

        bar = css(Gtk.Box(spacing=24), "statusbar")
        self.sb_left, self.sb_right = label(""), label("", xalign=1)
        bar.pack_start(self.sb_left, True, True, 0)
        bar.pack_end(self.sb_right, False, False, 0)
        outer.pack_end(bar, False, False, 0)

        self.connect("delete-event", self.on_delete)
        self.connect("destroy", self.on_destroy)
        self.pending, self.kicks, self.monitors = False, set(), []
        self.refresh_status(force=True)
        GLib.idle_add(self.prepare)  # 시작 화면 게이지: 찾기 → 폴더 생성 → 정리 → 검수
        GLib.timeout_add_seconds(30, self.refresh_status)  # 이벤트가 없는 변화(AD 부팅 등) 대비 — 30초에 한 번
        GLib.timeout_add_seconds(1, self.update_dock)  # 경과 · 남은 시간은 매초
        self.watch()

    # ── 오른쪽 아래: 진행 중인 업데이트 요약 (여러 개 동시에 돌릴 때 한눈에)
    def build_dock(self):
        self.dock_rows = {}  # job -> (이름, 상태, %, 게이지, 단계, 시간)
        self.dock = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2), "dock")
        self.dock.set_size_request(360, -1)
        self.dock_head = label("", "dockhead")
        self.dock.pack_start(self.dock_head, False, False, 0)
        self.dock_rev = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.CROSSFADE, transition_duration=160,
                                     halign=Gtk.Align.END, valign=Gtk.Align.END, margin=14)
        self.dock_rev.add(self.dock)
        # 페이드로 숨긴 패널도 자리를 차지해 아래 버튼(입력 바 선택지 등) 클릭을 가로챈다 — 다 숨으면 위젯 자체를 감춘다
        self.dock_rev.set_no_show_all(True)
        self.dock_rev.connect("notify::child-revealed", lambda r, _p: r.get_child_revealed() or r.get_reveal_child() or r.hide())
        return self.dock_rev

    def show_dock(self, show):
        if show and not self.dock_rev.get_visible():
            self.dock.show_all()  # no_show_all 이라 창의 show_all 에서 빠졌던 안쪽까지
            self.dock_rev.show()
        self.dock_rev.set_reveal_child(show)

    def dock_row(self, job):
        box = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3), "dockrow")
        top = Gtk.Box(spacing=8)
        name, state, pct = label(job.display_name, "dockname"), label("", "tag"), label("", "dockmeta", xalign=1)
        top.pack_start(name, False, False, 0)
        top.pack_start(state, False, False, 0)
        top.pack_end(pct, False, False, 0)
        gauge = Gauge("run")
        step = label("", "dockstep", ellipsize=Pango.EllipsizeMode.END, max_width_chars=44)
        times = label("", "dockmeta")
        for w in (top, gauge, step, times):
            box.pack_start(w, False, False, 0)
        ev = Gtk.EventBox()
        ev.add(box)
        ev.set_tooltip_text("눌러서 작업 탭으로 이동")
        ev.connect("button-press-event", lambda *_: self.nb.set_current_page(max(self.nb.page_num(job), 0)))
        ev.show_all()
        self.dock.pack_start(ev, False, False, 0)
        return ev, (state, pct, gauge, step, times)

    def update_dock(self):
        """매초 타이머 · 작업 갱신마다 호출 — 예외가 나도 타이머(와 호출한 poll)가 죽지 않게 감싼다."""
        if self.closing:
            return False
        try:
            self._update_dock()
        except Exception as error:  # noqa: BLE001 — 표시용 패널 오류로 업데이트 진행을 멈추지 않는다
            print(f"xp2console: 진행 패널 갱신 실패: {error!r}", file=sys.stderr)
        return True

    def _update_dock(self):
        now = time.time()
        jobs = [j for j in self.live_jobs.values() if j.running or (j.ended and now - j.ended < 60)]
        for job in list(self.dock_rows):
            if job not in jobs:
                self.dock_rows.pop(job)[0].destroy()
        for job in jobs:
            if job not in self.dock_rows:
                self.dock_rows[job] = self.dock_row(job)
            state, pct, gauge, step, times = self.dock_rows[job][1]
            text = job.chip.get_text()
            st = ("ok" if text == CHIP["ok"] else "fail" if text.startswith(CHIP["fail"]) else "wait" if text == CHIP["wait"]
                  else "stop" if text == CHIP["stop"] else "run")
            state.set_text(CHIP[st])
            restyle(state, {"stop": "info"}.get(st, st), ("run", "ok", "fail", "wait", "info"))
            f = None if job.gauge.pulsing else job.gauge.target
            if f is None:
                gauge.pulse_mode()
            else:
                gauge.set_target(f)
            restyle(gauge, "fail" if st == "fail" else "run", ("run", "fail"))
            pct.set_text("—" if f is None else f"{int(f * 100)}%")
            step.set_text(job.now.get_text() or "—")
            elapsed = (job.ended or now) - job.start
            if job.running:
                left = job.left if job.left is not None else eta(elapsed, f)
                rest = ("남은 시간 계산 중" if left is None
                        else f"남음 ~{clock(left)} · {time.strftime('%H:%M', time.localtime(now + left))} 완료 예정")
                times.set_text(f"경과 {clock(elapsed)} · {rest}")
            else:
                times.set_text(f"{clock(elapsed)} 걸림 · {time.strftime('%H:%M', time.localtime(job.ended))} 종료")
        running = sum(j.running for j in jobs)
        self.dock_head.set_text(f"LIVE  {running}개 진행 중" + (f" · {len(jobs) - running}개 끝남" if len(jobs) > running else ""))
        page = self.nb.get_nth_page(self.nb.get_current_page())
        typing = isinstance(page, Job) and page.inbar.get_visible()  # 입력 바(비밀번호 등)를 가리지 않게
        self.show_dock(bool(jobs) and not typing)

    def device_view(self, key, dot, st, hint):
        self.devviews.setdefault(key, []).append((dot, st, hint))

    def build_sidebar(self):
        box = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "sidebar")
        for key, cmd, _go in DEVICES:
            if key in DEVICE_SECTIONS:
                box.pack_start(label(DEVICE_SECTIONS[key], "section"), False, False, 0)
            row = css(Gtk.Button(), "row")
            h = Gtk.Box(spacing=10)
            dot = css(Gtk.Box(valign=Gtk.Align.CENTER), "dot")
            h.pack_start(dot, False, False, 0)
            h.pack_start(icon(ICONS[key]), False, False, 0)
            h.pack_start(label(SIDE_NAMES.get(key, device_name(key)), "key"), False, False, 0)
            st = css(Gtk.Label(label="···"), "st")
            h.pack_end(st, False, False, 0)
            row.add(h)
            row.connect("clicked", lambda _b, c=cmd, k=key: self.open_job(k, c))
            box.pack_start(row, False, False, 0)
            self.device_view(STATUS_OF.get(key, key), dot, st, row)  # 원인 문구는 툴팁으로만
            self.buttons.setdefault(STATUS_OF.get(key, key), []).append(row)
        for section, items in MENU:
            box.pack_start(label(section, "section"), False, False, 0)
            for cmd, title, text in items:
                btn = css(Gtk.Button(), "row")
                h = Gtk.Box(spacing=10)
                h.pack_start(icon(ICONS[cmd]), False, False, 0)
                h.pack_start(label(text or title), False, False, 0)
                btn.add(h)
                btn.connect("clicked", lambda _b, c=cmd, t=title: self.open_job(t, c))
                if cmd in GATE:
                    self.buttons.setdefault(GATE[cmd], []).append(btn)
                box.pack_start(btn, False, False, 0)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.add(box)
        scroll.set_size_request(210, -1)
        return scroll

    def build_home(self):
        """홈: Dashboard (차량 버전 · 타겟 현황) / Updates (장비 · LIVE UPDATES) 두 탭."""
        self.home_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=200 if animations_on() else 0)
        top = Gtk.Box(margin=28, margin_top=18, margin_bottom=0)
        top.pack_start(css(Gtk.StackSwitcher(stack=self.home_stack), "hometabs"), False, False, 0)
        self.homesub = label("", "meta", valign=Gtk.Align.CENTER)
        top.pack_end(self.homesub, False, False, 0)
        home = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        home.pack_start(top, False, False, 0)
        home.pack_start(self.home_stack, True, True, 0)
        for name, title, page in (("dash", "Dashboard", self.build_dash()), ("updates", "Updates", self.build_updates())):
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            scroll.add(page)
            self.home_stack.add_titled(scroll, name, title)
        return home

    def build_dash(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=28, margin_top=8)
        top = Gtk.Box(spacing=14)
        top.pack_start(label("Vehicle", "h2"), False, False, 0)
        self.car_meta = label("차량 연결 안 됨", "meta", valign=Gtk.Align.CENTER)
        self.car_meta.set_margin_bottom(8)
        top.pack_start(self.car_meta, False, False, 0)
        page.pack_start(top, False, False, 0)
        card = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "card")
        page.pack_start(card, False, False, 0)
        card.pack_start(css(cols((150, label("ECU"), False), (0, label("차량 버전"), True),
                                 (160, label("목표 버전"), False), (170, label("상태"), False)), "thead"), False, False, 0)
        self.dash_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.pack_start(self.dash_rows, False, False, 0)
        self.render_dash()
        GLib.timeout_add_seconds(2, self.fetch_car)  # 시작하면 바로 Version Check 결과를 보여 줌 (읽기 전용)
        return page

    def render_dash(self):
        """ECU 한 줄씩: 차량에서 읽은 버전 · 고른 타겟 · 같은지."""
        for child in self.dash_rows.get_children():
            child.destroy()
        major = car_major(self.car_rows)
        for name, ver, src in self.car_rows or [(n, None, "") for n in DASH_ECUS]:
            tgt = self.target_versions.get(DASH_DEV.get(name))
            word, state = dash_state(ver, tgt or short_ver(major), bool(self.car_rows))
            if not self.car_rows:
                word = ""  # '차량 연결 안 됨' 은 제목 옆에 한 번만 — 줄마다 되풀이하지 않는다
            if not tgt and ver and state:
                word = "기준과 같음" if state == "ok" else "기준과 다름"  # 타겟 없는 ECU(GCS 등) — Version Check 처럼 기준 릴리스와 비교
            cur = label(ver, "carver", selectable=True) if ver else label(src or ("읽는 중" if self.car_busy else "—"), "why")
            cur.set_ellipsize(Pango.EllipsizeMode.END)
            row = cols((150, label(name, "key"), False), (0, cur, True),
                       (160, label(display_version(tgt) if tgt else "—", "targetver"), False),
                       (170, css(label(("●  " if state else "") + word), "badge", *([state] if state else [])), False))
            self.dash_rows.pack_start(css(row, "trow"), False, False, 0)
        self.dash_rows.show_all()

    def build_updates(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=28, margin_top=8)
        page.pack_start(label("Live Updates", "h2"), False, False, 0)
        card = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "card")
        page.pack_start(card, False, False, 0)
        card.pack_start(css(cols((90, label("장비"), False), (130, label("상태"), False),
                                 (110, label("이전 버전"), False), (150, label("목표 버전"), False),
                                 (270, label("진행"), False), (0, label("현재 단계"), True),
                                 (220, label("마지막 입력"), False), (90, label(""), False)), "thead"), False, False, 0)
        for key, cmd, go_text in DEVICES:
            versions = self.get_versions(key)
            self.target_versions.setdefault(key, versions[-1] if versions else None)
            go = css(Gtk.Button(label=go_text, valign=Gtk.Align.CENTER), "act", "pill")  # 고른 TARGET VER 로 바로 시작 (확인 창 한 번)
            go.connect("clicked", lambda _b, c=cmd, k=key: self.open_job(k, c))
            self.buttons.setdefault(STATUS_OF.get(key, key), []).append(go)
            status = css(Gtk.Label(label="대기", xalign=0), "state", "info")
            gauge = Gauge("thin", "run")
            gauge.set_size_request(120, -1)
            pct = label("", "livepct", xalign=1)
            pct.set_width_chars(6)
            bar = Gtk.Box(spacing=10)
            bar.pack_start(gauge, True, True, 0)
            bar.pack_end(pct, False, False, 0)
            etal = label("", "liveeta")
            progress = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_end=20, valign=Gtk.Align.CENTER)
            progress.pack_start(bar, False, False, 0)
            progress.pack_start(etal, False, False, 0)
            current = label("", "hint")
            current.set_ellipsize(Pango.EllipsizeMode.END)
            command = label("", "livecommand")
            command.set_margin_start(16)
            command.set_ellipsize(Pango.EllipsizeMode.END)
            prev = label("—", "hint")
            tgt = Dropdown(valign=Gtk.Align.CENTER, margin_end=16)  # 누르면 바로 버전 목록
            tgt.connect("changed", self.on_target, key)
            row = cols((90, label(device_name(key), "key"), False), (130, status, False),
                       (110, prev, False), (150, tgt, False),
                       (270, progress, False), (0, current, True), (220, command, False), (90, go, False))
            card.pack_start(css(row, "trow", "liverow"), False, False, 0)
            self.live_rows[key] = row
            self.live_views[key] = (status, gauge, pct, current, command, etal)
            self.live_vers[key] = (prev, tgt)
            self.live_ver(key)
        return page

    def fill_target(self, key, version, locked):
        """TARGET VER 드롭다운 — 목록 · 선택이 바뀔 때만 다시 채움 (열려 있는 목록이 닫히지 않게)."""
        combo = self.live_vers[key][1]
        versions = list(self.get_versions(key))
        if version and version not in versions:
            versions.append(version)
        want = (tuple(versions), version, locked)
        if self.combo_state.get(key) == want:
            return
        self.combo_state[key] = want
        self.filling = True
        combo.remove_all()
        for v in versions:
            combo.append(v, display_version(v))
        combo.set_active_id(version)
        self.filling = False
        combo.set_sensitive(bool(versions) and not locked)  # 작업 중엔 그 작업의 버전으로 고정
        combo.set_tooltip_text("작업 중에는 바꿀 수 없음" if locked else "업데이트할 버전 선택")

    def on_target(self, combo, key):
        if self.filling or not combo.get_active_id():
            return
        self.target_versions[key] = combo.get_active_id()
        vers, _, locked = self.combo_state.get(key, ((), None, False))
        self.combo_state[key] = (vers, self.target_versions[key], locked)
        self.render_dash()

    def fetch_car(self):
        if self.closing or self.car_busy:
            return False
        if any(j.running and j.update for j in self.jobs()):  # 업데이트 중엔 진단 요청을 보내지 않는다
            self.car_due = True
            return False
        self.car_busy, self.car_due = True, False
        self.car_meta.set_text("읽는 중")
        self.render_dash()
        try:
            proc = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE).spawnv([CLI, "carver"])
        except GLib.Error:
            self.car_busy = False
            return False
        self.car_proc = proc
        proc.communicate_utf8_async(None, None, self.on_car)
        return False

    def on_car(self, proc, res):
        self.car_busy = False
        if self.closing:
            return
        try:
            out = proc.communicate_utf8_finish(res)[1]
        except GLib.Error:
            out = ""
        self.show_car(parse_car(out))

    def show_car(self, rows):
        self.car_rows = rows
        self.car = {name: ver for name, ver, _ in rows if ver}
        self.render_dash()
        miss = [name for name, ver, _ in rows if not ver]
        if self.car:
            major = car_major(rows)
            diff = sum(1 for _, v, _ in rows if v and v != major)
            self.car_meta.set_text(f"기준 {short_ver(major)} · 응답 {len(self.car)}/{len(rows)} · 다름 {diff} · {time.strftime('%H:%M:%S')}")
            self.term_log("ok" if not miss else "warn", "Vehicle", "READ",
                          f"차량 버전 {len(self.car)}/{len(rows)} 읽음" + (f" · 응답 없음: {', '.join(miss)}" if miss else ""))
        elif rows:
            self.car_meta.set_text(f"차량 응답 없음 · {time.strftime('%H:%M:%S')}")
        else:
            self.car_meta.set_text("차량 연결 안 됨 — OBD 랜 케이블을 꽂으면 자동으로 버전을 읽습니다" if self.dev_state.get("NET", ("",))[0] != "ok"
                                   else "버전 읽기 실패 — 왼쪽 Version Check 로 다시 읽기")
        for key, _, _ in DEVICES:
            job = self.live_jobs.get(key)
            if not (job and job.running):
                self.live_ver(key)

    def build_intro(self):
        """시작 화면: 로고 + 게이지 — 준비 작업(찾기 · 폴더 생성 · 정리 · 검수)이 끝나면 사라짐."""
        rev = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.CROSSFADE,
                           transition_duration=600 if animations_on() else 0, reveal_child=True)
        cover = css(Gtk.EventBox(), "splash")  # 아래 화면 클릭도 막음 (사라질 때까지)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        box.pack_start(Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(LOGO, 260, -1)), False, False, 0)
        box.pack_start(label("XP2 Console", "meta", "introsub", xalign=0.5), False, False, 0)
        self.intro_gauge = Gauge("run")
        self.intro_gauge.set_size_request(320, -1)
        self.intro_gauge.set_margin_top(18)
        box.pack_start(self.intro_gauge, False, False, 0)
        self.intro_msg = label("준비 중", "meta", xalign=0.5)
        box.pack_start(self.intro_msg, False, False, 0)
        cover.add(box)
        rev.add(cover)
        self.intro = rev
        return rev

    # ── 시작 준비: xp2console prepare (P\t%\t문구 · R\t상태\t문구) → 게이지 · Terminal
    def prepare(self):
        self.prep_start, self.prep_done, self.prep_res = time.time(), False, []
        GLib.timeout_add_seconds(90, self.prep_slow)  # 오래 걸려도(USB 복사 등) 화면은 넘어가고, 결과는 끝난 뒤 Terminal 에
        try:
            proc = Gio.Subprocess.new([CLI, "prepare"], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            self.prepared()
            return False
        self.prep_in = Gio.DataInputStream.new(proc.get_stdout_pipe())
        self.prep_in.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_prep_line)
        return False

    def on_prep_line(self, stream, res):
        try:
            line = stream.read_line_finish_utf8(res)[0]
        except GLib.Error:
            line = None
        if line is None:  # 끝
            self.prepared()
            return
        kind, _, rest = line.partition("\t")
        a, _, b = rest.partition("\t")
        if kind == "P" and a.isdigit():
            if getattr(self, "intro", None):
                self.intro_gauge.set_target(int(a) / 100)
                self.intro_msg.set_text(b)
        elif kind == "R":
            self.prep_res.append((a, b))
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_prep_line)

    def prep_slow(self):
        """90초가 지나도 정리 중이면: 시작 화면만 걷고 계속 진행 — 가짜 결과(0개)는 찍지 않는다."""
        if self.prep_done or self.closing or not getattr(self, "intro", None):
            return False
        self.term_log("info", "Check", "RUN", "업데이트 파일 정리 계속 진행 중 (파일이 많거나 USB 복사 중) · 끝나면 결과 표시")
        self.intro.set_reveal_child(False)
        GLib.timeout_add(800, lambda: (self.intro.destroy(), setattr(self, "intro", None)) and False)
        return False

    def prepared(self):
        if self.prep_done or self.closing:
            return False
        self.prep_done = True
        warn = [m for st, m in self.prep_res if st == "warn"]
        for st, m in self.prep_res:
            if st != "ok" or m.startswith("packages"):
                self.term_log(st if st in ("ok", "warn") else "info", "Check", "MOVE" if m.startswith("packages") else "WARN" if st == "warn" else "SKIP", m)
        ok = sum(st == "ok" and not m.startswith("packages") for st, m in self.prep_res)
        self.term_log("warn" if warn else "ok", "Check", "READY" if not warn else "PARTIAL", f"업데이트 파일 검수 {ok}개 정상" + (f" · 문제 {len(warn)}개" if warn else ""))
        catalog(reload=True)  # 정리 직후 CLI 가 새로 스캔해 둔 캐시 — 다시 스캔하지 않는다 (화면 멈춤 방지)
        self.version_options.clear()
        for key, _, _ in DEVICES:
            versions = self.get_versions(key)
            if self.target_versions.get(key) not in versions:
                self.target_versions[key] = versions[-1] if versions else None
            job = self.live_jobs.get(key)
            self.live_ver(key, job if job and job.running else None)
        self.render_dash()
        if getattr(self, "intro", None):
            self.intro_gauge.set_target(1.0)
            self.intro_msg.set_text("준비 완료")
            wait = max(400, int((1.2 - (time.time() - self.prep_start)) * 1000))  # 로고는 최소 1.2초 · 100% 를 잠깐 보여 줌
            GLib.timeout_add(wait, lambda: self.intro.set_reveal_child(False) and False)
            GLib.timeout_add(wait + 800, lambda: (self.intro.destroy(), setattr(self, "intro", None)) and False)
        return False

    def log_status(self, seen):
        """Terminal 에 상태 변화만 — 두 번 연속 같은 상태일 때만 (핑 한 번 흔들림 무시),
        같은 이유는 한 줄로 묶음 (랜 없음이면 장비마다 쓰지 않고 한 번), 첫 점검은 막힌 것만."""
        groups = {}
        shown = {STATUS_OF.get(k, k) for k, _, _ in DEVICES}
        for key, (state, val, why) in seen.items():
            if key in DEVICE_KEYS and key not in shown:
                continue  # 화면에서 숨긴 장비(MCU)는 Terminal 에도 쓰지 않는다
            name, word, msg = status_text(key, state, val, why)
            if state == "ok":
                msg = "연결됨"  # 정상은 이유가 제각각이라 묶이게 한 단어로
            stable = self.log_seen.get(key) == (word, msg)
            self.log_seen[key] = (word, msg)
            if key not in self.log_last:
                self.log_last[key] = (word, msg)
                if not blocked(state):
                    continue
            elif self.log_last[key] == (word, msg) or not stable:
                continue
            self.log_last[key] = (word, msg)
            groups.setdefault((state, word, msg), []).append(name)
        for (state, word, msg), names in groups.items():
            self.term_log({"bad": "warn", "off": "dim"}.get(state, state), " · ".join(names), word, msg)  # 연결 안 됨 · 파일 없음은 실패(빨강)가 아니다

    # ── 아래 Terminal 탭: 연결 상태 변화 · 작업 결과를 터미널처럼 한 줄씩
    def build_terminal(self):
        tabs = Gtk.Notebook()
        self.term_view = css(Gtk.TextView(editable=False, cursor_visible=False, monospace=True, left_margin=12, top_margin=6), "console", "termlog")
        self.term_buf = self.term_view.get_buffer()
        self.term_end = self.term_buf.create_mark(None, self.term_buf.get_end_iter(), False)  # 끝을 따라가는 표시
        for tag, color in (("ok", T["green"]), ("warn", T["amber"]), ("bad", T["red"]), ("off", T["red"]), ("dim", T["mutedfg"]), ("info", T["fg2"])):
            self.term_buf.create_tag(tag, foreground=color)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.term_view)
        tabs.append_page(scroll, Gtk.Label(label="Terminal"))
        return tabs

    def term_log(self, state, name, word, msg):
        buf = self.term_buf
        end = buf.get_end_iter()
        buf.insert_with_tags_by_name(end, time.strftime("[%H:%M:%S] "), "dim")
        buf.insert_with_tags_by_name(buf.get_end_iter(), f"{name:<25} {word:<9}", state if state in ("ok", "warn", "bad", "off", "dim") else "info")
        buf.insert_with_tags_by_name(buf.get_end_iter(), f"{msg}\n", "info")
        while buf.get_line_count() > 500:  # 오래된 줄은 버린다
            buf.delete(buf.get_start_iter(), buf.get_iter_at_line(1))
        adj = self.term_view.get_vadjustment()
        bottom = adj is None or adj.get_value() >= adj.get_upper() - adj.get_page_size() - 40
        if self.term_view.get_realized() and bottom:  # 위로 올려 읽는 중이면 끌어내리지 않는다
            self.term_view.scroll_mark_onscreen(self.term_end)

    # ── 장비 인식 (xp2console status-kv) ───────────────────────
    def jobs(self):
        return [p for p in self.nb.get_children() if isinstance(p, Job)]

    def live_ver(self, key, job=None):
        """LIVE UPDATES 의 PREV / TARGET VER — 작업 중이면 그 작업 기준, 아니면 선택된 타겟."""
        if key not in self.live_vers:
            return
        prev, tgt = self.live_vers[key]
        if job:
            p, t = job.prev_version, job.target_version
        else:
            car = self.car.get(CAR_KEYS.get(key))
            p, t = short_ver(car) if car else installed_versions().get(key), self.target_versions.get(key)
        prev.set_text(display_version(p))
        self.fill_target(key, t, bool(job and job.running))

    def sync_job(self, job):
        """작업 탭의 최신 진행/입력을 홈 현황 표 · 오른쪽 아래 패널에 즉시 반영."""
        self.update_dock()
        if job.name not in self.live_views or self.live_jobs.get(job.name) is not job:
            return  # 홈 현황 표는 업데이트 장비만 — 도구(Ping · Version Check · SDV)는 작업 탭에만
        status, gauge, pct, current, command, etal = self.live_views[job.name]
        etal.set_text(job.eta_text())
        self.live_ver(job.name, job)
        text = job.chip.get_text()
        state = ("ok" if text == CHIP["ok"] else "fail" if text.startswith(CHIP["fail"])
                 else "wait" if text == CHIP["wait"] else "stop" if text == CHIP["stop"] else "run")
        status.set_text(text)
        restyle(status, state, ("run", "ok", "fail", "wait", "stop", "info"))
        if job.gauge.pulsing:
            gauge.pulse_mode()
        else:
            gauge.set_target(job.gauge.target)
        pct.set_text(job.pct_text())
        now = job.step_text()
        if job.running:  # 진행 중: 막대 · 배경 / 끝남: 회색 막대 · LAST 시각
            current.set_text(now)
        else:
            current.set_text(f"LAST {time.strftime('%H:%M', time.localtime(job.ended or time.time()))} · {now}")
        current.set_tooltip_text(current.get_text())  # 잘린 실패 이유를 마우스로 끝까지
        restyle(current, "fail" if state == "fail" else None, ("fail",))
        if job.name in self.live_rows:
            restyle(self.live_rows[job.name], "liverun" if job.running else "livelast", ("liverun", "livelast"))
        command.set_text(job.last_input)
        command.set_tooltip_text(job.last_input)

    def get_versions(self, device, refresh=False):
        if refresh or device not in self.version_options:
            self.version_options[device] = package_versions(STATUS_OF.get(device, device), refresh)
        return self.version_options[device]

    def rescan(self, button=None):
        # USB · 새로 복사한 패키지까지 PC 를 다시 뒤진다 — 오래 걸릴 수 있어 뒤에서 (화면 멈춤 방지)
        if getattr(self, "rescanning", False):
            return
        self.rescanning = True
        self.rescan_btn = button or getattr(self, "rescan_btn", None)
        if self.rescan_btn:
            self.rescan_btn.set_sensitive(False)
            self.rescan_btn.set_label("Scanning…")
        self.term_log("info", "Scan", "RESCAN", "PC 전체에서 업데이트 파일 다시 찾는 중")

        def work():
            try:
                catalog(fresh=True)
            finally:
                GLib.idle_add(self.rescanned)
        threading.Thread(target=work, daemon=True).start()

    def rescanned(self):
        self.rescanning = False
        if getattr(self, "rescan_btn", None):
            self.rescan_btn.set_sensitive(True)
            self.rescan_btn.set_label("Rescan")
        self.version_options.clear()
        self.refresh_status(force=True)
        if self.dev_state.get("NET", ("",))[0] == "ok":
            self.fetch_car()
        return False

    # ── 실시간 연결 감지: USB·LAN·시리얼 꽂기/뽑기(udev) · 링크/경로 변화(ip monitor) → 바로 다시 점검
    def watch(self):
        for argv in (["udevadm", "monitor", "--udev", "--subsystem-match=usb", "--subsystem-match=net", "--subsystem-match=tty"],
                     ["ip", "monitor", "link", "route"]):
            try:
                proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
            except GLib.Error:
                continue  # 도구가 없으면 5초 주기 점검만
            self.monitors.append(proc)
            self.read_events(Gio.DataInputStream.new(proc.get_stdout_pipe()))

    def read_events(self, stream):
        def got(st, res):
            try:
                line, _ = st.read_line_finish_utf8(res)
            except GLib.Error:
                return
            if line is None:
                return  # 모니터 종료
            self.kick()
            st.read_line_async(GLib.PRIORITY_DEFAULT, None, got)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, got)

    def kick(self):
        """이벤트 묶음마다 1 · 4 · 10 · 20초 뒤 점검 — adb · fastboot · VLAN 뒤 차량 응답은 늦게 준비된다 (나머지는 30초 주기)."""
        for ms in (1000, 4000, 10000, 20000):
            if ms not in self.kicks:
                self.kicks.add(ms)
                GLib.timeout_add(ms, self.kicked, ms)

    def kicked(self, ms):
        self.kicks.discard(ms)
        self.refresh_status(force=True)
        return False

    def on_destroy(self, *_):
        self.closing = True
        for proc in self.monitors:
            try:
                proc.force_exit()
            except GLib.Error as error:
                GLib.warning("could not stop device monitor: %s", error.message)
        Gtk.main_quit()

    def refresh_status(self, force=False):
        if self.closing:
            return False
        busy = usb_busy(self.jobs())
        if not force and busy:
            return True  # 주기 점검은 IVI 플래시 중엔 쉼 (USB 이벤트 때는 가벼운 점검)
        if self.scanning:
            self.pending = True  # 점검 중에 온 이벤트는 끝난 뒤 한 번 더
            return True
        self.scanning = True
        # IVI 플래시 중엔 fastboot 점검이 USB 를 다툴 수 있어 가벼운 점검(LIGHT: IVI 줄 생략)
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        if busy:
            launcher.setenv("LIGHT", "1", True)
        try:
            proc = launcher.spawnv([CLI, "status-kv"])
        except GLib.Error as error:
            self.scanning = False
            self.sb_right.set_text(f"status check failed: {error.message}")
            return True
        proc.communicate_utf8_async(None, None, self.on_status)
        return True

    def on_status(self, proc, res):
        if self.closing:
            return
        self.scanning = False
        if self.pending:
            self.pending = False
            GLib.idle_add(lambda: (self.refresh_status(force=True), False)[1])
        try:
            _, out, _ = proc.communicate_utf8_finish(res)
        except GLib.Error as error:
            self.sb_right.set_text(f"status check failed: {error.message}")
            return
        if not proc.get_successful():
            detail = f"exit {proc.get_exit_status()}" if proc.get_if_exited() else "terminated unexpectedly"
            self.sb_right.set_text(f"status check failed: {detail}")
            return
        sw = "—"
        received_status = False
        seen = {}
        net_before = self.dev_state.get("NET", ("",))[0]
        for line in (out or "").splitlines():
            fields = line.split("\t", 3)
            if len(fields) < 3:
                continue
            key, state, val = fields[:3]
            why = fields[3] if len(fields) == 4 else ""
            if key == "SW":
                sw = val
                received_status = True
            elif key == "FILE":
                self.files[state] = val
            elif key in DEVICE_KEYS:
                received_status = True
            for dot, st, hint in self.devviews.get(key, []):
                restyle(dot, state, STATES)
                restyle(st, state, STATES)
                st.set_text(badge_word(val))
                if isinstance(hint, Gtk.Label):
                    hint.set_text(why)
                else:
                    hint.set_tooltip_text(f"{key} · {val} — {why}" if why else f"{key} · {val}")
            self.dev_state[key] = (state, val, why)
            if key in STATUS_NAMES:
                seen[key] = (state, val, why)
            for b in self.buttons.get(key, []):
                restyle(b, "blocked" if blocked(state) else None, ("blocked",))  # 흐리게만 — 누르면 이유를 알려 준다 (open_job)
                b.set_tooltip_text(f"실행 불가 — {why or val}" if blocked(state) else f"{key} · {val} — {why}" if why else f"{key} · {val}")
        self.log_status(seen)
        if time.time() - getattr(self, "refresh_logged", 0) >= 29:  # 30초에 한 번만
            self.refresh_logged = time.time()
            self.term_log("info", "Scan", "REFRESH", "장비 상태 갱신")
        net = self.dev_state.get("NET", ("",))[0]
        if net == "ok" and (net_before != "ok" or self.car_due):
            self.fetch_car()  # OBD 로 차량이 막 잡혔을 때 (또는 업데이트 끝나 미뤄 둔 것)
        elif net != "ok" and net_before == "ok":
            self.show_car([])
        if not received_status:
            self.sb_right.set_text("status check failed: invalid response")
            return
        for key, _, _ in DEVICES:
            versions = self.get_versions(key)
            if self.target_versions.get(key) is None and versions:
                self.target_versions[key] = versions[-1]
            job = self.live_jobs.get(key)
            self.live_ver(key, job if job and job.running else None)  # 버전 폴더가 바뀌면 드롭다운도
        self.render_dash()
        now = time.strftime("%H:%M:%S")
        self.ver.set_text(f"sw {sw}")
        self.homesub.set_text(f"scan {now}")
        running = sum(j.running for j in self.jobs())
        self.sb_left.set_text(f"SW {sw}")
        mode = "live usb · net · 30s" if self.monitors else "auto-scan 30s"
        self.sb_right.set_text(f"jobs {running}    {mode}    last {now}")

    # ── 작업 탭 ─────────────────────────────────────────────
    def total_for(self, cmd):
        if cmd == "ping":  # tools/ping_xp2.sh 의 TARGETS 항목 수
            try:
                with open(os.path.join(HERE, "tools", "ping_xp2.sh"), encoding="utf-8") as source:
                    return len(re.findall(r"'\S+\s+\d+\.\d+\.\d+\.\d+'", source.read())) or None
            except OSError:
                return None
        if cmd == "ivi" and self.files.get("IVI"):
            return count_fastboot(self.files["IVI"])
        return None

    def open_job(self, title, cmd):
        need = GATE.get(cmd, STATUS_OF.get(title, title))
        state, val, why = self.dev_state.get(need, ("", "", ""))
        if blocked(state):  # 버튼이 꺼지기 전(점검 사이)에 눌린 경우까지
            self.alert(f"{device_name(title)} 실행 불가", f"{why or val}\n\n연결을 확인한 뒤 다시 시도하세요. 연결 상태는 자동으로 다시 확인됩니다.")
            self.refresh_status(force=True)
            return
        target_version = self.target_versions.get(title) if title in self.target_versions else None
        if title in self.target_versions:
            catalog(reload=True)
            self.version_options.pop(title, None)
            versions = self.get_versions(title)
            if target_version not in versions:
                self.alert("업데이트 버전 확인", f"{device_name(title)}의 대상 버전이 없거나 해당 버전 패키지를 찾을 수 없습니다.\n버전을 다시 선택한 뒤 시작하세요.")
                return
        # 같은 장비 · 도구는 하나만: 새로 시작하면 진행 중이던 것은 종료 (장비는 아래 확인 창에 함께 표시)
        existing = next((job for job in self.jobs() if job.name == title and job.running), None)
        if existing and title not in self.target_versions:  # 도구(Ping · Restore · Nav …)는 실행 중인 탭을 보여 준다 — 확인 없이 끄지 않는다
            self.nb.set_current_page(self.nb.page_num(existing))
            return
        clash = next((job for job in self.jobs() if job.running and job.name != title and (
            (title in DEVICE_NAMES and job.name in DEVICE_NAMES)  # Lauterbach 디버거 하나 · CLI 잠금(MCU)도 하나 — 새로 시작하면 쓰던 것을 죽인다
            or {title, job.name} == {"IVI", "IVI Restore"})), None)  # 같은 IVI 보드
        if clash:
            self.alert(f"{device_name(title)} 시작 불가", f"{device_name(clash.name)} 작업이 실행 중입니다.\n같은 장비를 동시에 쓸 수 없어 끝난 뒤 시작하세요.")
            self.nb.set_current_page(self.nb.page_num(clash))
            return
        # 다른 장비는 동시에 실행: adb 는 장비마다 ANDROID_SERIAL(hostname 으로 고름) · Nav 는 -s 로 구분, 잠금도 장비별
        if title in self.target_versions and not self.confirm_update(title, target_version, replacing=bool(existing)):
            return
        if existing:
            self.close_job(existing, force=True)
        if title in self.target_versions and self.car_busy and getattr(self, "car_proc", None):
            self.car_proc.force_exit()  # 차량 버전 읽기(진단)가 업데이트와 겹치지 않게 — 끝난 뒤 다시 읽는다
            self.car_due = True
        try:
            job = Job(self, title, cmd, self.total_for(cmd), target_version)
        except (OSError, ValueError, GLib.Error) as error:
            self.alert("업데이트를 시작할 수 없습니다", str(error))
            return
        head = Gtk.Box(spacing=8)
        head.pack_start(Gtk.Label(label=device_name(title)), False, False, 0)
        x = css(Gtk.Button(image=icon("x", T["faint"], 12)), "tabclose")
        x.set_tooltip_text("탭 닫기")
        x.connect("clicked", lambda *_: self.close_job(job))
        head.pack_start(x, False, False, 0)
        head.show_all()
        idx = self.nb.append_page(job, head)
        self.live_jobs[title] = job
        self.nb.set_tab_reorderable(job, True)
        job.show_all()
        self.sync_job(job)
        self.nb.set_current_page(idx)

    def confirm(self, title, msg):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.WARNING,
                              buttons=Gtk.ButtonsType.NONE, text=title)
        d.add_buttons("계속 진행", Gtk.ResponseType.CANCEL, "종료하고 닫기", Gtk.ResponseType.OK)  # 무엇이 일어나는지 버튼에
        d.set_default_response(Gtk.ResponseType.CANCEL)
        d.format_secondary_text(msg)
        ok = d.run() == Gtk.ResponseType.OK
        d.destroy()
        return ok

    def confirm_update(self, device, target_version, replacing=False):
        d = Gtk.Dialog(title=f"{device_name(device)} 업데이트 확인", transient_for=self, modal=True)
        d.add_buttons("Start", Gtk.ResponseType.OK, "Stop", Gtk.ResponseType.CANCEL)
        d.set_default_response(Gtk.ResponseType.CANCEL)
        content = d.get_content_area()
        content.set_border_width(20)
        content.set_spacing(8)
        content.pack_start(label("VERSION", "meta"), False, False, 0)
        content.pack_start(label(display_version(target_version), "jobtitle", "targetver"), False, False, 0)
        content.pack_start(label("이 버전으로 업데이트할까요?"), False, False, 0)
        if replacing:
            content.pack_start(label(f"진행 중인 {device_name(device)} 업데이트는 종료하고 새로 시작합니다.", "inq"), False, False, 0)
        d.show_all()
        confirmed = d.run() == Gtk.ResponseType.OK
        d.destroy()
        return confirmed

    def ask_next_update(self, completed_name):
        d = Gtk.Dialog(title="업데이트 완료", transient_for=self, modal=True)
        d.add_buttons("다음 장비 선택", Gtk.ResponseType.OK, "작업 탭 보기", Gtk.ResponseType.CANCEL)
        d.set_default_response(Gtk.ResponseType.OK)
        content = d.get_content_area()
        content.set_border_width(20)
        content.set_spacing(8)
        content.pack_start(label(device_name(completed_name), "jobtitle"), False, False, 0)
        content.pack_start(label("작업이 완료되었습니다. 홈 현황에서 다음 업데이트를 선택하세요."), False, False, 0)
        d.show_all()
        response = d.run()
        d.destroy()
        if response == Gtk.ResponseType.OK:
            self.nb.set_current_page(0)
            self.home_stack.set_visible_child_name("updates")

    def alert(self, title, msg):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.INFO,
                              buttons=Gtk.ButtonsType.OK, text=title)
        d.format_secondary_text(msg)
        d.run()
        d.destroy()

    def close_job(self, job, force=False):
        if job.running and not force and not self.confirm("작업이 아직 실행 중입니다",
                                            f"{job.display_name} — 닫으면 작업을 종료합니다. 플래시 중이면 보드가 손상될 수 있습니다."):
            return
        if job.running and job.pid:
            kill_tree(job.pid)
        job.redact_log()
        job.closed = True
        job.running = False
        if self.live_jobs.get(job.name) is job:
            self.live_jobs.pop(job.name)
            if self.live_views.get(job.name):
                status, _, _, current, _, _ = self.live_views[job.name]
                status_text = status.get_text()
                if status_text != CHIP["ok"] and not status_text.startswith(CHIP["fail"]):
                    status.set_text(CHIP["stop"])
                    restyle(status, "stop", ("run", "ok", "fail", "wait", "stop", "info"))
                    current.set_text("작업 탭 닫힘 — 프로세스 종료 요청")
        page = self.nb.page_num(job)
        if page >= 0:
            self.nb.remove_page(page)  # 터미널 파괴 → 남은 자식은 SIGHUP

    def on_delete(self, *_):
        running = [j.display_name for j in self.jobs() if j.running]
        if running and not self.confirm("작업이 아직 실행 중입니다",
                                        f"{', '.join(running)} — 창을 닫으면 작업을 종료합니다. 플래시 중이면 보드가 손상될 수 있습니다."):
            return True
        self.closing = True
        for job in self.jobs():
            if job.running and job.pid:
                kill_tree(job.pid)
            job.redact_log()
            job.running = False
        return False


def usb_busy(jobs):
    return any(j.running and j.name == "IVI" for j in jobs)  # fastboot 점검만 IVI 플래시와 USB 를 다툰다


STATUS_NAMES = {"AD": "AD Update", "IVI": "IVI Update", "CWC": "CWC Update", "MCU": "MCU Update",
                "NET": "Version Check · Ping", "SDV": "Console", "NAV": "Navigation", "PCAT": "IVI Restore"}


BADGE = {"Ready": "준비됨", "Failed": "연결 필요", "No Tool": "파일 없음", "No Image": "파일 없음"}


def badge_word(val):
    """사이드바 배지: CLI 의 Ready · Failed … → 짧은 한국어 ('Main Ready · Sub Failed' → 'Main만')"""
    if m := re.fullmatch(r"(\w+) Ready · \w+ Failed", val):
        return f"{m[1]}만"
    return BADGE.get(val, val)


def status_text(key, state, val, why):
    """Terminal 한 줄: (이름, READY · PARTIAL · FAIL · NO FILE, 이유)"""
    word = {"ok": "READY", "warn": "PARTIAL", "off": "NO FILE"}.get(state, "OFFLINE")
    return STATUS_NAMES.get(key, key), word, why or val


ANIM = """
* { transition-duration: 180ms; transition-timing-function: ease-out; }
@keyframes appear { from { opacity: 0; } to { opacity: 1; } }
@keyframes breathe { from { opacity: 1; } to { opacity: 0.4; } }
@keyframes rise { from { opacity: 0; letter-spacing: 6px; } to { opacity: 1; letter-spacing: 0px; } }
.row, .trow, .step, .dockrow, .section, .thead, .h1, .jobhead, .inbar, tooltip { animation: appear 320ms ease-out; }
.doneart { animation: rise 700ms ease-out; }
.introsub { animation: appear 900ms ease-out; }
.dot.bad { animation: breathe 1100ms ease-in-out 3 alternate; }
.state.ok, .state.fail, .tag.ok, .tag.fail, .st.ok, .dot.ok, .pct, .targetver { animation: appear 400ms ease-out; }
"""

DONE_ART = r""" ____   ___  _   _ _____
|  _ \ / _ \| \ | | ____|
| | | | | | |  \| |  _|
| |_| | |_| | |\  | |___
|____/ \___/|_| \_|_____|"""


DASH_ECUS = ("AD Main", "AD Sub", "XVC", "IVI", "CWC", "GCS LH", "GCS RH", "GCS RR", "CWC_MCU")  # Version Check 순서
DASH_DEV = {"AD Main": "AD", "AD Sub": "AD", "IVI": "IVI", "CWC": "CWC", "XVC": "XVC", "CWC_MCU": "MCU CWC"}  # 대시보드 ECU → 타겟을 고르는 장비


def cols(*cells):
    """고정 폭 열 — 표처럼 정렬. (폭, 위젯, 늘어남)"""
    h = Gtk.Box(spacing=0)
    for w, widget, expand in cells:
        if w:
            widget.set_size_request(w, -1)
        h.pack_start(widget, expand, expand, 0)
    return h


def dash_state(cur, tgt, connected):
    """(상태 글자, 색 클래스): 차량 버전과 타겟이 같으면 최신."""
    if not cur:
        return ("응답 없음", "bad") if connected else ("차량 연결 안 됨", None)
    if not tgt:
        return "타겟 없음", None
    c, t = short_ver(cur).lstrip("vV"), str(tgt).lstrip("vV")
    same = c == t or c.startswith(t + "-") or t.startswith(c + "-")  # 0.6.3 폴더 ↔ 차량 0.6.3-rc11
    return ("최신", "ok") if same else ("업데이트 필요", "warn")


CAR_KEYS = {"AD": "AD Main", "IVI": "IVI", "CWC": "CWC", "XVC": "XVC", "MCU CWC": "CWC_MCU"}  # GCS K/N 은 차량에서 안 읽음 (dm-agent)  # LIVE PREV VER ← 차량에서 읽은 이름


def parse_car(out):
    """xp2console carver 출력(이름\t버전\t읽은 곳) → [(이름, 버전 또는 None, 읽은 곳)]"""
    rows = []
    for line in (out or "").splitlines():
        f = line.split("\t")
        if len(f) == 3 and f[0]:
            rows.append(({"VC": "XVC"}.get(f[0], f[0]), f[1] or None, f[2]))  # vcheck 의 VC = T32 의 XVC
    return rows


def car_major(rows):
    """기준 릴리스: 가장 많이 나온 버전 (Version Check 와 같은 방식)."""
    vals = [v for _, v, _ in rows if v]
    return max(set(vals), key=vals.count) if vals else None


def short_ver(v):
    """26CA_NE1PEX.v0.6.3-rc11 → v0.6.3-rc11 (앞의 차종 접두어는 칸이 좁아 뺌)"""
    m = re.search(r"\.(v\d\S*)$", v or "")
    return m.group(1) if m else v


def done_text(name, version, update, sec):
    """Terminal 완료 한 줄: 무엇을 · 어떤 버전으로 · 얼마나 걸려 끝냈는지."""
    what = f"{name} 업데이트 완료" if update else f"{name} 완료"
    return f"{what}{f' ({display_version(version)})' if version else ''} · {clock(sec)} 걸림"


def blocked(state):
    return state in ("off", "bad")


def eta(elapsed, f):
    """경과 초와 진행률(0~1)로 남은 초. 5% 미만 · 미정이면 None (초반 값은 너무 흔들림)."""
    if f is None or f < 0.05 or f >= 1:
        return None
    return elapsed * (1 - f) / f


def clock(sec):
    sec = int(max(sec, 0))
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60:02d}:{sec % 60:02d}"


def mask(text, secrets):
    """비밀번호 문자열을 ****** 로 (짧은 값은 일반 단어와 겹칠 수 있어 4자 이상만)."""
    for value in secrets:
        if len(value) >= 4:
            text = text.replace(value, "******")
    return text


def main():
    GLib.set_prgname("xp2console")  # .desktop 의 StartupWMClass 와 일치 → 독에 전용 아이콘
    prov = Gtk.CssProvider()
    prov.load_from_data((CSS + (ANIM if animations_on() else "")).encode())  # '애니메이션 줄이기' 면 효과 없음
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
    App().show_all()
    Gtk.main()


if __name__ == "__main__":
    sys.exit(main())
