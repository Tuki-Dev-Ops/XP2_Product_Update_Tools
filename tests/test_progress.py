"""진행 현황 파서 자가검증: python3 tests/test_progress.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gui"))
from progress import secret, LineFeed, classify  # noqa: E402

cases = {
    "[19:19:59] === [Step 2] Connecting via SSH ===": ("step", "Step 2 · Connecting via SSH"),
    "\x1b[1;36m━━━━\x1b[0m": None,
    "  단계 03 / 07  |  warp-svc 데몬 확인": ("step", "warp-svc 데몬 확인"),
    "  \x1b[32m│\x1b[0m \x1b[1m>> FASTBOOT INTERFACE HANDSHAKE\x1b[0m": ("step", "FASTBOOT INTERFACE HANDSHAKE"),
    "Sending 'aop_a' (200 KB)                           OKAY [  0.010s]": ("step", "fastboot flash aop_a"),
    "Sending sparse 'super' 1/12 (262140 KB)": ("step", "fastboot flash super"),
    "  AD(main)   10.0.11.0     \x1b[1;32mOK\x1b[0m    1.2ms  eth0.129": ("row_ok", "AD(main)  10.0.11.0  응답"),
    "  GCS_RR     10.42.72.4    FAIL      wlp0s20f3": ("row_fail", "GCS_RR  10.42.72.4  응답 없음"),
    "  [+] PAYLOAD VERIFIED: /x/ff_all.sh": ("ok", "PAYLOAD VERIFIED: /x/ff_all.sh"),
    "  [-] 이미 다른 플래싱 세션이 실행 중입니다.": ("fail", "이미 다른 플래싱 세션이 실행 중입니다."),
    "[19:20:07] [10.0.12.0] Connection Failed: All provided passwords failed.": ("fail", "Connection Failed: All provided passwords failed."),
    "  ✔ VLAN 설정 완료": ("ok", "VLAN 설정 완료"),
    "  [!] 경고": ("warn", "경고"),
    '2026-12-15 13:57:12+09:00에 스크립트 끝남 [COMMAND_EXIT_CODE="1"]': None,
    'Script started on 2026-12-15 13:57:11+09:00 [COMMAND="x" TERM="xterm"]': None,
    "[19:19:53] Target Firmware: hpc-ad-qc8650": ("info", "Target Firmware: hpc-ad-qc8650"),
}
for line, want in cases.items():
    got = classify(line)
    assert got == want, f"{line!r}: {got} != {want}"

f = LineFeed()
assert f.feed("a\r\nprog 10%\rprog 100%\nhalf") == ["a", "prog 100%"]
assert f.partial() == "half"
assert f.feed("-line\n  ❯ ") == ["half-line"] and f.partial() == "  ❯ "
print("progress OK")

# 입력 대기 버튼
from progress import options  # noqa: E402
assert options(["  1  RH", "  2  RR", "", "  선택"], "❯") == [("1", "RH"), ("2", "RR")]
assert options(["  1  N", "  2  K", "  3  N → K"], "❯") == [("1", "N"), ("2", "K"), ("3", "N → K")]
assert options(["   [1] 기본 IVI 경로 즉시 업데이트 (v0.7.1.1-001 / ff_all.sh)", "   [0] 메인 메뉴로 복귀", "────", "IVI MODE (1 / 2 / 3 / 0)"], "> ") \
    == [("1", "기본 IVI 경로 즉시 업데이트"), ("0", "메인 메뉴로 복귀")]
assert options(["  AD flash", "  시작할까요? [y/N]"], "❯") == [("y", "Start"), ("n", "Stop")]
assert options(["### layout"], "Does the disk layout look correct? (Y/N):") == [("y", "Yes"), ("n", "No")]
# 비밀번호는 위에 메뉴·y/N 이 남아 있어도 입력 필드(선택지 없음) + 가림
menu = ["  1  Start", "  2  Version Change", "  3  Exit", "", "  선택", "  ❯ 1", "  CWC — v0.7.1.1", "  === [Step 4] nand ==="]
assert options(menu, "[sudo] password for user: ") == [] and secret(menu, "[sudo] password for user: ")
assert options(["  적용할까요? [y/N]", "  ❯ y"], "[sudo] password for user: ") == []
assert options(["  host"], "root@10.0.11.0's password: ") == []
assert options([], "  보드 root 비밀번호 (LBM 점검용 · 모르면 Enter): ") == []   # Enter 가 있어도 continue 아님
assert options([], "Enter passphrase for key '/root/.ssh/id_rsa': ") == []
q = "  enp3s0 에 VC 경로를 추가할까요? (sudo 비밀번호 필요 · 재부팅하면 풀림) [y/N] "
assert [k for k, _ in options([], q)] == ["y", "n"] and not secret([], q)   # 확인 질문은 Yes/No
assert options(menu, "값 입력: ") == []                                     # 옛 메뉴 아래 자유 입력 → 필드
assert not secret(["  1  Start"], "❯ ")
assert classify("  [대기] 연결 대기 — IVI fastboot 장치 (최대 90초)") == ("step", "연결 대기 — IVI fastboot 장치 (최대 90초)")
assert classify("  [+] 연결됨 — IVI fastboot 장치")[0] == "ok"
assert options(["  1  old", "  noise line", "  Enter = 메뉴로"], "❯") == [("", "continue")]
assert options(["random output"], "password:") == []
assert options(["  1  a", "  2  b", "[+] done", "  1  x", "  2  y"], "") == [("1", "x"), ("2", "y")]
assert [k for k, _ in options(["[1] a (v1 / x.sh)", "[2] b", "┄┄┄┄", "[0] back", "━━━━", "", "┌──(root@blackice)─[IVI MODE (1 / 2 / 3 / 0)]"], "└─#")] == ["1", "2", "0"]
print("options OK")
