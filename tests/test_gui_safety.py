"""GUI 예외 처리: 로그 비밀번호 가림(원자적 교체 · 권한 600) · 진행 패널 오류가 타이머를 죽이지 않음. (DISPLAY 필요)"""
import contextlib, io, os, stat, sys, tempfile, types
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
assert g.blocked("bad") and g.blocked("off") and not g.blocked("warn") and not g.blocked("ok") and g.GATE == {"vcheck": "NET", "ping": "NET", "vlan": "NET", "sdv": "SDV", "nav": "NAV"}
print("gui safety OK")

# 장비 미연결이면 open_job 이 작업을 만들지 않고 알림 + 재점검 (Version Check 는 NET 기준)
for name, cmd, key in (("IVI", "ivi", "IVI"), ("Version Check", "vcheck", "NET"), ("Ping", "ping", "NET"), ("VLAN 129", "vlan", "NET"), ("SDV Console", "sdv", "SDV"), ("Nav", "nav", "NAV")):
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
