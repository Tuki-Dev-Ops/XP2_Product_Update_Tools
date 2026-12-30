"""GUI 예외 처리: 로그 비밀번호 가림(원자적 교체 · 권한 600) · 진행 패널 오류가 타이머를 죽이지 않음. (DISPLAY 필요)"""
import contextlib, io, os, stat, sys, tempfile, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gui"))
import xp2gui as g  # noqa: E402

d = tempfile.mkdtemp()
log = os.path.join(d, "x.log")
open(log, "wb").write(b"Password: Secr3t!\r\n\xff\xfe raw\r\n")
os.chmod(log, 0o600)
g.Job.redact_log(types.SimpleNamespace(log=log, secrets={"Secr3t!"}))
data = open(log, "rb").read()
assert b"Secr3t!" not in data and b"******" in data and b"\xff\xfe raw" in data
assert stat.S_IMODE(os.stat(log).st_mode) == 0o600 and not os.path.exists(log + ".tmp")
with contextlib.redirect_stderr(io.StringIO()):
    g.Job.redact_log(types.SimpleNamespace(log=os.path.join(d, "none.log"), secrets={"abcd"}))  # 없는 파일도 예외 없이
    assert g.App.update_dock(types.SimpleNamespace(closing=False, _update_dock=lambda: 1 / 0)) is True
assert g.mask("pw abc", {"abc"}) == "pw abc"  # 4자 미만은 가리지 않음
assert g.eta(60, 0.5) == 60 and g.eta(1, 0.01) is None and g.clock(3725) == "1:02:05"
assert g.blocked("bad") and g.blocked("off") and not g.blocked("warn") and not g.blocked("ok") and g.GATE == {"vcheck": "NET", "ping": "NET", "sdv": "SDV", "nav": "NAV", "pcat": "PCAT"} and "vlan" not in g.GATE
print("gui safety OK")

# 장비 미연결이면 open_job 이 작업을 만들지 않고 알림 + 재점검 (Version Check 는 NET 기준)
for name, cmd, key in (("IVI", "ivi", "IVI"), ("Version Check", "vcheck", "NET"), ("Ping", "ping", "NET"), ("SDV Console", "sdv", "SDV"), ("Nav", "nav", "NAV"), ("IVI 복구", "pcat", "PCAT")):
    seen = []
    fake = types.SimpleNamespace(dev_state={key: ("bad", "Failed", "연결 없음")},
                                 alert=lambda t, m: seen.append(m), refresh_status=lambda force=False: seen.append(force))
    g.App.open_job(fake, name, cmd)
    assert seen[0].startswith("연결 없음") and seen[1] is True, seen
print("gating OK")

# 다른 업데이트 중에도 장비 점검 계속 — IVI 플래시 중에만 가벼운 점검(fastboot 생략)
J = lambda n, r=True: types.SimpleNamespace(name=n, running=r)
assert not g.usb_busy([J("AD"), J("MCU"), J("Nav"), J("CWC"), J("IVI", False)]) and g.usb_busy([J("AD"), J("IVI")])
print("usb_busy OK")

# 숨긴 진행 패널은 위젯까지 감춰 클릭을 가로채지 않는다 (페이드는 투명해도 자리를 차지)
from gi.repository import Gtk, GLib  # noqa: E402
fake = types.SimpleNamespace()
rev = g.App.build_dock(fake)
win = Gtk.Window(); ov = Gtk.Overlay(); ov.add(Gtk.Button(label="under")); ov.add_overlay(rev); win.add(ov); win.show_all()
assert not rev.get_visible(), "숨긴 패널이 보이는 상태"
g.App.show_dock(fake, True); assert rev.get_visible() and fake.dock.get_visible()
g.App.show_dock(fake, False)
ctx = GLib.MainContext.default(); t = GLib.get_monotonic_time()
while rev.get_visible() and GLib.get_monotonic_time() - t < 2_000_000:
    ctx.iteration(False)
assert not rev.get_visible(), "페이드가 끝난 뒤에도 패널이 자리를 차지"
win.destroy()
print("dock hide OK")

# 단계 진행: 지난 기록이 있으면 단계 줄에 '단계 N% · 남음' · 전체 남은 시간 (Job.progress 를 실제 코드로)
import json as _json
_dp = os.path.join(d, "dur.json"); _json.dump({"CWC": {"2": {"1": 10, "2": 90}}}, open(_dp, "w"))
cur = g.Step("emmc", "run")
job = types.SimpleNamespace(stage=(2, 2), explicit_pct=None, sub_units=0, total=None, cur=cur, running=True,
                            plan=g.Plan(_dp, "CWC"), gauge=g.Gauge("run"), pct=Gtk.Label(), left=None,
                            app=types.SimpleNamespace(sync_job=lambda j: None), start=0, counts={"steps": 1})
job.plan.stage(2, 2, time.time() - 45)
g.Job.progress(job)
assert job.cur.meta.get_text().startswith("단계 50% (예상) · 남음 ~00:4"), job.cur.meta.get_text()
assert 44 <= job.left <= 46 and job.pct.get_text() == "2/2 단계  55%", (job.left, job.pct.get_text())
job.explicit_pct = 90; g.Job.progress(job)               # 실제 % 가 오면 그것으로
assert job.cur.meta.get_text().startswith("단계 90% · 남음 ~00:0"), job.cur.meta.get_text()
print("stage progress OK")

# Terminal 한 줄: 이름 · READY/PARTIAL/FAIL/NO FILE · 이유 → 할 일
assert g.badge_word("Failed") == "연결 필요" and g.badge_word("Main Ready · Sub Failed") == "Main만" and g.badge_word("SSH Ready") == "SSH Ready"
assert g.status_text("AD", "bad", "Failed", "유선 랜 없음 → OBD 케이블") == ("AD Update", "OFFLINE", "유선 랜 없음 → OBD 케이블")
assert g.status_text("NET", "ok", "Vehicle", "") == ("Version Check · Ping", "READY", "Vehicle")
assert g.status_text("CWC", "warn", "SSH Ready", "x")[1] == "PARTIAL" and g.status_text("PCAT", "off", "No Image", "x")[1] == "NO FILE"
fake = types.SimpleNamespace()
g.App.build_terminal(fake)
fake.term_log = lambda *a: g.App.term_log(fake, *a)
fake.log_seen, fake.log_last = {}, {}
buf = fake.term_buf
text = lambda: buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).splitlines()
lan = "유선 랜 없음 → OBD 케이블 · USB 랜 어댑터 연결"
ok = {"AD": ("ok", "Ready", "10.0.11.0 · 10.0.12.0 응답"), "SDV": ("ok", "Ready", "10.0.11.0 응답"),
      "IVI": ("bad", "Failed", "USB 에 IVI 없음 → IVI USB 케이블 연결")}
g.App.log_status(fake, ok)                                     # 첫 점검: 막힌 것만
assert len(text()) == 1 and "IVI Update" in text()[0] and "OFFLINE" in text()[0], text()
down = dict(ok, AD=("bad", "Failed", lan), SDV=("bad", "Failed", lan))
g.App.log_status(fake, down)                                   # 한 번 흔들림은 무시
g.App.log_status(fake, ok)
g.App.log_status(fake, down)
assert len(text()) == 1, text()
g.App.log_status(fake, down)                                   # 두 번 연속이면 → 같은 원인은 한 줄
assert len(text()) == 2 and "AD Update · Console" in text()[1] and lan in text()[1], text()
for _ in range(3):
    g.App.log_status(fake, down)                               # 계속 같은 상태면 다시 안 씀
assert len(text()) == 2, text()
g.App.log_status(fake, ok); g.App.log_status(fake, ok)
assert len(text()) == 3 and "READY" in text()[2] and "연결됨" in text()[2], text()
for i in range(600):
    fake.term_log("info", "x", "y", str(i))
assert buf.get_line_count() <= 501
print("terminal log OK")

# LIVE UPDATES 이전/타겟 버전: 성공 기록 → PREV, 작업 중엔 작업 기준
with tempfile.TemporaryDirectory() as d:
    vf = os.path.join(d, "installed.json")
    assert g.installed_versions(vf) == {}
    g.save_installed("AD", "1.2.0", vf)
    g.save_installed("IVI", "3.0", vf)
    assert g.installed_versions(vf) == {"AD": "1.2.0", "IVI": "3.0"}
    with open(vf + ".bad", "w") as f:
        f.write("[1, 2]")
    assert g.installed_versions(vf + ".bad") == {}  # 깨진 기록 파일 → 빈 기록 (종료 때 오류 없이)
    hf = os.path.join(d, "h", "history.tsv")
    g.save_history("AD", "1.2.0", "완료", 61.7, path=hf)
    g.save_history("IVI", None, "실패", 3, "fastboot\nboot_a", path=hf)
    rows = [l.rstrip("\n").split("\t") for l in open(hf)]
    assert [r[1:] for r in rows] == [["AD", "1.2.0", "완료", "61", ""], ["IVI", "", "실패", "3", "fastboot boot_a"]], rows
    old = g.VER_FILE
    g.VER_FILE = vf
    try:
        prev, tgt = Gtk.Label(), g.Dropdown()
        fake = types.SimpleNamespace(live_vers={"AD": (prev, tgt)}, target_versions={"AD": "1.3.0"}, car={},
                                     combo_state={}, filling=False, get_versions=lambda k: ["1.2.0", "1.3.0"],
                                     render_dash=lambda: None)
        fake.fill_target = lambda *a: g.App.fill_target(fake, *a)
        g.App.live_ver(fake, "AD")
        assert (prev.get_text(), tgt.get_active_id(), tgt.get_sensitive()) == ("v1.2.0", "1.3.0", True)
        g.App.live_ver(fake, "AD", types.SimpleNamespace(prev_version=None, target_version="1.4", running=True))
        assert (prev.get_text(), tgt.get_active_id(), tgt.get_sensitive()) == ("—", "1.4", False)  # 작업 중엔 고정
        g.App.live_ver(fake, "AD")
        tgt.set_active_id("1.2.0"); g.App.on_target(fake, tgt, "AD")       # 드롭다운에서 바로 바꿈
        assert fake.target_versions["AD"] == "1.2.0"
        g.App.live_ver(fake, "CWC")  # 표에 없는 장비는 무시
    finally:
        g.VER_FILE = old
print("live versions OK")

# 완료: Terminal 에 무엇을 업데이트했는지 · DONE 아트
assert g.done_text("AD", "1.3.0", True, 754) == "AD 업데이트 완료 (v1.3.0) · 12:34 걸림"
assert g.done_text("Ping Test", None, False, 5) == "Ping Test 완료 · 00:05 걸림"
assert "|____/" in g.DONE_ART and os.path.exists(g.LOGO) and os.path.exists(g.MARK) and "42dot-mark" in g.CSS
prov = Gtk.CssProvider(); prov.load_from_data((g.CSS + g.ANIM).encode())  # 문법 오류면 GLib.Error
print("done text OK")

# 차량 버전: carver 출력 파싱 · 짧은 표기 · LIVE PREV VER 는 차량 값 우선
rows = g.parse_car("AD Main\t26CA_NE1PEX.v0.6.3-rc11\tF1F0\nVC\t\t접속 실패\n\nbad line\n")
assert rows == [("AD Main", "26CA_NE1PEX.v0.6.3-rc11", "F1F0"), ("XVC", None, "접속 실패")], rows
assert g.short_ver("26CA_NE1PEX.v0.6.3-rc11") == "v0.6.3-rc11" and g.short_ver("1.2.0") == "1.2.0"
prev = Gtk.Label()
fake = types.SimpleNamespace(live_vers={"AD": (prev, None)}, target_versions={"AD": "0.7.0"},
                             car={"AD Main": "26CA_NE1PEX.v0.6.3-rc11"}, fill_target=lambda *a: None)
g.App.live_ver(fake, "AD")
assert prev.get_text() == "v0.6.3-rc11", prev.get_text()
assert g.dash_state("26CA_NE1PEX.v0.6.3-rc11", "0.6.3-rc11", True) == ("최신", "ok")
assert g.dash_state("26CA_NE1PEX.v0.6.3-rc11", "0.7.0", True) == ("업데이트 필요", "warn")
assert g.dash_state(None, "0.7.0", True)[1] == "bad" and g.dash_state(None, None, False) == ("차량 연결 안 됨", None)
assert g.car_major([("A", "x.v1", ""), ("B", "x.v1", ""), ("C", "x.v2", ""), ("D", None, "접속 실패")]) == "x.v1" and g.car_major([]) is None
assert len(g.DASH_ECUS) == 9 and "XVC" in g.DASH_ECUS
assert g.dash_state("26CA.v0.6.3-rc11", g.short_ver("26CA.v0.6.3-rc11"), True)[1] == "ok"
print("vehicle versions OK")

# 홈 표: 진행률은 % 만, 단계는 '무슨 작업 진행 중'
J = types.SimpleNamespace(running=True, waiting=None, pct=Gtk.Label(label="2/4 단계  55%"), chip=Gtk.Label(label=g.CHIP["run"]),
                          cur=types.SimpleNamespace(state="run", title=Gtk.Label(label="Step 2/4 · EDL 모드 전환")), last_fail=None)
assert g.Job.pct_text(J) == "55%" and g.Job.step_text(J) == "2/4 단계 · EDL 모드 전환 진행 중", g.Job.step_text(J)
J.waiting = object(); assert g.Job.step_text(J).startswith("입력 대기")
J.running, J.last_fail = False, "fh_loader Could not write"; J.chip.set_text("실패 · 종료 코드 1")
assert g.Job.step_text(J) == "실패 · fh_loader Could not write"
J.chip.set_text(g.CHIP["ok"]); J.pct.set_text("100%"); assert (g.Job.step_text(J), g.Job.pct_text(J)) == ("완료", "100%")
print("live step text OK")
