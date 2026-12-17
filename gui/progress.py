"""작업 출력 → 진행 현황 이벤트. GUI 와 분리해 단독 테스트 가능 (tests/test_progress.py).

classify(line) -> (종류, 문구) | None
  step      새 단계 시작 (이전 단계는 완료 처리)
  ok/fail   현재 단계 완료/실패 (단계가 없으면 한 줄 추가)
  row_ok/row_fail  독립 결과 한 줄 (PING 대상별 등)
  warn      주의 한 줄
  info      현재 단계의 상세 문구로만 표시
"""
import re

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][0-9A-Za-z]|[\x00-\x08\x0b-\x1f\x7f]")
TS = re.compile(r"^\[\d\d:\d\d:\d\d\]\s*")          # flash_tool 로그의 [hh:mm:ss]
RULER = set("━─═-=┌└│┐┘┃ ·")
SCRIPT_NOISE = re.compile(r"COMMAND_EXIT_CODE=|^(?:Script|스크립트) (?:started|done|시작|끝남)")  # util-linux script 머리/꼬리

RULES = [
    # flash_tool (AD/CWC):  === [Step 2] Connecting via SSH ===
    (re.compile(r"=== \[Step (\d+)\] (.+?) ==="), "step", lambda m: f"Step {m[1]} · {m[2]}"),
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


def classify(line):
    s = clean(line)
    if not s or set(s) <= RULER or SCRIPT_NOISE.search(s):
        return None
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
        return [l.rstrip("\r").rsplit("\r", 1)[-1] for l in lines]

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


def options(lines, prompt=""):
    """최근 출력 줄들(clean 된 것)과 프롬프트로 [(보낼 키, 버튼 이름)] — 못 찾으면 []."""
    if secret(lines, prompt):  # sudo · ssh · 보드 비밀번호 → 버튼 대신 입력 필드 (위에 남은 메뉴·y/N 보다 우선)
        return []
    tail = " ".join([prompt] + [l for l in lines[-2:]])
    if YESNO.search(tail):  # 시작/적용 확인은 Start/Stop, 그 밖의 질문(디스크 레이아웃 등)은 Yes/No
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
