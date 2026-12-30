"""진행 현황 파서 자가검증: python3 tests/test_progress.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gui"))
from progress import auto_answer, hint, options, secret, LineFeed, classify, is_input_prompt, percentage  # noqa: E402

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
    "  === [Step 2/4] adb root · reboot bootloader ===": ("step", "Step 2/4 · adb root · reboot bootloader"),
    "  [CMD] adb reboot bootloader": ("cmd", "adb reboot bootloader"),
    "++[CMD] fastboot flash aop_a aop.mbn": ("cmd", "fastboot flash aop_a aop.mbn"),
    "+[CMD] echo 'flash done'": None,
    "+[CMD] '[' 0 -eq 3 ']'": None,
    "+[CMD] result=0": None,
    "  [CMD] VLAN_AUTO=1 bash setup/vlan.sh": ("cmd", "VLAN_AUTO=1 bash setup/vlan.sh"),
}
for line, want in cases.items():
    got = classify(line)
    assert got == want, f"{line!r}: {got} != {want}"

f = LineFeed()
assert f.feed("a\r\nprog 10%\rprog 100%\nhalf") == ["a", "prog 100%"]
assert f.partial() == "half"
assert f.feed("-line\n  ❯ ") == ["half-line"] and f.partial() == "  ❯ "
assert f.feed("x" * 10000 + "\rlatest") == []
assert f.partial() == "latest"
f = LineFeed()
assert f.feed("100%\r") == [] and f.partial() == ""
assert f.feed("\n") == ["100%"]
menu = ["IVI  v0.7.1.1", "", "1  Start", "2  Version Change", "3  Exit", "", "선택"]
assert is_input_prompt(menu, "❯")  # xp2console 메뉴 프롬프트 → 버튼 (안 되면 RUNNING 에서 멈춤)
assert is_input_prompt(["MCU  Target  0.7.1.1", "1  XVC", "6  All", "선택"], "  ❯ ")
assert not is_input_prompt(["Flashing"], "Flashing Total 81.0% (580/716)")
cwc = ["  1  USB · adb → EDL → nand + emmc", "  2  SSH · 10.0.0.61 → emmc", "", "  업데이트 방식"]
assert options(cwc, "  ❯ ") == [("1", "USB · adb → EDL → nand + emmc"), ("2", "SSH · 10.0.0.61 → emmc")]
cwc3 = cwc[:2] + ["  3  SSH · flash_tool → nand + emmc"] + cwc[2:]
assert options(cwc3, "  ❯ ")[2] == ("3", "SSH · flash_tool → nand + emmc")
assert hint(["Password 1/2: "]).startswith("①") and hint(["Password 2/2: "]).startswith("②")
assert secret(["  재부팅 후 비밀번호 (재부팅 전과 같으면 Enter)"], "  ❯ ")  # Enter 안내가 있어도 가린 입력창
assert secret([], "Password before reboot: ")
assert classify("  [TOTAL] 41") == ("total", "41")
assert classify("11:33:55: INFO: {<program> FILE: 'boot.img'}") == ("sub", "boot.img")
assert hint([], "Password before reboot: ").startswith("① 지금 CWC")
assert hint(["  재부팅 후 비밀번호 (재부팅 전과 같으면 Enter)"], "  ❯ ").startswith("② 업데이트 후")
assert "우분투" in hint([], "[sudo] a11966 암호: ")
assert hint([], "root@10.0.11.0's password: ").startswith("AD 비밀번호")
assert hint(["  1  Start"], "  ❯ ") is None
# 진행 출력은 입력 대기가 아니다 — 지난 줄의 'Password before reboot:' 가 남아 있어도
ssh = ["### Start full-flashing without nand (SSH Mode)", "Password before reboot: ", "### ping for up state"]
for p in ("### wait for ssh responsiveness", "### wait for ssh responsiveness.", ".", "..........."):
    assert not is_input_prompt(ssh, p), p
assert is_input_prompt(ssh, "Password before reboot: ")
assert auto_answer([], "Does the disk layout look correct? (Y/N): ")[0] == "y"
assert auto_answer([], "Password before reboot: ") is None
assert auto_answer(["  [AD NEXT] 2", "1. 10.0.11.0"], "Choice: ") == ("2", "AD 다음 대상 → 2 (Sub)")
assert auto_answer(["1. 10.0.11.0"], "Choice: ") is None  # 첫 실행은 사용자가 고른다
assert auto_answer(["  [AD NEXT] 2", "Choice: 2", "x"], "Choice: ") is None  # 한 번 쓴 표시는 다시 안 씀
print("progress OK")

assert percentage("  진행률  81%  580/716") == 81.0
assert percentage("Flashing Total |████| 81.0% (580/716)") == 81.0
assert round(percentage("Flashing Total [10.0.12.0] 121/716"), 1) == 16.9
assert percentage("작업 진행 중") is None
assert not is_input_prompt([], "Flashing Total [10.0.12.0] |")
assert not is_input_prompt([], "Flashing Total [10.0.12.0] | | 81.0% (580/716)")
assert is_input_prompt([], "비밀번호:")
assert is_input_prompt(["대상 업데이트를 시작할까요?"], "대상 업데이트를 시작할까요? [Y/N]")
print("percentage OK")

# 입력 대기 버튼
from progress import options  # noqa: E402
assert options(["  1  RH", "  2  RR", "", "  선택"], "❯") == [("1", "RH"), ("2", "RR")]
assert options(["  1  N", "  2  K", "  3  N → K"], "❯") == [("1", "N"), ("2", "K"), ("3", "N → K")]
assert options(["   [1] 기본 IVI 경로 즉시 업데이트 (v0.7.1.1-001 / ff_all.sh)", "   [0] 메인 메뉴로 복귀", "────", "IVI MODE (1 / 2 / 3 / 0)"], "> ") \
    == [("1", "기본 IVI 경로 즉시 업데이트"), ("0", "메인 메뉴로 복귀")]
assert options(["  AD flash", "  시작할까요? [y/N]"], "❯") == [("y", "Start"), ("n", "Stop")]
assert options(["  대상 v0.7.1.1 버전으로 업데이트할까요? [y/N]"], "❯") \
    == [("y", "Start"), ("n", "Stop")]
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

# Plan: 단계별 예상 시간(지난 성공 기록)으로 전체 % · 남은 시간, 입력 대기는 빼고 잰다
import tempfile as _tf, os as _os
from progress import Plan
_d = _tf.mkdtemp(); _p = _os.path.join(_d, "d.json")
pl = Plan(_p, "CWC")
pl.stage(1, 2, 0); s, f, sl, tl, g = pl.estimate(None, 10)
assert (s, f, sl, tl) == (0.0, 0.0, None, None)          # 기록 없음 → 같은 비중 · 남은 시간 모름
pl.stage(2, 2, 10); pl.hold(20); pl.release(50)           # 2단계 중 30초 입력 대기
pl.commit(110)                                            # 1단계 10초 · 2단계 100-30=70초
assert Plan(_p, "CWC").hist == {"CWC": {"2": {"1": 10.0, "2": 70.0}}}, Plan(_p, "CWC").hist
pl = Plan(_p, "CWC"); pl.stage(1, 2, 0)
s, f, sl, tl, g = pl.estimate(None, 5)                    # 예상 10초 중 5초 → 단계 50%(추정), 전체 5/80
assert g and s == 0.5 and abs(f - 5 / 80) < 1e-9 and sl == 5 and tl == 75
pl.stage(2, 2, 10); s, f, sl, tl, g = pl.estimate(0.25, 30)  # 실제 진행 25% 를 20초에 → 단계 남음 60초
assert not g and sl == 60 and tl == 60 and abs(f - (10 + 0.25 * 70) / 80) < 1e-9
s, f, sl, tl, g = pl.estimate(None, 500)                  # 예상보다 늦으면 95% 에서 멈추고 남음 0
assert s == 0.95 and sl == 0
pl.commit(110); assert Plan(_p, "CWC").hist["CWC"]["2"] == {"1": 10.0, "2": 85.0}  # 0.5·70 + 0.5·100
assert Plan(_os.path.join(_d, "없음.json"), "X").expected(3) is None
open(_p, "w").write("{깨짐"); assert Plan(_p, "CWC").hist == {}
print("plan OK")
assert classify('flashed "cdt" successfully') == ("sub", "cdt")             # qdl (IVI PCAT) 파일 하나 끝
assert hint([], "root@10.0.13.0's password: ").startswith("IVI PVM 비밀번호")
print("pcat progress OK")
assert hint(["  1  UFS만 (권장 · 일반 복구)"], "복구 범위").startswith("1 UFS만"); print("pcat hint OK")
