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
import os
import re
import shlex
import signal
import stat
import sys
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Vte", "2.91")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, Gio, GLib, Pango, Vte  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from progress import LineFeed, auto_answer, classify, clean, hint, is_input_prompt, options, percentage, secret  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
CLI = os.path.join(HERE, "xp2console")
ICON = os.path.join(HERE, "assets", "xp2console.svg")
LOG_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "xp2console", "logs")

# 장비: (키, 명령, 실행 버튼 문구)
DEVICES = [("AD", "ad", "flash"), ("IVI", "ivi", "flash"), ("CWC", "cwc", "flash"), ("MCU", "mcu", "run")]
DEVICE_KEYS = {key for key, _, _ in DEVICES}
AP_BASE = os.path.expanduser(os.environ.get("AP_BASE", "~/Documents/AP"))
MCU_BASE = os.path.expanduser(os.environ.get("MCU_BASE", "~/Documents/MCU"))
DEVICE_NAMES = {"MCU": "T32"}
CONSOLE = {"sdv"}  # 대화형 콘솔 작업
MIRROR = {"vcheck", "ping"}  # 결과 화면(표 · 색)을 터미널 그대로 보여 줄 도구
# Lucide 아이콘 (assets/icons, ISC)
ICONS = {"AD": "car-front", "IVI": "monitor", "CWC": "radio-tower", "MCU": "cpu",
         "vcheck": "badge-check", "ping": "activity", "sdv": "terminal", "vlan": "network", "nav": "navigation"}
# 사이드바 메뉴 — 설명 없이 이름만
# 도구 → 필요한 연결 (status-kv 키): 유선 랜(NET) · AD Main SSH(SDV)
GATE = {"vcheck": "NET", "ping": "NET", "vlan": "NET", "sdv": "SDV", "nav": "NAV"}
MENU = [
    ("TOOLS", [("vcheck", "Version Check"), ("ping", "Ping"), ("sdv", "SDV Console")]),
    ("APP", [("nav", "Nav")]),
    ("SETUP", [("vlan", "VLAN 129")]),
]

# 디자인 — 해커 터미널 톤: 순흑 배경 · 인광(phosphor) 녹색 글자 · 스캔라인 · 강조색 글로우 · 1px 선
T = {
    "bg": "#020502", "surface": "#040A05", "raised": "#08140A", "line": "#0D2412", "border": "#174A22",
    "fg": "#B8F5C4", "fg2": "#7FD68F", "mutedfg": "#4A9A5A", "faint": "#2C6236",
    "green": "#39FF6A", "red": "#FF4D4D", "amber": "#FFB020", "cyan": "#2EE6D6",
}
CSS = """
* { font-family: "Ubuntu Sans Mono", "Noto Sans Mono CJK KR", monospace; border-radius: 0; }
window, .main { background: @bg; color: @fg; font-size: 13px; }
/* CRT 스캔라인 — 아주 옅게, 글자 대비는 그대로 */
notebook > stack, .sidebar { background-color: @bg;
  background-image: repeating-linear-gradient(180deg, alpha(@green, 0.022) 0px, alpha(@green, 0.022) 1px, transparent 1px, transparent 3px); }
.sidebar { background-color: @surface; }
decoration { border-radius: 0; box-shadow: 0 0 0 1px @line; }
headerbar, headerbar.titlebar { background: @bg; border-bottom: 1px solid @line; box-shadow: none; min-height: 38px; padding: 0 6px 0 16px; border-radius: 0; }
headerbar button { background: transparent; background-image: none; border: 1px solid transparent; box-shadow: none; color: @fg2; }
headerbar button:hover { background: @raised; }
.brand { font-weight: 700; color: @fg; }
.prompt { color: @mutedfg; }
.brandver { color: @mutedfg; }
.accent { color: @green; text-shadow: 0 0 6px alpha(@green, 0.55); }

.sidebar { background: @surface; border-right: 1px solid @line; }
.section { color: @mutedfg; font-size: 11px; margin: 20px 18px 6px 18px; letter-spacing: 1px; }
.row { min-height: 32px; margin: 0; padding: 0 18px; background: transparent; background-image: none; border: none;
       border-left: 2px solid transparent; box-shadow: none; color: @fg2; transition: background-color 120ms ease-out; }
.row:hover { background: @raised; border-left-color: @green; color: @green; text-shadow: 0 0 6px alpha(@green, 0.45); }
.row:active { background: @line; }
.key { font-weight: 700; color: @fg; }
button:disabled { opacity: 0.35; }
button:focus { outline-color: @green; outline-style: solid; outline-width: 1px; outline-offset: -2px; }

.dot { min-width: 6px; min-height: 6px; background: @faint; }
.dot.ok { background: @green; box-shadow: 0 0 6px alpha(@green, 0.8); } .dot.bad { background: @red; } .dot.warn { background: @amber; }
.st { font-size: 11px; color: @mutedfg; }
.st.ok { color: @green; } .st.bad { color: @red; } .st.warn { color: @amber; }

notebook > stack > * { background: transparent; }
notebook, notebook:focus, notebook > stack, notebook > header { outline: none; border: none; }
notebook header { background: @bg; border-bottom: 1px solid @line; }
notebook tab { padding: 4px 14px; color: @mutedfg; min-height: 26px; border-right: 1px solid @line; transition: color 120ms ease-out; }
notebook tab:hover { color: @fg2; }
notebook tab:checked { color: @green; background: @bg; box-shadow: inset 0 -2px @green; text-shadow: 0 0 6px alpha(@green, 0.5); }
.tabclose { padding: 0 3px; min-width: 16px; min-height: 16px; border: none; background: transparent; background-image: none;
            box-shadow: none; color: @faint; font-size: 11px; }
.tabclose:hover { color: @red; }

.h1 { font-size: 15px; font-weight: 700; color: @green; text-shadow: 0 0 8px alpha(@green, 0.5); }
.meta { color: @mutedfg; font-size: 11px; }
.thead { color: @mutedfg; font-size: 11px; padding: 0 0 8px 0; border-bottom: 1px solid @border; }
.trow { padding: 12px 0; border-bottom: 1px solid @line; }
.hint { color: @mutedfg; }
.act { background: transparent; background-image: none; color: @fg2; border: 1px solid @border; min-height: 26px; min-width: 64px;
       padding: 0 12px; box-shadow: none; transition: background-color 120ms ease-out, color 120ms ease-out, border-color 120ms ease-out; }
.act:hover { color: @bg; background: @green; border-color: @green; box-shadow: 0 0 10px alpha(@green, 0.45); }
.targetver { color: @green; font-size: 11px; font-weight: 700; text-shadow: 0 0 6px alpha(@green, 0.45); }
.pick { min-width: 52px; }
.pick:checked { color: @green; background: alpha(@green, 0.10); border-color: @green; }
.pick:checked:hover { color: @bg; background: @green; }
.go { min-width: 96px; }
.field { background: @surface; color: @fg; border: 1px solid @border; padding: 6px 10px; min-height: 28px; box-shadow: none; caret-color: @green; }
.field:focus { border-color: @green; box-shadow: 0 0 8px alpha(@green, 0.35); }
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
.dock { background: alpha(@surface, 0.97); border: 1px solid @border; box-shadow: 0 0 16px alpha(@green, 0.16); padding: 8px 12px 10px 12px; }
.dockhead { color: @mutedfg; font-size: 11px; letter-spacing: 1px; }
.dockrow { padding: 7px 0 2px 0; border-top: 1px solid @line; }
.dockrow:hover .dockname { color: @green; }
.dockname { font-weight: 700; color: @fg; }
.dockmeta { color: @fg2; font-size: 11px; }
.dockstep { color: @mutedfg; font-size: 11px; }

.jobhead { padding: 18px 26px 12px 26px; border-bottom: 1px solid @line; }
.jobtitle { font-size: 15px; font-weight: 700; color: @green; text-shadow: 0 0 8px alpha(@green, 0.5); }
.state { font-size: 11px; font-weight: 700; color: @mutedfg; }
.state.run { color: @cyan; text-shadow: 0 0 6px alpha(@cyan, 0.6); } .state.ok { color: @green; text-shadow: 0 0 6px alpha(@green, 0.6); }
.state.fail { color: @red; text-shadow: 0 0 6px alpha(@red, 0.6); } .state.wait { color: @amber; } .state.stop { color: @amber; }
.stats { color: @mutedfg; font-size: 12px; }
.jobnow { color: @mutedfg; font-size: 11px; }
.pct { color: @green; font-size: 12px; font-weight: 700; text-shadow: 0 0 6px alpha(@green, 0.5); }
.pct.fail { color: @red; }
.livepct { color: @fg2; font-size: 11px; }
.livecommand { color: @cyan; font-size: 11px; }

progressbar trough { min-height: 6px; background: @line; border: 1px solid @border; border-radius: 0; }
progressbar progress { min-height: 6px; background: @green; border: none; border-radius: 0; box-shadow: 0 0 8px alpha(@green, 0.6); }
progressbar.run progress { background: @green; }
progressbar.fail progress { background: @red; }
progressbar.thin trough, progressbar.thin progress { min-height: 2px; border: none; }
.scanbar trough { background: transparent; }

list { background: transparent; }
list row { padding: 0; transition: background-color 120ms ease-out; }
list row:hover { background: alpha(@green, 0.04); }
.step { padding: 5px 26px; }
.step.run { background: alpha(@green, 0.05); }
.tag { font-weight: 700; }
.tag.ok { color: @green; text-shadow: 0 0 6px alpha(@green, 0.6); } .tag.fail { color: @red; text-shadow: 0 0 6px alpha(@red, 0.6); }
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
CSS = "".join(f"@define-color {k} {v};\n" for k, v in T.items()) + CSS

PALETTE = ["#020502", "#FF4D4D", "#39FF6A", "#FFB020", "#4FC3F7", "#C792EA", "#2EE6D6", "#7FD68F",
           "#2C6236", "#FF7070", "#7CFF9C", "#FFCB5C", "#81D4FA", "#DDB3FF", "#6FF5E8", "#B8F5C4"]
TAG = {"ok": "[ OK ]", "fail": "[FAIL]", "warn": "[WARN]", "wait": "[WAIT]", "info": "[ ·· ]"}
SPIN = "|/-\\"
CHIP = {"run": "RUNNING", "ok": "DONE", "fail": "FAILED", "wait": "WAITING INPUT", "stop": "CANCELLED"}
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


def package_versions(device):
    """사용 가능한 버전 폴더를 CLI 업데이트 검색 규칙에 맞춰 반환."""
    base = MCU_BASE if device == "MCU" else AP_BASE
    try:
        roots = [entry.path for entry in os.scandir(base)
                 if entry.is_dir() and entry.name.endswith("Version")]  # '<버전> Version' · '<버전>_Version' · '<버전>Version'
    except OSError:
        return []

    versions = []
    for root in roots:
        found = False
        if device == "MCU":
            try:
                found = any(
                    re.fullmatch(r".*IVT_.*_Blob\.bin|GCS_.*_slotA\.elf|mcu-cwc-.*slotA\.elf", name)
                    for name in os.listdir(root)
                )
            except OSError:
                continue
        else:
            wanted = {
                "AD": ("flash_tool", True),
                "IVI": ("ff_all", False),
                "CWC": ("flash_full_image.sh", True),
            }[device]
            for directory, _, filenames in os.walk(root):
                for filename in filenames:
                    matches = (filename == wanted[0]) if device != "IVI" else (
                        filename.startswith(wanted[0]) and filename.endswith(".sh")
                    )
                    if not matches:
                        continue
                    if wanted[1]:
                        try:
                            if not os.stat(os.path.join(directory, filename)).st_mode & stat.S_IXUSR:
                                continue
                        except OSError:
                            continue
                    found = True
                    break
                if found:
                    break
        if found:
            versions.append(re.sub(r"[ _]?Version$", "", os.path.basename(root)))
    return sorted(set(versions), key=version_sort_key)


def display_version(version):
    if not version:
        return "—"
    return version if version.lower().startswith("v") else f"v{version}"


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


class Gauge(Gtk.ProgressBar):
    """결정형이면 목표값까지 부드럽게 따라가고, 미정이면 펄스."""

    def __init__(self, *classes):
        super().__init__()
        css(self, *classes)
        self.target, self.pulsing = 0.0, False
        self.set_pulse_step(0.06)
        self.alive = True
        self.connect("destroy", lambda *_: setattr(self, "alive", False))
        GLib.timeout_add(30, self._tick)

    def set_target(self, f):
        self.pulsing, self.target = False, max(0.0, min(1.0, f))

    def pulse_mode(self):
        self.pulsing = True

    def _tick(self):
        if self.pulsing:
            if animations_on():
                self.pulse()
        else:
            cur = self.get_fraction()
            nxt = self.target if not animations_on() or abs(self.target - cur) < 0.002 else cur + (self.target - cur) * 0.18
            self.set_fraction(nxt)
        return self.alive  # 탭을 닫아 위젯이 파괴되면 타이머 종료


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
        col.pack_start(self.title, False, False, 0)
        col.pack_start(self.detail, False, False, 0)
        col.pack_start(self.bar, False, False, 2)
        self.box.pack_start(label(time.strftime("%H:%M:%S"), "steptime", valign=Gtk.Align.START), False, False, 0)
        self.box.pack_start(self.tag, False, False, 0)
        self.box.pack_start(col, True, True, 0)
        self.row.add(self.box)
        self.row.show_all()
        self.frame = 0
        self.set(state)

    def set(self, state, detail=None):
        self.state = state
        restyle(self.tag, state, ("run",) + tuple(TAG))
        restyle(self.box, "run" if state == "run" else None, ("run",))
        if state == "run":
            self.bar.pulse_mode()
            self.bar.show()
            self.spin()
            GLib.timeout_add(120, self.spin)
        else:
            self.tag.set_text(TAG[state])
            self.bar.hide()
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
        self.mirror = cmd in MIRROR
        self.console = cmd in CONSOLE  # 대화형 콘솔: 타임라인 대신 출력 창 + 매 프롬프트마다 입력 바
        self.running, self.cur, self.waiting = True, None, None
        self.closed = False
        self.input_secret = False
        self.asked = self.answered = ""
        self.pid = None  # 이미 답한 프롬프트 줄을 다시 묻지 않게
        self.explicit_pct = None
        self.stage, self.sub_units = None, 0  # stage: xp2console [Step i/N] — 전체 = (i-1 + 단계 안 진행) / N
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
        self.stats = label("", "stats")
        head.pack_start(self.stats, False, False, 0)

        prog = Gtk.Box(spacing=12)
        self.gauge = Gauge("run")
        self.gauge.set_valign(Gtk.Align.CENTER)
        self.gauge.pulse_mode()
        self.pct = label("", "pct", xalign=1)
        self.pct.set_width_chars(14)
        prog.pack_start(self.gauge, True, True, 0)
        prog.pack_start(self.pct, False, False, 0)
        head.pack_start(prog, False, False, 0)

        self.now = label("", "jobnow")
        self.now.set_ellipsize(Pango.EllipsizeMode.END)
        head.pack_start(self.now, False, False, 0)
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
            else:  # IVI ff_all.sh: fastboot 기록 수 / 전체
                sub = min(self.sub_units / self.total, 1.0) if self.total else 0.0
            if self.cur and (self.explicit_pct is not None or self.total):
                self.cur.bar.set_target(sub)  # 단계마다 자기 진행바
            f = min((i - 1 + sub) / n, 0.97 if self.running else 1.0)
            self.gauge.set_target(f)
            self.pct.set_text(f"{i}/{n} 단계  {int(f * 100)}%")
        elif self.explicit_pct is not None:
            f = self.explicit_pct / 100.0
            if self.cur:
                self.cur.bar.set_target(f)
            self.gauge.set_target(f)
            self.pct.set_text(f"{int(round(self.explicit_pct))}%")
        elif self.total:
            f = min(self.units / self.total, 0.97 if self.running else 1.0)
            self.gauge.set_target(f)
            self.pct.set_text(f"{min(self.units, self.total)}/{self.total}  {int(f * 100)}%")
        else:
            self.gauge.pulse_mode()
            self.pct.set_text(f"step {self.counts['steps'] - 1}")
        self.app.sync_job(self)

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
                self.hide_inbar()
                self.count(self.waiting.state, -1)
                self.waiting.set("ok")
                self.count("ok")
                self.waiting = None
                self.set_chip("run")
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

    def send(self, key, display=None):
        if not self.running or not self.inbar.get_visible():
            return
        if self.input_secret:
            shown = "입력 → 비밀번호 (가림)"
            if key:
                self.secrets.add(key)
        else:
            shown = f"입력 → {display or key or 'Enter'}"
            if key and not self.waiting and not display:
                shown = f"명령 → {key}"
        try:
            self.term.feed_child((key + "\r").encode("utf-8"))
        except GLib.Error as error:
            self.app.alert("입력을 전송할 수 없습니다", error.message)
            return
        self.last_input = shown
        self.answered = self.asked
        self.add_step(shown, "info", unit=False)
        self.now.set_text(shown)
        self.app.sync_job(self)
        self.input_secret = False
        self.hide_inbar()

    def tick(self):
        s = int(time.time() - self.start)
        c = self.counts
        self.stats.set_markup(
            f"elapsed <span foreground='{T['fg']}'>{s // 60:02d}:{s % 60:02d}</span>    "
            f"steps <span foreground='{T['fg']}'>{c['steps']}</span>    "
            f"pass <span foreground='{T['green']}'>{c['ok']}</span>    "
            f"fail <span foreground='{T['red'] if c['fail'] else T['fg']}'>{c['fail']}</span>    "
            f"started <span foreground='{T['fg2']}'>{self.started}</span>")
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
        self.set_chip("fail", "FAILED · SPAWN")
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
            self.set_chip("fail", f"FAILED · EXIT {rc}")
            f = min(self.units / self.total, 1.0) if self.total and not self.stage else self.gauge.target
            self.gauge.set_target(f)
            self.pct.set_text(f"{int(f * 100)}%")
            self.pct.get_style_context().add_class("fail")
        self.tick()
        self.app.sync_job(self)
        self.app.refresh_status()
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
        self.target_labels = {}
        self.version_buttons = {}
        self.scanning = False

        self.hb = Gtk.HeaderBar(show_close_button=True)
        self.hb.set_custom_title(Gtk.Box())  # 가운데 제목 대신 왼쪽 정렬 브랜드
        brand = Gtk.Box(spacing=8)
        brand.pack_start(label("root@xp2", "brand", "accent"), False, False, 0)
        brand.pack_start(label(":~#", "prompt"), False, False, 0)
        brand.pack_start(label("console", "brand"), False, False, 0)
        self.ver = label("", "brandver")
        brand.pack_start(self.ver, False, False, 6)
        self.hb.pack_start(brand)
        rescan = css(Gtk.Button(label="rescan", image=icon("refresh-cw", T["fg2"], 14), always_show_image=True), "act")
        rescan.set_valign(Gtk.Align.CENTER)
        rescan.connect("clicked", self.rescan)
        self.hb.pack_end(rescan)
        self.set_titlebar(self.hb)

        outer = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "main")
        self.add(outer)
        # 장비 스캔 중 위에서 내려오는 1px 로딩 바
        self.scanbar = Gauge("thin", "scanbar")
        self.scanrev = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN, transition_duration=160)
        self.scanrev.add(self.scanbar)
        outer.pack_start(self.scanrev, False, False, 0)

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        overlay = Gtk.Overlay()
        overlay.add(root)
        outer.pack_start(overlay, True, True, 0)
        overlay.add_overlay(self.build_dock())
        root.pack_start(self.build_sidebar(), False, False, 0)
        self.nb = Gtk.Notebook(scrollable=True)
        self.nb.append_page(self.build_home(), Gtk.Label(label="update"))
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
        GLib.timeout_add_seconds(5, self.refresh_status)  # 이벤트가 없는 변화(AD 부팅 등) 대비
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
            st = ("ok" if text == CHIP["ok"] else "fail" if text.startswith("FAILED") else "wait" if text == CHIP["wait"]
                  else "stop" if text == CHIP["stop"] else "run")
            state.set_text({"ok": "DONE", "fail": "FAIL", "wait": "입력 대기", "stop": "STOP", "run": "RUN"}[st])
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
                left = eta(elapsed, f)
                rest = ("남은 시간 계산 중" if left is None
                        else f"남음 ~{clock(left)} · {time.strftime('%H:%M', time.localtime(now + left))} 완료 예정")
                times.set_text(f"경과 {clock(elapsed)} · {rest}")
            else:
                times.set_text(f"{clock(elapsed)} 걸림 · {time.strftime('%H:%M', time.localtime(job.ended))} 종료")
        running = sum(j.running for j in jobs)
        self.dock_head.set_text(f"// LIVE  {running}개 진행 중" + (f" · {len(jobs) - running}개 끝남" if len(jobs) > running else ""))
        page = self.nb.get_nth_page(self.nb.get_current_page())
        typing = isinstance(page, Job) and page.inbar.get_visible()  # 입력 바(비밀번호 등)를 가리지 않게
        self.show_dock(bool(jobs) and not typing)

    def device_view(self, key, dot, st, hint):
        self.devviews.setdefault(key, []).append((dot, st, hint))

    def build_sidebar(self):
        box = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "sidebar")
        box.pack_start(label("// UPDATE", "section"), False, False, 0)
        for key, cmd, _go in DEVICES:
            row = css(Gtk.Button(), "row")
            h = Gtk.Box(spacing=10)
            dot = css(Gtk.Box(valign=Gtk.Align.CENTER), "dot")
            h.pack_start(dot, False, False, 0)
            h.pack_start(icon(ICONS[key]), False, False, 0)
            h.pack_start(label(device_name(key), "key"), False, False, 0)
            st = css(Gtk.Label(label="···"), "st")
            h.pack_end(st, False, False, 0)
            row.add(h)
            row.connect("clicked", lambda _b, c=cmd, k=key: self.open_job(k, c))
            box.pack_start(row, False, False, 0)
            self.device_view(key, dot, st, row)  # 원인 문구는 툴팁으로만
            self.buttons.setdefault(key, []).append(row)
        for section, items in MENU:
            box.pack_start(label(f"// {section}", "section"), False, False, 0)
            for cmd, title in items:
                btn = css(Gtk.Button(), "row")
                h = Gtk.Box(spacing=10)
                h.pack_start(icon(ICONS[cmd]), False, False, 0)
                h.pack_start(label(title), False, False, 0)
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
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=28, margin_top=24)
        top = Gtk.Box(margin_bottom=18)
        top.pack_start(label("> update", "h1"), False, False, 0)
        self.homesub = label("", "meta", valign=Gtk.Align.END)
        top.pack_end(self.homesub, False, False, 0)
        page.pack_start(top, False, False, 0)

        def cols(*cells):  # 고정 폭 열 — 표처럼 정렬
            h = Gtk.Box(spacing=0)
            for w, widget, expand in cells:
                if w:
                    widget.set_size_request(w, -1)
                h.pack_start(widget, expand, expand, 0)
            return h
        page.pack_start(css(cols((22, label(""), False), (90, label("DEVICE"), False), (150, label("STATE"), False),
                                 (0, label("DETAIL"), True), (150, label("TARGET VERSION"), False)), "thead"), False, False, 0)
        for key, cmd, go_text in DEVICES:
            versions = self.get_versions(key)
            self.target_versions.setdefault(key, versions[-1] if versions else None)
            dot = css(Gtk.Box(valign=Gtk.Align.CENTER, halign=Gtk.Align.START), "dot")
            st = css(Gtk.Label(label="···", xalign=0), "st")
            hint = label("", "hint")
            hint.set_ellipsize(Pango.EllipsizeMode.END)
            target = css(Gtk.Button(label=f"TARGET  {display_version(self.target_versions[key])}"), "act", "targetver")
            target.connect("clicked", lambda _b, k=key: self.choose_version(k))
            go = css(Gtk.Button(label=go_text), "act")
            go.connect("clicked", lambda _b, c=cmd, k=key: self.open_job(k, c))
            cell = Gtk.Box()  # 고정 폭 칸 안에 6px 점 — 점 자체가 늘어나지 않게
            cell.pack_start(dot, False, False, 0)
            row = cols((22, cell, False), (90, label(device_name(key), "key"), False), (150, st, False), (0, hint, True),
                       (150, target, False), (0, go, False))
            page.pack_start(css(row, "trow"), False, False, 0)
            self.device_view(key, dot, st, hint)
            self.buttons.setdefault(key, []).append(go)
            self.version_buttons[key] = target
            self.target_labels[key] = target

        page.pack_start(label("// LIVE UPDATES", "section"), False, False, 0)
        page.pack_start(css(cols((70, label("DEVICE"), False), (130, label("STATE"), False),
                                 (290, label("PROGRESS"), False), (0, label("CURRENT STEP"), True),
                                 (276, label("LAST COMMAND / INPUT"), False)), "thead"), False, False, 0)
        for key, _, _ in DEVICES:
            status = css(Gtk.Label(label="IDLE", xalign=0), "state", "info")
            gauge = Gauge("thin", "run")
            gauge.set_size_request(120, -1)
            pct = label("—", "livepct", xalign=1)
            pct.set_width_chars(13)
            progress = Gtk.Box(spacing=8, margin_end=20)
            progress.pack_start(gauge, True, True, 0)
            progress.pack_end(pct, False, False, 0)
            current = label("—", "hint")
            current.set_ellipsize(Pango.EllipsizeMode.END)
            command = label("—", "livecommand")
            command.set_margin_start(16)
            command.set_ellipsize(Pango.EllipsizeMode.END)
            row = cols((70, label(device_name(key), "key"), False), (130, status, False),
                       (270, progress, False), (0, current, True), (276, command, False))
            page.pack_start(css(row, "trow"), False, False, 0)
            self.live_views[key] = (status, gauge, pct, current, command)
        return page

    # ── 장비 인식 (xp2console status-kv) ───────────────────────
    def jobs(self):
        return [p for p in self.nb.get_children() if isinstance(p, Job)]

    def sync_job(self, job):
        """작업 탭의 최신 진행/입력을 홈 현황 표 · 오른쪽 아래 패널에 즉시 반영."""
        self.update_dock()
        if job.name not in self.live_views or self.live_jobs.get(job.name) is not job:
            return  # 홈 현황 표는 업데이트 장비만 — 도구(Ping · Version Check · SDV)는 작업 탭에만
        status, gauge, pct, current, command = self.live_views[job.name]
        text = job.chip.get_text()
        state = ("ok" if text == CHIP["ok"] else "fail" if text.startswith("FAILED")
                 else "wait" if text == CHIP["wait"] else "stop" if text == CHIP["stop"] else "run")
        status.set_text(text)
        restyle(status, state, ("run", "ok", "fail", "wait", "stop", "info"))
        if job.gauge.pulsing:
            gauge.pulse_mode()
        else:
            gauge.set_target(job.gauge.target)
        pct.set_text(job.pct.get_text() or "—")
        current.set_text(job.now.get_text() or "—")
        command.set_text(job.last_input)
        command.set_tooltip_text(job.last_input)

    def get_versions(self, device, refresh=False):
        if refresh or device not in self.version_options:
            self.version_options[device] = package_versions(device)
        return self.version_options[device]

    def rescan(self, *_):
        self.version_options.clear()
        self.refresh_status(force=True)

    def choose_version(self, device):
        versions = self.get_versions(device, refresh=True)
        if not versions:
            return
        dialog = Gtk.Dialog(title=f"{device_name(device)} 업데이트 버전", transient_for=self, modal=True)
        dialog.add_buttons("취소", Gtk.ResponseType.CANCEL, "적용", Gtk.ResponseType.OK)
        content = dialog.get_content_area()
        content.set_border_width(18)
        content.set_spacing(12)
        content.pack_start(label("업데이트에 사용할 대상 버전을 선택하세요."), False, False, 0)
        combo = Gtk.ComboBoxText()
        for version in versions:
            combo.append_text(display_version(version))
        current = self.target_versions.get(device)
        combo.set_active(versions.index(current) if current in versions else len(versions) - 1)
        content.pack_start(combo, False, False, 0)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            self.target_versions[device] = versions[combo.get_active()]
            self.target_labels[device].set_label(f"TARGET  {display_version(self.target_versions[device])}")
        dialog.destroy()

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
        """이벤트 묶음마다 0.4초 · 2초 · 5초 뒤 점검 — adb·fastboot 는 USB 인식보다 늦게 준비된다."""
        for ms in (400, 2000, 5000):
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
        self.scanbar.pulse_mode()
        self.scanrev.set_reveal_child(True)
        # IVI 플래시 중엔 fastboot 점검이 USB 를 다툴 수 있어 가벼운 점검(LIGHT: IVI 줄 생략)
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        if busy:
            launcher.setenv("LIGHT", "1", True)
        try:
            proc = launcher.spawnv([CLI, "status-kv"])
        except GLib.Error as error:
            self.scanning = False
            self.scanrev.set_reveal_child(False)
            self.sb_right.set_text(f"status check failed: {error.message}")
            return True
        proc.communicate_utf8_async(None, None, self.on_status)
        return True

    def on_status(self, proc, res):
        if self.closing:
            return
        self.scanning = False
        self.scanrev.set_reveal_child(False)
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
                st.set_text(val.upper())
                if isinstance(hint, Gtk.Label):
                    hint.set_text(why)
                else:
                    hint.set_tooltip_text(f"{key} · {val} — {why}" if why else f"{key} · {val}")
            self.dev_state[key] = (state, val, why)
            for b in self.buttons.get(key, []):
                b.set_sensitive(not blocked(state))  # 도구 없음 · 장비 미연결이면 실행 안 함 (warn 은 허용)
                b.set_tooltip_text(f"실행 불가 — {why or val}" if blocked(state) else f"{key} · {val} — {why}" if why else f"{key} · {val}")
        if not received_status:
            self.sb_right.set_text("status check failed: invalid response")
            return
        for key, _, _ in DEVICES:
            versions = self.get_versions(key)
            if self.target_versions.get(key) is None and versions:
                self.target_versions[key] = versions[-1]
                self.target_labels[key].set_label(f"TARGET  {display_version(versions[-1])}")
            self.version_buttons[key].set_sensitive(bool(versions))
        now = time.strftime("%H:%M:%S")
        self.ver.set_text(f"sw {sw}")
        self.homesub.set_text(f"scan {now}")
        running = sum(j.running for j in self.jobs())
        self.sb_left.set_text(f"SW {sw}")
        mode = "live usb · net" if self.monitors else "auto-scan 5s"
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
        need = GATE.get(cmd, title)
        state, val, why = self.dev_state.get(need, ("", "", ""))
        if blocked(state):  # 버튼이 꺼지기 전(점검 사이)에 눌린 경우까지
            self.alert(f"{device_name(title)} 실행 불가", f"{why or val}\n\n연결을 확인한 뒤 다시 시도하세요. 연결 상태는 자동으로 다시 확인됩니다.")
            self.refresh_status(force=True)
            return
        target_version = self.target_versions.get(title) if title in self.target_versions else None
        if title in self.target_versions:
            versions = self.get_versions(title, refresh=True)
            if target_version not in versions:
                self.alert("업데이트 버전 확인", f"{device_name(title)}의 대상 버전이 없거나 해당 버전 패키지를 찾을 수 없습니다.\n버전을 다시 선택한 뒤 시작하세요.")
                return
        # 같은 장비 · 도구는 하나만: 새로 시작하면 진행 중이던 것은 종료 (장비는 아래 확인 창에 함께 표시)
        existing = next((job for job in self.jobs() if job.name == title and job.running), None)
        # 다른 장비는 동시에 실행: adb 는 장비마다 ANDROID_SERIAL(hostname 으로 고름) · Nav 는 -s 로 구분, 잠금도 장비별
        if title in self.target_versions and not self.confirm_update(title, target_version, replacing=bool(existing)):
            return
        if existing:
            self.close_job(existing, force=True)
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
                              buttons=Gtk.ButtonsType.OK_CANCEL, text=title)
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
                status, _, _, current, _ = self.live_views[job.name]
                status_text = status.get_text()
                if status_text != CHIP["ok"] and not status_text.startswith("FAILED"):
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
    prov.load_from_data(CSS.encode())
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
    App().show_all()
    Gtk.main()


if __name__ == "__main__":
    sys.exit(main())
