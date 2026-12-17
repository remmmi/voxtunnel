# Test de fumee multi-plateforme : decouverte des hosts, cycle
# start -> actif -> transmission coupee -> retablie -> stop, avec de
# faux moteurs (aucun ssh ni micro reel), et montee du tampon auto sur
# underruns. Lance par la CI sur
# ubuntu / macos / windows en QT_QPA_PLATFORM=offscreen.
import importlib.util
import os
import stat
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

tmp = tempfile.mkdtemp()
sshdir = os.path.join(tmp, ".ssh")
os.makedirs(sshdir)
with open(os.path.join(sshdir, "config"), "w") as f:
    f.write("Host alpha\n  IdentityFile ~/.ssh/k\n"
            "Host beta\n  IdentityFile ~/.ssh/k\n"
            "Host github.com\n  IdentityFile ~/.ssh/k\n"
            "Host bad*\n  IdentityFile ~/.ssh/k\n")
os.environ["HOME"] = tmp
os.environ["USERPROFILE"] = tmp

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "vt", os.path.join(root, "client", "voxtunnel-tray.py"))
vt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vt)

hosts = vt.discover_hosts()
assert hosts == ["alpha", "beta"], "decouverte: %r" % hosts

# sonde factice : lien calme, le tampon auto part du plancher (40 ms)
vt.vox_buffer.probe = lambda host, block=None: [30.0] * 100

# release factice : aucun appel a GitHub pendant le test
vt.vox_update.fetch_latest = lambda: vt.vox_update.Release(
    "99.0.0", "https://example.invalid", {}, "notes de test")

UNDERRUNS = "underrun!!! (at least 50.000 ms long)\n" * 3
SLEEPER = [sys.executable, "-c", "import time; time.sleep(60)"]
if vt.IS_LINUX:
    # le faux moteur decroche tant que le tampon est au plancher
    engine = os.path.join(tmp, "fake-engine.sh")
    with open(engine, "w") as f:
        f.write("#!/bin/sh\necho preflight\necho Streaming\n"
                'if [ "$BUFFER_US" = 40000 ]; then printf \'%s\'; fi\n'
                "sleep 60\n" % UNDERRUNS.replace("\n", "\\n"))
    os.chmod(engine, os.stat(engine).st_mode | stat.S_IEXEC)
    vt.VOICEPIPE = engine
else:
    vt.capture_cmd = lambda codec="pcm": SLEEPER
    vt.ssh_play_cmd = lambda host, ms, codec="pcm", sink=None: [
        sys.executable, "-c",
        "import sys, time; sys.stdout.write(%r if %d == 40 else ''); "
        "sys.stdout.flush(); time.sleep(60)" % (UNDERRUNS, ms)]

from PyQt5.QtCore import QTimer            # noqa: E402
from PyQt5.QtWidgets import QApplication   # noqa: E402

# tunnel adb factice : preflight toujours bon, un process qui annonce un
# telephone puis dort (aucun ssh, aucun adb reel)
vt.vox_adb.have_local = lambda: True
vt.vox_adb.preflight = lambda host, fresh=False: (vt.vox_adb.OK, "")
vt.vox_adb.tunnel_cmd = lambda host: [
    sys.executable, "-c",
    "import sys, time; sys.stdout.write('UP\\nD 1 0\\n'); "
    "sys.stdout.flush(); time.sleep(60)"]

# tunnel Chrome factice : meme principe, un process qui annonce deux onglets
vt.vox_cdp.have_local = lambda: True
# note les demandes de fenetre neuve : une a la coche, aucune a la relance
cdp_fresh = []
vt.vox_cdp.preflight = lambda host, fresh=False: (
    cdp_fresh.append((host, fresh)) or (vt.vox_cdp.OK, ""))
vt.vox_cdp.tunnel_cmd = lambda host: [
    sys.executable, "-c",
    "import sys, time; sys.stdout.write('UP\\nP 2\\n'); "
    "sys.stdout.flush(); time.sleep(60)"]

# relance apres mise a jour : beta etait ON avec ses cases adb et chrome,
# l'instance suivante les remet
vt.save_resume({"beta"}, True, adb={"beta"}, chrome={"beta"})

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
ui = vt.VoiceTrayApp(app)

# pas de sondes ssh reelles pendant le test
ui.checker.refresh_timer.stop()
ui.checker.fast_timer.stop()
ui.checker.collect_timer.stop()
for p in ui.checker.pending.values():
    p.kill()
ui.checker.pending.clear()

results = []


def check(name, ok):
    results.append((name, bool(ok)))


QTimer.singleShot(200, lambda: check(
    "interrupteurs repris apres relance",
    ui.window.rows["beta"].switch.isChecked()
    and not ui.window.rows["alpha"].switch.isChecked()
    and not os.path.exists(vt.RESUME_FILE)))
QTimer.singleShot(210, lambda: check(
    "case adb reprise apres relance",
    ui.window.rows["beta"].adb.isChecked() and "beta" in ui.adb.wanted))
QTimer.singleShot(250, lambda: ui.window.rows["beta"].switch.setChecked(False))
QTimer.singleShot(220, lambda: check(
    "case chrome reprise apres relance",
    ui.window.rows["beta"].chrome.isChecked() and "beta" in ui.chrome.wanted))
QTimer.singleShot(260, lambda: ui.window.rows["beta"].adb.setChecked(False))
QTimer.singleShot(270, lambda: ui.window.rows["beta"].chrome.setChecked(False))
QTimer.singleShot(310, lambda: ui.window.rows["alpha"].chrome.setChecked(True))
QTimer.singleShot(3600, lambda: check(
    "tunnel chrome ouvert, onglets vus",
    "alpha" in ui.chrome.procs and "beta" not in ui.chrome.procs
    and "2 onglets" in ui.window.rows["alpha"].chrome.toolTip()
    and os.path.basename(ui.chrome.log_path("alpha")) == "alpha.cdp.log"))
QTimer.singleShot(3700, lambda: ui.chrome.procs["alpha"].kill()
                  if "alpha" in ui.chrome.procs else None)
QTimer.singleShot(9100, lambda: check(
    "chrome: fenetre neuve a la coche seulement",
    [f for h, f in cdp_fresh if h == "alpha"] == [True, False]
    and "alpha" in ui.chrome.procs))
QTimer.singleShot(10300, lambda: check(
    "coupure: tunnel chrome intact", "alpha" in ui.chrome.procs))
QTimer.singleShot(13000, ui.chrome.stop_all)
QTimer.singleShot(300, lambda: ui.window.rows["alpha"].adb.setChecked(True))

adb_pids = []


def adb_up():
    proc = ui.adb.procs.get("alpha")
    check("tunnel adb ouvert, telephone vu",
          proc is not None and proc.poll() is None
          and "1 téléphone" in ui.window.rows["alpha"].adb.toolTip()
          and "beta" not in ui.adb.procs)
    if proc:
        # le tunnel tombe tout seul : il doit revenir sans qu'on y touche
        adb_pids.append(proc.pid)
        proc.kill()


QTimer.singleShot(3500, adb_up)
QTimer.singleShot(9000, lambda: check(
    "tunnel adb relance seul",
    "alpha" in ui.adb.procs and ui.adb.procs["alpha"].pid not in adb_pids
    and ui.window.rows["alpha"].adb.isChecked()))
QTimer.singleShot(10200, lambda: check(
    "coupure: tunnel adb intact", "alpha" in ui.adb.procs))
QTimer.singleShot(13000, ui.adb.stop_all)
QTimer.singleShot(300, lambda: ui.window.rows["alpha"].switch.setChecked(True))
QTimer.singleShot(6500, lambda: check("stream lance", "alpha" in ui.manager.procs))
QTimer.singleShot(6600, lambda: check(
    "statut actif", ui.window.rows["alpha"].status.text() == "actif (pcm) - 60 ms"))
QTimer.singleShot(6700, lambda: check(
    "tampon monte sur underruns", ui.manager.buffers.get("alpha") == 60))
QTimer.singleShot(6800, lambda: check(
    "mise a jour annoncee", "v99.0.0 disponible" in ui.window.update_label.text()))


def up_to_date():
    # release egale a la version du client : la zone affiche la version
    ui.release = ui.release._replace(version=vt.__version__)
    ui._refresh_client_ui()
    check("version a jour affichee",
          ("v%s à jour" % vt.__version__) in ui.window.update_label.text()
          and not ui.update_action.isVisible())


QTimer.singleShot(6900, up_to_date)


def menu_check():
    # clic droit : verifie, puis plus avant une minute
    calls = []
    real = vt.vox_update.fetch_latest
    vt.vox_update.fetch_latest = lambda: calls.append(1)
    ui.update_checked = None
    ui.menu.aboutToShow.emit()
    ui.menu.aboutToShow.emit()
    QTimer.singleShot(200, lambda: (
        check("clic droit verifie la version", len(calls) == 1),
        setattr(vt.vox_update, "fetch_latest", real)))


QTimer.singleShot(6950, menu_check)
QTimer.singleShot(7000, lambda: ui.window.master_switch.setChecked(False))
QTimer.singleShot(10000, lambda: check("coupure: plus de stream", not ui.manager.procs))
QTimer.singleShot(10100, lambda: check(
    "coupure: interrupteur intact", ui.window.rows["alpha"].switch.isChecked()))
QTimer.singleShot(10500, lambda: ui.window.master_switch.setChecked(True))
QTimer.singleShot(12500, lambda: check("retablissement", "alpha" in ui.manager.procs))
QTimer.singleShot(13000, ui.manager.stop_all)
QTimer.singleShot(15500, lambda: check(
    "arret final", not ui.manager.procs and not ui.adb.procs
    and not ui.chrome.procs
    and not ui.window.rows["alpha"].adb.isChecked()
    and not ui.window.rows["alpha"].chrome.isChecked()))
QTimer.singleShot(16000, app.quit)
QTimer.singleShot(30000, lambda: sys.exit(2))  # garde-fou

app.exec_()

for name, ok in results:
    print("%-30s %s" % (name, "ok" if ok else "ECHEC"))
failed = [n for n, ok in results if not ok]
if failed or len(results) != 19:
    print("SMOKE FAILED:", failed or "resultats incomplets")
    sys.exit(1)
print("SMOKE OK (%s)" % sys.platform)
