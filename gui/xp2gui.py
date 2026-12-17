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
import sys
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Vte", "2.91")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, Gio, GLib, Pango, Vte  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from progress import LineFeed, classify, clean, options, secret  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
CLI = os.path.join(HERE, "xp2console")
ICON = os.path.join(HERE, "assets", "xp2console.svg")
LOG_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "xp2console", "logs")

# 장비: (키, 명령, 실행 버튼 문구)
DEVICES = [("AD", "ad", "flash"), ("IVI", "ivi", "flash"), ("CWC", "cwc", "flash"), ("MCU", "mcu", "run")]
CONSOLE = {"sdv"}  # 대화형 콘솔 작업
# Lucide 아이콘 (assets/icons, ISC)
ICONS = {"AD": "car-front", "IVI": "monitor", "CWC": "radio-tower", "MCU": "cpu",
         "vcheck": "badge-check", "ping": "activity", "sdv": "terminal", "vlan": "network"}
# 사이드바 메뉴 — 설명 없이 이름만
MENU = [
    ("TOOLS", [("vcheck", "Version Check"), ("ping", "Ping"), ("sdv", "SDV Console")]),
    ("SETUP", [("vlan", "VLAN 129")]),
]

# 디자인 — 분석 도구(디버거/패킷 분석기) 톤: 중성 흑색 · 강조색 하나 · 1px 선 · 글로우/그라데이션/배지 테두리 없음
T = {
    "bg": "#0A0B0C", "surface": "#0E1011", "raised": "#131517", "line": "#1C1F22", "border": "#2A2E32",
    "fg": "#D6D9DC", "fg2": "#A3A9AF", "mutedfg": "#666D74", "faint": "#41474D",
    "green": "#6FCF97", "red": "#E5534B", "amber": "#D9A441", "cyan": "#5AB4C8",
}
CSS = """
* { font-family: "Ubuntu Sans Mono", "Noto Sans Mono CJK KR", monospace; border-radius: 0; }
window, .main { background: @bg; color: @fg; font-size: 13px; }
decoration { border-radius: 0; box-shadow: 0 0 0 1px @line; }
headerbar, headerbar.titlebar { background: @bg; border-bottom: 1px solid @line; box-shadow: none; min-height: 38px; padding: 0 6px 0 16px; border-radius: 0; }
headerbar button { background: transparent; background-image: none; border: 1px solid transparent; box-shadow: none; color: @fg2; }
headerbar button:hover { background: @raised; }
.brand { font-weight: 700; color: @fg; }
.brandver { color: @mutedfg; }
.accent { color: @green; }

.sidebar { background: @surface; border-right: 1px solid @line; }
.section { color: @mutedfg; font-size: 11px; margin: 20px 18px 6px 18px; }
.row { min-height: 32px; margin: 0; padding: 0 18px; background: transparent; background-image: none; border: none;
       border-left: 2px solid transparent; box-shadow: none; color: @fg2; transition: background-color 120ms ease-out; }
.row:hover { background: @raised; border-left-color: @green; color: @fg; }
.row:active { background: @line; }
.key { font-weight: 700; color: @fg; }
button:disabled { opacity: 0.35; }
button:focus { outline-color: @green; outline-style: solid; outline-width: 1px; outline-offset: -2px; }

.dot { min-width: 6px; min-height: 6px; background: @faint; }
.dot.ok { background: @green; } .dot.bad { background: @red; } .dot.warn { background: @amber; }
.st { font-size: 11px; color: @mutedfg; }
.st.ok { color: @green; } .st.bad { color: @red; } .st.warn { color: @amber; }

notebook, notebook stack, notebook > stack > * { background: @bg; }
notebook, notebook:focus, notebook > stack, notebook > header { outline: none; border: none; }
notebook header { background: @bg; border-bottom: 1px solid @line; }
notebook tab { padding: 4px 14px; color: @mutedfg; min-height: 26px; border-right: 1px solid @line; transition: color 120ms ease-out; }
notebook tab:hover { color: @fg2; }
notebook tab:checked { color: @fg; background: @bg; box-shadow: inset 0 -1px @green; }
.tabclose { padding: 0 3px; min-width: 16px; min-height: 16px; border: none; background: transparent; background-image: none;
            box-shadow: none; color: @faint; font-size: 11px; }
.tabclose:hover { color: @red; }

.h1 { font-size: 15px; font-weight: 700; color: @fg; }
.meta { color: @mutedfg; font-size: 11px; }
.thead { color: @mutedfg; font-size: 11px; padding: 0 0 8px 0; border-bottom: 1px solid @border; }
.trow { padding: 12px 0; border-bottom: 1px solid @line; }
.hint { color: @mutedfg; }
.act { background: transparent; background-image: none; color: @fg2; border: 1px solid @border; min-height: 26px; min-width: 64px;
       padding: 0 12px; box-shadow: none; transition: background-color 120ms ease-out, color 120ms ease-out, border-color 120ms ease-out; }
.act:hover { color: @bg; background: @green; border-color: @green; }
.pick { min-width: 52px; }
.pick:checked { color: @green; background: alpha(@green, 0.10); border-color: @green; }
.pick:checked:hover { color: @bg; background: @green; }
.go { min-width: 96px; }
.field { background: @surface; color: @fg; border: 1px solid @border; padding: 6px 10px; min-height: 28px; box-shadow: none; caret-color: @green; }
.field:focus { border-color: @green; }
.inbar { background: @bg; border-top: 1px solid @border; padding: 16px 28px 8px 28px; }
.inq { color: @amber; }
button.start { color: @green; border-color: @green; }
button.start:hover { color: @bg; background: @green; }
button.stop { color: @red; border-color: alpha(@red, 0.6); }
button.stop:hover { color: @bg; background: @red; border-color: @red; }
.statusbar { background: @surface; border-top: 1px solid @line; padding: 3px 18px; }
.statusbar label { color: @mutedfg; font-size: 11px; }

.jobhead { padding: 18px 26px 12px 26px; border-bottom: 1px solid @line; }
.jobtitle { font-size: 15px; font-weight: 700; }
.state { font-size: 11px; font-weight: 700; color: @mutedfg; }
.state.run { color: @cyan; } .state.ok { color: @green; } .state.fail { color: @red; } .state.wait { color: @amber; } .state.stop { color: @amber; }
.stats { color: @mutedfg; font-size: 12px; }
.jobnow { color: @mutedfg; font-size: 11px; }
.pct { color: @fg2; font-size: 11px; }
.pct.fail { color: @red; }

progressbar trough { min-height: 2px; background: @line; border: none; border-radius: 0; }
progressbar progress { min-height: 2px; background: @green; border: none; border-radius: 0; }
progressbar.run progress { background: @cyan; }
progressbar.fail progress { background: @red; }
progressbar.thin trough, progressbar.thin progress { min-height: 1px; }
.scanbar trough { background: transparent; }

list { background: @bg; }
list row { padding: 0; transition: background-color 120ms ease-out; }
list row:hover { background: @surface; }
.step { padding: 5px 26px; }
.step.run { background: alpha(@cyan, 0.04); }
.tag { font-weight: 700; }
.tag.ok { color: @green; } .tag.fail { color: @red; } .tag.warn, .tag.wait { color: @amber; }
.tag.run { color: @cyan; } .tag.info { color: @faint; }
.steptitle { color: @fg; }
.stepdetail { color: @mutedfg; font-size: 11px; }
.steptime { color: @faint; font-size: 12px; }

expander title { padding: 7px 26px; color: @mutedfg; }
expander title:hover { color: @fg; }
.console { background: @bg; color: @fg; font-family: "Ubuntu Sans Mono", "Noto Sans Mono CJK KR", monospace; }
.console text { background: @bg; color: @fg; }
vte-terminal { padding: 10px 16px; }
scrollbar slider { border-radius: 0; background: @border; min-width: 5px; }
tooltip, tooltip * { background: @raised; color: @fg; border-radius: 0; }
"""
CSS = "".join(f"@define-color {k} {v};\n" for k, v in T.items()) + CSS

PALETTE = ["#0A0B0C", "#E5534B", "#6FCF97", "#D9A441", "#6C9EF8", "#B392F0", "#5AB4C8", "#A3A9AF",
           "#41474D", "#F47067", "#8DDBA8", "#E8BE6A", "#8EB6FA", "#C9B1F5", "#7CCBDB", "#D6D9DC"]
TAG = {"ok": " OK ", "fail": "FAIL", "warn": "WARN", "wait": "WAIT", "info": " ·· "}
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
        self.tag.set_width_chars(4)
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
        self.tag.set_text(f" {SPIN[self.frame % 4]}  ")
        self.frame += 1
        return True


class Job(Gtk.Box):
    """작업 하나: 진행 현황(KPI · 전체 게이지 · 타임라인) + (접힌) 상세 로그/입력 터미널."""

    def __init__(self, app, title, cmd, total=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.app, self.name = app, title
        self.console = cmd in CONSOLE  # 대화형 콘솔: 타임라인 대신 출력 창 + 매 프롬프트마다 입력 바
        self.running, self.cur, self.waiting = True, None, None
        self.counts = {"steps": 0, "ok": 0, "fail": 0}
        self.total, self.units = total, 0   # 진행률: 끝난 단위 수 / 전체 (모르면 펄스)
        self.start = time.time()
        self.last_data, self.last_line, self.offset = time.time(), "", 0
        self.feed = LineFeed()
        os.makedirs(LOG_DIR, exist_ok=True)
        self.log = os.path.join(LOG_DIR, f"{time.strftime('%Y%m%d_%H%M%S')}_{cmd.split()[0]}.log")

        # ── 머리말: 제목 · 상태 칩 · KPI · 전체 게이지 · 최근 출력
        head = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12), "jobhead")
        top = Gtk.Box(spacing=14)
        top.pack_start(label(title, "jobtitle"), False, False, 0)
        self.chip = css(Gtk.Label(label=CHIP["run"], valign=Gtk.Align.CENTER), "state", "run")
        top.pack_start(self.chip, False, False, 0)
        logbtn = css(Gtk.Button(label="log", image=icon("file-text", T["fg2"], 14), always_show_image=True), "act")
        logbtn.set_valign(Gtk.Align.CENTER)
        logbtn.set_tooltip_text(self.log)
        logbtn.connect("clicked", lambda *_: Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(self.log), None))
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
        self.pack_start(self.scroll, True, True, 0)

        # ── 작업용 pty: 화면에는 보이지 않는다. 출력은 로그 파일(log 버튼)로, 입력은 아래 입력 바로만
        self.term = Vte.Terminal()
        self.term.set_font(Pango.FontDescription.from_string("Noto Sans Mono CJK KR 10"))
        self.term.set_colors(rgba(T["fg"]), rgba(T["surface"]), [rgba(c) for c in PALETTE])
        self.term.set_scrollback_lines(20000)
        self.term.connect("child-exited", self.on_exit)
        self.term.set_no_show_all(True)
        self.pack_end(self.term, False, False, 0)
        # 입력 대기 → 화면의 선택지를 버튼으로, 선택지가 없으면 값 입력 필드로
        self.inbar = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "inbar")
        self.inbar.set_no_show_all(True)
        self.pack_end(self.inbar, False, False, 0)
        self.recent = []

        self.add_step(f"{title} start", "info", unit=False)
        env = [f"{k}={v}" for k, v in os.environ.items() if k != "COLUMNS"] + ["TERM=xterm-256color", "BI_INLINE=1"]
        # script: 작업에 진짜 pty 를 주면서(-q 조용히, -f 즉시 기록, -e 종료코드 전달) 로그 파일로 남긴다
        argv = ["script", "-qfec", shlex.join([CLI, *cmd.split()]), self.log]
        self.term.spawn_async(Vte.PtyFlags.DEFAULT, HERE, argv, env, GLib.SpawnFlags.SEARCH_PATH,
                              None, None, -1, None, self.on_spawn, None)
        GLib.timeout_add(200, self.poll)
        GLib.timeout_add(1000, self.tick)
        self.tick()

    # ── 진행률
    def progress(self):
        if self.total:
            f = min(self.units / self.total, 0.97 if self.running else 1.0)
            self.gauge.set_target(f)
            self.pct.set_text(f"{min(self.units, self.total)}/{self.total}  {int(f * 100)}%")
        else:
            self.gauge.pulse_mode()
            self.pct.set_text(f"step {self.counts['steps'] - 1}")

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
        m = re.search(r"단계 (\d+) / (\d+)", clean(line))  # setup 스크립트는 전체 단계 수를 알려준다
        if m:
            self.total, self.units = int(m[2]), int(m[1]) - 1
        ev = classify(line)
        if not ev:
            return
        kind, text = ev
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

    def poll(self):
        """로그 파일의 새 출력 → 단계 갱신. 줄바꿈 없이 멈춘 출력은 입력 대기로 본다."""
        try:
            with open(self.log, "rb") as f:
                f.seek(self.offset)
                data = f.read()
                self.offset = f.tell()
        except OSError:
            data = b""
        if data:
            self.last_data = time.time()
            text = data.decode("utf-8", "replace")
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
        elif self.running and not self.waiting and time.time() - self.last_data > 0.8:
            p = clean(self.feed.partial())
            last = self.recent[-1] if self.recent else ""
            if not p and re.search(r"[?:>]\s*$", last) and time.time() - self.last_data > 2:
                p = last.strip()  # 줄바꿈으로 끝나는 프롬프트도 입력 대기로 (터미널 없이 입력할 길이 이것뿐)
            if p:
                text = p if re.search(r"[0-9A-Za-z가-힣]", p) else self.last_line  # └─# · ❯ 같은 기호만 있으면 앞 줄
                text = re.sub(r"\s*[\[(]\s*[yY]\s*/\s*[nN]\s*[\])]:?", "", text)  # 단계 제목에선 [y/N] 생략
                kind = "연결 대기" if re.search(r"연결|connect|JTAG", text, re.I) else "입력 대기"  # 케이블·장치 vs 값·선택
                self.waiting = self.add_step(f"{kind} — {text}", "wait")
                self.set_chip("wait")
                hide = secret(self.recent, p)
                self.show_inbar(text, [] if self.console else options(self.recent, p), hide)  # 콘솔은 항상 값 입력  # 선택지 없으면 값 입력 필드(sudo 비밀번호 등)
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
            b.connect("clicked", lambda _b, kk=key: self.send(kk))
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

    def send(self, key):
        self.hide_inbar()
        self.term.feed_child((key + "\r").encode())

    def tick(self):
        s = int(time.time() - self.start)
        c = self.counts
        self.stats.set_markup(
            f"elapsed <span foreground='{T['fg']}'>{s // 60:02d}:{s % 60:02d}</span>    "
            f"steps <span foreground='{T['fg']}'>{c['steps']}</span>    "
            f"pass <span foreground='{T['green']}'>{c['ok']}</span>    "
            f"fail <span foreground='{T['red'] if c['fail'] else T['fg']}'>{c['fail']}</span>    "
            f"started <span foreground='{T['fg2']}'>{self.started}</span>")
        return self.running

    def on_spawn(self, _term, pid, err, *_):
        if pid != -1 and not err:
            return
        self.running = False
        self.finish_cur("fail")
        self.add_step("spawn failed", "fail", unit=False).set("fail", err.message if err else "")
        self.set_chip("fail", "FAILED · SPAWN")
        self.tick()

    def on_exit(self, _term, status):
        self.running = False
        self.hide_inbar()
        self.poll()
        for line in self.feed.feed("\n"):
            self.handle(line)
        rc = os.waitstatus_to_exitcode(status) if status >= 0 else status
        if self.waiting:
            self.waiting.set("ok")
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
            f = min(self.units / self.total, 1.0) if self.total else 1.0
            self.gauge.set_target(f)
            self.pct.set_text(f"{int(f * 100)}%")
            self.pct.get_style_context().add_class("fail")
        self.tick()
        self.app.refresh_status()


class App(Gtk.Window):
    def __init__(self):
        super().__init__(title="XP2 Console")
        self.set_default_size(1240, 800)
        if os.path.exists(ICON):
            self.set_icon_from_file(ICON)  # 작업 표시줄 아이콘만 유지
        self.devviews = {}   # 장비 -> [(카드, 태그, 근거)]  사이드바 + 홈 타일
        self.buttons = {}    # 장비 -> [실행 버튼]
        self.files = {}      # 장비 -> 선택 버전의 실행 파일 경로
        self.scanning = False

        self.hb = Gtk.HeaderBar(show_close_button=True)
        self.hb.set_custom_title(Gtk.Box())  # 가운데 제목 대신 왼쪽 정렬 브랜드
        brand = Gtk.Box(spacing=8)
        brand.pack_start(label("xp2", "brand", "accent"), False, False, 0)
        brand.pack_start(label("console", "brand"), False, False, 0)
        self.ver = label("", "brandver")
        brand.pack_start(self.ver, False, False, 6)
        self.hb.pack_start(brand)
        rescan = css(Gtk.Button(label="rescan", image=icon("refresh-cw", T["fg2"], 14), always_show_image=True), "act")
        rescan.set_valign(Gtk.Align.CENTER)
        rescan.connect("clicked", lambda *_: self.refresh_status(force=True))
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
        outer.pack_start(root, True, True, 0)
        root.pack_start(self.build_sidebar(), False, False, 0)
        self.nb = Gtk.Notebook(scrollable=True)
        self.nb.append_page(self.build_home(), Gtk.Label(label="update"))
        self.nb.connect("switch-page", lambda _nb, page, _n: fade_in(page))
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
        self.watch()

    def device_view(self, key, dot, st, hint):
        self.devviews.setdefault(key, []).append((dot, st, hint))

    def build_sidebar(self):
        box = css(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "sidebar")
        box.pack_start(label("UPDATE", "section"), False, False, 0)
        for key, cmd, _go in DEVICES:
            row = css(Gtk.Button(), "row")
            h = Gtk.Box(spacing=10)
            dot = css(Gtk.Box(valign=Gtk.Align.CENTER), "dot")
            h.pack_start(dot, False, False, 0)
            h.pack_start(icon(ICONS[key]), False, False, 0)
            h.pack_start(label(key, "key"), False, False, 0)
            st = css(Gtk.Label(label="···"), "st")
            h.pack_end(st, False, False, 0)
            row.add(h)
            row.connect("clicked", lambda _b, c=cmd, k=key: self.open_job(k, c))
            box.pack_start(row, False, False, 0)
            self.device_view(key, dot, st, row)  # 원인 문구는 툴팁으로만
            self.buttons.setdefault(key, []).append(row)
        for section, items in MENU:
            box.pack_start(label(section, "section"), False, False, 0)
            for cmd, title in items:
                btn = css(Gtk.Button(), "row")
                h = Gtk.Box(spacing=10)
                h.pack_start(icon(ICONS[cmd]), False, False, 0)
                h.pack_start(label(title), False, False, 0)
                btn.add(h)
                btn.connect("clicked", lambda _b, c=cmd, t=title: self.open_job(t, c))
                box.pack_start(btn, False, False, 0)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.add(box)
        scroll.set_size_request(210, -1)
        return scroll

    def build_home(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=28, margin_top=24)
        top = Gtk.Box(margin_bottom=18)
        top.pack_start(label("Update", "h1"), False, False, 0)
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
                                 (0, label("DETAIL"), True)), "thead"), False, False, 0)
        for key, cmd, go_text in DEVICES:
            dot = css(Gtk.Box(valign=Gtk.Align.CENTER, halign=Gtk.Align.START), "dot")
            st = css(Gtk.Label(label="···", xalign=0), "st")
            hint = label("", "hint")
            hint.set_ellipsize(Pango.EllipsizeMode.END)
            go = css(Gtk.Button(label=go_text), "act")
            go.connect("clicked", lambda _b, c=cmd, k=key: self.open_job(k, c))
            cell = Gtk.Box()  # 고정 폭 칸 안에 6px 점 — 점 자체가 늘어나지 않게
            cell.pack_start(dot, False, False, 0)
            row = cols((22, cell, False), (90, label(key, "key"), False), (150, st, False), (0, hint, True), (0, go, False))
            page.pack_start(css(row, "trow"), False, False, 0)
            self.device_view(key, dot, st, hint)
            self.buttons.setdefault(key, []).append(go)
        return page

    # ── 장비 인식 (xp2console status-kv) ───────────────────────
    def jobs(self):
        return [p for p in self.nb.get_children() if isinstance(p, Job)]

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
        for proc in self.monitors:
            proc.force_exit()
        Gtk.main_quit()

    def refresh_status(self, force=False):
        busy = any(j.running for j in self.jobs())
        if not force and busy:
            return True  # 주기 점검은 작업 중엔 쉼
        if self.scanning:
            self.pending = True  # 점검 중에 온 이벤트는 끝난 뒤 한 번 더
            return True
        self.scanning = True
        self.scanbar.pulse_mode()
        self.scanrev.set_reveal_child(True)
        # 작업 중엔 adb·fastboot 가 플래시와 USB 를 다툴 수 있어 가벼운 점검(LIGHT: AD·MCU 만)
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        if busy:
            launcher.setenv("LIGHT", "1", True)
        launcher.spawnv([CLI, "status-kv"]).communicate_utf8_async(None, None, self.on_status)
        return True

    def on_status(self, proc, res):
        self.scanning = False
        self.scanrev.set_reveal_child(False)
        if self.pending:
            self.pending = False
            GLib.idle_add(lambda: (self.refresh_status(force=True), False)[1])
        try:
            _, out, _ = proc.communicate_utf8_finish(res)
        except GLib.Error:
            return
        sw = "—"
        for line in (out or "").splitlines():
            key, state, val, why = (line.split("\t") + ["", "", ""])[:4]
            if key == "SW":
                sw = val
            elif key == "FILE":
                self.files[state] = val
            for dot, st, hint in self.devviews.get(key, []):
                restyle(dot, state, STATES)
                restyle(st, state, STATES)
                st.set_text(val.upper())
                if isinstance(hint, Gtk.Label):
                    hint.set_text(why)
                else:
                    hint.set_tooltip_text(f"{key} · {val} — {why}" if why else f"{key} · {val}")
            for b in self.buttons.get(key, []):
                b.set_sensitive(state != "off")  # 실행 파일이 없을 때만 막는다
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
                return len(re.findall(r"'\S+\s+\d+\.\d+\.\d+\.\d+'", open(os.path.join(HERE, "tools", "ping_xp2.sh")).read())) or None
            except OSError:
                return None
        if cmd == "ivi" and self.files.get("IVI"):
            return count_fastboot(self.files["IVI"])
        return None

    def open_job(self, title, cmd):
        # 가이드: AD Main + IVI, AD Sub + CWC 는 동시에. 같은 장비 두 번 · IVI + CWC(둘 다 adb)만 확인
        busy = {j.name for j in self.jobs() if j.running}
        if title in busy:
            msg = f"{title} 작업이 이미 진행 중입니다. 같은 장비를 동시에 업데이트하면 실패할 수 있습니다."
        elif title in ("IVI", "CWC") and busy & {"IVI", "CWC"}:
            msg = "IVI와 CWC는 둘 다 adb를 사용합니다. 가이드 순서는 AD Main + IVI → AD Sub + CWC입니다."
        else:
            msg = None
        if msg and not self.confirm("동시 실행 확인", msg + "\n그래도 시작할까요?"):
            return
        job = Job(self, title, cmd, self.total_for(cmd))
        head = Gtk.Box(spacing=8)
        head.pack_start(Gtk.Label(label=title), False, False, 0)
        x = css(Gtk.Button(image=icon("x", T["faint"], 12)), "tabclose")
        x.set_tooltip_text("탭 닫기")
        x.connect("clicked", lambda *_: self.close_job(job))
        head.pack_start(x, False, False, 0)
        head.show_all()
        idx = self.nb.append_page(job, head)
        self.nb.set_tab_reorderable(job, True)
        job.show_all()
        self.nb.set_current_page(idx)

    def confirm(self, title, msg):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.WARNING,
                              buttons=Gtk.ButtonsType.OK_CANCEL, text=title)
        d.format_secondary_text(msg)
        ok = d.run() == Gtk.ResponseType.OK
        d.destroy()
        return ok

    def close_job(self, job):
        if job.running and not self.confirm("작업이 아직 실행 중입니다",
                                            f"{job.name} — 닫으면 강제 종료됩니다. 플래시 중이면 보드가 손상될 수 있습니다."):
            return
        self.nb.remove_page(self.nb.page_num(job))  # 터미널 파괴 → 남은 자식은 SIGHUP

    def on_delete(self, *_):
        running = [j.name for j in self.jobs() if j.running]
        if running and not self.confirm("작업이 아직 실행 중입니다",
                                        f"{', '.join(running)} — 창을 닫으면 강제 종료됩니다. 플래시 중이면 보드가 손상될 수 있습니다."):
            return True
        return False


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
