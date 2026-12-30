"""작업 출력 → 진행 현황 이벤트. GUI 와 분리해 단독 테스트 가능 (tests/test_progress.py).

classify(line) -> (종류, 문구) | None
  step      새 단계 시작 (이전 단계는 완료 처리)
  ok/fail   현재 단계 완료/실패 (단계가 없으면 한 줄 추가)
  row_ok/row_fail  독립 결과 한 줄 (PING 대상별 등)
  warn      주의 한 줄
  info      현재 단계의 상세 문구로만 표시
  cmd       실행된 명령 (xp2console 의 [CMD] 줄 · ff_all.sh xtrace 의 +[CMD] 줄)
  total     지금 단계에서 처리할 항목 수 (xp2console 의 [TOTAL] n 줄)
  sub       단계 안 항목 하나 끝남 (CWC nand fh_loader 의 FILE 줄)
"""
import json
import os
import re

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][0-9A-Za-z]|[\x00-\x08\x0b-\x1f\x7f]")
TS = re.compile(r"^\[\d\d:\d\d:\d\d\]\s*")          # flash_tool 로그의 [hh:mm:ss]
RULER = set("━─═-=┌└│┐┘┃ ·")
SCRIPT_NOISE = re.compile(r"COMMAND_EXIT_CODE=|^(?:Script|스크립트) (?:started|done|시작|끝남)")  # util-linux script 머리/꼬리

CMD = re.compile(r"^\+*\[CMD\]\s*(.+)")
# xtrace 잡음: 셸 내장·대입·조건식은 명령 목록에서 뺀다
CMD_NOISE = re.compile(r"^(?:(?:echo|printf|test|local|read|sleep|true|false|cd|set|export|shift|return|exit|:|declare|unset|trap)(?:\s|$)|'?\[\[?'?\s|\w+=\S*$)")

RULES = [
    # flash_tool (AD/CWC):  === [Step 2] Connecting via SSH ===   xp2console stp:  === [Step 2/4] … ===
    (re.compile(r"=== \[Step (\d+)(?:/(\d+))?\] (.+?) ==="), "step",
     lambda m: f"Step {m[1]}{'/' + m[2] if m[2] else ''} · {m[3]}"),
    # setup/*.sh (common.sh):  단계 03 / 07  |  warp-svc 데몬 확인
    (re.compile(r"단계 \d+ / \d+\s*\|\s*(.+)"), "step", lambda m: m[1]),
    # blackice:  │ >> FASTBOOT INTERFACE HANDSHAKE
    (re.compile(r"^(?:│\s*)?>> (.+)"), "step", lambda m: m[1]),
    # fastboot (IVI ff_all.sh):  Sending 'aop_a' (200 KB)
    (re.compile(r"Sending (?:sparse )?'([^']+)'"), "step", lambda m: f"fastboot flash {m[1]}"),
    # ping_xp2.sh:  AD(main)   10.0.11.0     OK   1.2ms  eth0.129
    (re.compile(r"^(\S+)\s+(\d+\.\d+\.\d+\.\d+)\s+OK\b"), "row_ok", lambda m: f"{m[1]}  {m[2]}  응답"),
    (re.compile(r"^(\S+)\s+(\d+\.\d+\.\d+\.\d+)\s+FAIL\b"), "row_fail", lambda m: f"{m[1]}  {m[2]}  응답 없음"),
    (re.compile(r"^(?:\[\+\]|✔|✅|\[완료\])\s*(.*)"), "ok", lambda m: m[1]),
    (re.compile(r"^(?:\[-\]|✖|❌|\[실패[^\]]*\])\s*(.*)"), "fail", lambda m: m[1]),
    (re.compile(r"\b(?:FAILED|Connection Failed|ERROR)\b.*"), "fail", lambda m: m[0]),
    # xp2console wait_dev:  [대기] 연결 대기 — IVI fastboot 장치 (최대 90초) → 진행 중 단계, 다음 [+] 연결됨 에서 완료
    (re.compile(r"^\[대기\]\s*(.*)"), "step", lambda m: m[1]),
    (re.compile(r"^(?:\[!\]|!|\[주의\])\s*(.*)"), "warn", lambda m: m[1]),
]


def clean(s):
    return TS.sub("", ANSI.sub("", s)).strip()


PERCENT = re.compile(r"(?:진행률\s*)?(\d{1,3}(?:\.\d+)?)\s*%")
COUNT_PERCENT = re.compile(r"(?:^|[^\d])(\d+)\s*/\s*(\d+)(?!\d)")


def percentage(line):
    """스크립트가 내보낸 실제 퍼센트만 추출한다 (예: 진행률 81%, 81.0%)."""
    s = clean(line)
    m = PERCENT.search(s)
    if m:
        value = float(m[1])
    else:
        m = COUNT_PERCENT.search(s)
        if not m:
            return None
        done, total = int(m[1]), int(m[2])
        if total <= 0:
            return None
        value = done * 100.0 / total
    return min(max(value, 0.0), 100.0)


def classify(line):
    s = clean(line)
    if not s or set(s) <= RULER or SCRIPT_NOISE.search(s):
        return None
    m = re.match(r"^\[TOTAL\]\s*(\d+)", s)
    if m:
        return "total", m[1]
    m = re.search(r"\{<program> FILE: '([^']+)'\}", s)  # fh_loader (CWC nand)
    if m:
        return "sub", m[1]
    m = re.search(r'flashed "([^"]+)" successfully', s)  # qdl (IVI PCAT)
    if m:
        return "sub", m[1]
    m = CMD.match(s)
    if m:
        return None if CMD_NOISE.match(m[1]) else ("cmd", m[1])
    for rx, kind, fmt in RULES:
        m = rx.search(s)
        if m:
            return kind, (fmt(m).strip() or s)
    return "info", s


class LineFeed:
    """pty 출력 조각을 줄 단위로. \\r 진행바는 마지막 상태만 남긴다."""

    def __init__(self):
        self.buf = ""

    def feed(self, text):
        self.buf += text
        *lines, self.buf = self.buf.split("\n")
        completed = [l.rstrip("\r").rsplit("\r", 1)[-1] for l in lines]
        if "\r" in self.buf:
            if self.buf.endswith("\r"):
                self.buf = self.buf[:-1].rsplit("\r", 1)[-1] + "\r"
            else:
                self.buf = self.buf.rsplit("\r", 1)[-1]
        return completed

    def partial(self):
        return self.buf.rsplit("\r", 1)[-1]


# ── 입력 대기 시 화면의 선택지를 버튼으로 ─────────────────────────
# "[1] text" · "1) text" · "1. text" · "  1  text"(xp2console 메뉴) · 한 글자 키 "  s  text"
OPT = re.compile(r"^\s*(?:\[\s*(\d{1,2}|[A-Za-z])\s*\]|(\d{1,2})[.)]|(\d{1,2}|[a-z])(?=\s{2}))\s*(\S.*?)\s*$")
RULE = re.compile(r"^[\s\-=_~─━┄┈═·•]+$")
YESNO = re.compile(r"\[\s*y\s*/\s*n\s*\]|\(\s*y\s*/\s*n\s*\)", re.I)
SECRET = re.compile(r"password|passphrase|passcode|암호|비밀번호", re.I)


def question(lines, prompt=""):
    """지금 묻는 문장: 프롬프트에 글자가 있으면 그것, '❯' 같은 기호뿐이면 바로 위 줄."""
    if re.search(r"[0-9A-Za-z가-힣]", prompt):
        return prompt
    return next((l for l in reversed(lines) if l.strip()), "")


def secret(lines, prompt=""):
    """비밀번호를 묻는 중인가 — [y/N] 확인 질문("sudo 비밀번호 필요 … [y/N]")은 제외."""
    q = question(lines, prompt)
    return bool(SECRET.search(q)) and not YESNO.search(q)


def is_input_prompt(lines, prompt=""):
    """진행 출력(### wait… · 점 · %)이 아닌 실제 입력 프롬프트만 True — 판단은 지금 묻는 줄로만 (지난 출력의 'Password' 등은 무시)."""
    prompt = clean(prompt)
    if not prompt or re.fullmatch(r"[.\s·•]*", prompt) or percentage(prompt) is not None:
        return False
    q = question(lines, prompt)
    if secret(lines, prompt) or YESNO.search(q):
        return True
    if re.search(r"\benter\b|엔터|계속하려면", q, re.I):
        return True
    if re.search(r"[?:>❯\]]\s*$", prompt):  # ❯ = xp2console ask 프롬프트 (메뉴 · 값 입력)
        return True
    return bool(options(lines, prompt))  # 바로 위에 선택 메뉴가 있으면 입력 대기


# 사용자에게 묻지 않고 앱이 대신 답하는 질문 (업데이트 선택 · 비밀번호만 사람에게)
AUTO = [
    (re.compile(r"Does the disk layout look correct", re.I), "y", "디스크 레이아웃 확인 → y (CWC 스크립트 기본값)"),
]


def auto_answer(lines, prompt=""):
    """(보낼 키, 기록 문구) | None"""
    q = question(lines, prompt) + " " + clean(prompt)
    if re.search(r"Choice:\s*$", clean(prompt)):  # AD flash_tool: 앞 대상이 끝나면 CLI 가 [AD NEXT] N 으로 남은 대상을 알려 준다
        n = None
        for l in reversed(lines[-30:]):  # 이미 답한 'Choice: N' 줄이 먼저 나오면 이번 표시는 쓴 것 — 재시도엔 사람이 고른다
            if re.search(r"Choice:\s*\S", clean(l)):
                break
            if m := re.search(r"\[AD NEXT\] ([12])", clean(l)):
                n = m.group(1)
                break
        if n:
            return n, f"AD 다음 대상 → {n} ({'Main' if n == '1' else 'Sub'})"
    return next(((key, why) for rx, key, why in AUTO if rx.search(q)), None)


def options(lines, prompt=""):
    """최근 출력 줄들(clean 된 것)과 프롬프트로 [(보낼 키, 버튼 이름)] — 못 찾으면 []."""
    if secret(lines, prompt):  # sudo · ssh · 보드 비밀번호 → 버튼 대신 입력 필드 (위에 남은 메뉴·y/N 보다 우선)
        return []
    tail = " ".join([prompt] + [l for l in lines[-2:]])
    if YESNO.search(tail):
        if re.search(r"업데이트할까요", tail):
            return [("y", "Start"), ("n", "Stop")]
        go = re.search(r"시작|적용|start|진행", tail, re.I)
        return [("y", "Start" if go else "Yes"), ("n", "Stop" if go else "No")]
    if "enter" in (prompt + " " + (lines[-1] if lines else "")).lower():
        return [("", "continue")]  # 마지막 줄이 Enter 를 요구하면 위에 남은 옛 메뉴보다 우선
    opts, gap = [], 0
    for line in reversed(lines):  # 가장 최근 메뉴 블록만 — 질문 바로 위에 있어야 한다
        m = OPT.match(line)
        if m:
            name = re.sub(r"\s*\(.*\)\s*$", "", m[4]).strip()  # 뒤에 붙은 (버전 / 파일) 설명은 버린다
            opts.insert(0, (m[1] or m[2] or m[3], name or (m[1] or m[2] or m[3])))
        elif line.strip() and not RULE.match(line):  # 구분선(┄ ━ ═ ─)은 같은 메뉴로 본다
            if opts:
                break
            gap += 1
            if gap > 2:  # 질문 줄(선택 · 프롬프트) 위로 다른 출력이 있으면 옛 메뉴 → 선택지 없음(입력 필드)
                return []
    return opts


# ── 입력 대기 안내: 무엇을 넣어야 하는지 (비밀번호 종류 등) ─────────────────
HINTS = [
    (re.compile(r"Password 1/2", re.I), "① CWC 비밀번호 — 업데이트 가이드의 CWC 비밀번호 (지금 · 재부팅 전)"),
    (re.compile(r"Password 2/2", re.I), "② 업데이트 후 CWC 비밀번호 — 재부팅 전과 같으면 같은 값"),
    (re.compile(r"Password before reboot", re.I), "① 지금 CWC 비밀번호 — 업데이트 가이드의 CWC 비밀번호 (재부팅 전)"),
    (re.compile(r"Password after reboot|재부팅 후 비밀번호", re.I), "② 업데이트 후 CWC 비밀번호 — 재부팅 전과 같으면 비워 두고 Enter"),
    (re.compile(r"\[sudo\]|password for \S+:|sudo .*(?:암호|password)", re.I), "이 PC(우분투) 로그인 비밀번호 — 장비 비밀번호가 아닙니다"),
    (re.compile(r"10\.0\.1[12]\.0.*(?:password|암호)", re.I), "AD 비밀번호 — 업데이트 가이드의 AD 비밀번호"),
    (re.compile(r"10\.0\.0\.61.*(?:password|암호)", re.I), "CWC 비밀번호 — 업데이트 가이드의 CWC 비밀번호"),
    (re.compile(r"10\.0\.13\.0.*(?:password|암호)", re.I), "IVI PVM 비밀번호 — PCAT 가이드의 PVM 비밀번호"),
    (re.compile(r"Does the disk layout look correct", re.I), "위 파티션 표가 정상(오류 없이 출력)이면 Yes"),
    (re.compile(r"복구 범위"), "1 UFS만 — 일반 복구 (권장) · 2 전체 — Provisioning · CDT · SAIL · UFS (UFS 구성 자체가 깨졌을 때)"),
    (re.compile(r"업데이트 방식"), "1 USB — nand + emmc (기본) · 2 SSH — emmc만 · 3 SSH flash_tool — nand + emmc (USB 불필요)"),
]


def hint(lines, prompt=""):
    """지금 입력창에 무엇을 넣어야 하는지 한 줄 안내 — 모르면 None."""
    q = question(lines, prompt) + " " + clean(prompt)
    return next((text for rx, text in HINTS if rx.search(q)), None)


# ── 단계별 예상 시간 → 전체 진행률 · 남은 시간 ─────────────────────────
class Plan:
    """xp2console [Step i/N] 단계마다 지난 성공 때 걸린 시간을 기억해 (작업 · N 별)
    전체 % 를 단계 길이 비중으로, 남은 시간을 단계 예상 시간 합으로 계산한다.
    기록이 없으면 단계를 같은 비중으로 보고 남은 시간은 모른다(None). 입력 대기 시간은 빼고 잰다."""

    def __init__(self, path, key):
        self.path, self.key = path, key
        try:
            with open(path, encoding="utf-8") as f:
                self.hist = json.load(f)
        except (OSError, ValueError):
            self.hist = {}
        if not isinstance(self.hist, dict):
            self.hist = {}
        self.i = self.n = self.t0 = None
        self.paused, self.pause_at, self.done = 0.0, None, {}

    def expected(self, n):
        known = {}
        for k, v in self.hist.get(self.key, {}).get(str(n), {}).items():
            if str(k).isdigit() and isinstance(v, (int, float)) and v > 0:
                known[int(k)] = float(v)
        if not known:
            return None
        fill = sorted(known.values())[len(known) // 2]  # 기록 없는 단계는 중간값으로
        return [known.get(k, fill) for k in range(1, n + 1)]

    def elapsed(self, now):
        held = self.paused + (now - self.pause_at if self.pause_at is not None else 0.0)
        return max(now - self.t0 - held, 0.0)

    def stage(self, i, n, now):
        if self.i is not None and self.n == n and i != self.i:
            self.done[self.i] = self.elapsed(now)
        if i != self.i or n != self.n:
            self.i, self.n, self.t0, self.paused = i, n, now, 0.0
            self.pause_at = now if self.pause_at is not None else None

    def hold(self, now):  # 입력 대기 시작 (비밀번호 등) — 사람 속도는 단계 시간에서 뺀다
        if self.pause_at is None:
            self.pause_at = now

    def release(self, now):
        if self.pause_at is not None:
            self.paused += now - self.pause_at
            self.pause_at = None

    def estimate(self, sub, now):
        """sub: 단계 안 실제 진행(0~1) · 모르면 None
        → (단계 진행, 전체 진행, 단계 남은 초, 전체 남은 초, 추정 여부). 남은 초는 기록이 없으면 None."""
        i, n = self.i, self.n
        exp = self.expected(n)
        el = self.elapsed(now)
        if exp is None:
            s = sub or 0.0
            return s, (i - 1 + s) / n, None, None, False
        e = exp[i - 1]
        guess = sub is None
        s = min(el / e, 0.95) if guess else min(max(sub, 0.0), 1.0)
        step_left = el * (1 - s) / s if not guess and s >= 0.05 else max(e - el, 0.0)
        f = (sum(exp[:i - 1]) + s * e) / sum(exp)
        return s, f, step_left, step_left + sum(exp[i:]), guess

    def commit(self, now):
        """성공으로 끝났을 때만 기록 — 실패 · 재시도 · 중단 시간이 예상을 망치지 않게."""
        if self.i is None:
            return
        self.done[self.i] = self.elapsed(now)
        h = self.hist.setdefault(self.key, {}).setdefault(str(self.n), {})
        for k, v in self.done.items():
            old = h.get(str(k))
            h[str(k)] = round(v if not isinstance(old, (int, float)) else 0.5 * old + 0.5 * v, 1)  # 최근 쪽에 무게
        tmp = self.path + ".tmp"
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.hist, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            pass  # 기록 실패는 업데이트와 무관 — 다음엔 같은 비중으로 계산될 뿐
