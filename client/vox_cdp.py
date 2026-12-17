#!/usr/bin/env python3
#
# vox_cdp.py — Chrome a travers le tunnel : le navigateur ouvert ici, pilote
# depuis le serveur par le protocole DevTools (CDP).
#
#   python3 vox_cdp.py <host>    preflight, puis tunnel jusqu'a Ctrl-C
#
# Meme montage que vox_adb.py : Chrome ecoute son port de debogage 9222 sur
# le 127.0.0.1 d'ICI ; un `ssh -R` pose ce port sur le 127.0.0.1 du serveur,
# ou Playwright (`connect_over_cdp("http://127.0.0.1:9222")`), Puppeteer
# (`browserURL`) ou chrome-devtools-mcp (`--browserUrl`) le trouvent comme un
# Chrome local. Le port est le meme des deux cotes : les adresses
# ws://127.0.0.1:9222/... que Chrome annonce dans /json/version restent
# justes vues du serveur. Rien n'est installe sur le serveur.
#
# Profil dedie : depuis Chrome 136, --remote-debugging-port est ignore sur le
# profil par defaut. Le Chrome lance ici a donc son propre profil
# (~/.config/voxtunnel/chrome), avec ses propres sessions : le serveur ne
# voit jamais les cookies du Chrome de tous les jours. Ce Chrome-la vit en
# dehors du tunnel (groupe a part) : une coupure du lien ne ferme pas les
# onglets, et decocher la case ne ferme pas le navigateur.
#
# Chaque coche de la case ouvre une fenetre neuve : jamais d'onglet deja
# ouvert pris d'office. Le Chrome Voxtunnel deja lance (reconnu au verrou
# de son profil dedie) recoit --new-window ;
# un autre Chrome qui tiendrait le port 9222 ici (lance a la main, autre
# profil) est refuse plutot que repris. Les relances automatiques apres une
# coupure, elles, n'ouvrent rien : elles retrouvent la fenetre d'avant.
#
# Fiabilite, sur le modele de vox_adb.py :
#   - preflight : un navigateur CDP qui repond ici (lance si besoin), un
#     moyen de lire du HTTP sur le serveur (curl ou python3), et qui tient le
#     port 9222 du serveur ;
#   - le dernier tunnel lance prend le port : le tunnel fantome d'un client
#     parti sans fermer (un sshd du meme utilisateur) est arrete. Un Chrome
#     ou autre chose qui ecoute sur le serveur n'est jamais touche ;
#   - battement de bout en bout : le serveur compte les onglets toutes les
#     5 s A TRAVERS le tunnel ;
#   - ServerAlive : un lien mort fait sortir ssh en 30 s. La relance (avec
#     attente croissante) vit dans le tray, pas ici.
#
# Utilise par voxtunnel-tray.py ; aucun Qt ici (tests/test_cdp.py).

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

PORT = 9222
BEAT_S = 5

OK, RETRY, FATAL = "ok", "retry", "fatal"

# attente avant la n-ieme relance d'un tunnel tombe, en secondes
BACKOFF_S = (2, 5, 10, 30)

SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]

FORWARD = "127.0.0.1:%d:127.0.0.1:%d" % (PORT, PORT)
FORWARD_FAILED = "remote port forwarding failed"

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IS_WIN = os.name == "nt"

LOCAL_URL = "http://127.0.0.1:%d" % PORT

# marque de la boucle de battement : sert au preflight a reconnaitre un
# tunnel Voxtunnel-Chrome fantome (et a ne pas le confondre avec celui d'adb)
MARK = ": vox_cdp;"

# Lecture HTTP cote serveur : curl, sinon python3. Choisie une fois.
REMOTE_FETCH = (
    "if command -v curl >/dev/null 2>&1; then "
    "f() { curl -fsS --max-time 5 \"$1\" 2>/dev/null; }; "
    "elif command -v python3 >/dev/null 2>&1; then "
    "f() { python3 -c 'import sys,urllib.request as u; "
    "sys.stdout.write(u.urlopen(sys.argv[1],timeout=5).read().decode())' "
    "\"$1\" 2>/dev/null; }; "
    "else f() { return 1; }; fi")

# Cote serveur : de quoi lire le battement, puis occupation du port. Seul
# un sshd de notre propre tunnel fantome est arrete (pas de navigateur du
# serveur, pas de process d'un autre utilisateur).
REMOTE_PREFLIGHT = r'''command -v curl >/dev/null 2>&1 || command -v python3 >/dev/null 2>&1 || { echo NOFETCH; exit 0; }
busy() { ss -Hltn "sport = :%(port)d" 2>/dev/null | grep -q .; }
busy || { echo free; exit 0; }
p=$(ss -Hltnp "sport = :%(port)d" 2>/dev/null | sed -n "s/.*pid=\([0-9]*\).*/\1/p" | head -n 1)
if [ -z "$p" ]; then
  g=$(pgrep -u "$(id -u)" -f "echo UP; %(mark)s" 2>/dev/null | head -n 1)
  [ -n "$g" ] && p=$(ps -o ppid= -p "$g" 2>/dev/null | tr -d " ")
fi
[ -n "$p" ] || { echo denied; exit 0; }
c=$(ps -o comm= -p "$p" 2>/dev/null)
case "$c" in sshd*) ;; *) echo "foreign $c"; exit 0 ;; esac
kill "$p" 2>/dev/null || { echo denied; exit 0; }
i=0
while [ $i -lt 30 ]; do
  busy || { echo "freed $c"; exit 0; }
  [ $i -eq 20 ] && kill -9 "$p" 2>/dev/null
  sleep 0.1; i=$((i+1))
done
echo stuck''' % {"port": PORT, "mark": MARK}

# Cote serveur, dans la session du tunnel : UP, puis toutes les 5 s le
# nombre d'onglets que le serveur voit a travers le tunnel, ou X quand
# Chrome ne repond pas au bout.
REMOTE_BEAT = (
    "echo UP; %s %s; while :; do "
    "if o=$(f http://127.0.0.1:%d/json/list); then "
    "echo \"P $(printf '%%s\\n' \"$o\" | grep -c '\"type\": *\"page\"')\"; "
    "else echo X; fi; sleep %d; done" % (MARK, REMOTE_FETCH, PORT, BEAT_S))


def profile_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config")
    if IS_WIN:
        base = os.environ.get("APPDATA") or base
    return os.path.join(base, "voxtunnel", "chrome")


def find_chrome():
    """Chemin d'un Chrome ou Chromium installe ici, ou ''."""
    for name in ("google-chrome", "google-chrome-stable", "chromium",
                 "chromium-browser", "chrome"):
        path = shutil.which(name)
        if path:
            return path
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    ]
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        root = os.environ.get(var)
        if root:
            candidates.append(os.path.join(
                root, "Google", "Chrome", "Application", "chrome.exe"))
    for path in candidates:
        if os.path.isfile(path):
            return path
    return ""


def have_local():
    return bool(find_chrome())


def chrome_cmd(binary, profile=None, new_window=False):
    return [binary] + (["--new-window"] if new_window else []) + [
            "--remote-debugging-port=%d" % PORT,
            "--remote-debugging-address=127.0.0.1",
            "--user-data-dir=" + (profile or profile_dir()),
            "--no-first-run", "--no-default-browser-check"]


def local_version(timeout=2):
    """Nom du navigateur qui repond en CDP ici ('Chrome/131.0...'), '' si
    rien n'ecoute, None si le port repond autre chose que du CDP."""
    try:
        with urllib.request.urlopen(LOCAL_URL + "/json/version",
                                    timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except (OSError, ValueError):
        # rien sur le port, ou une reponse qui n'est pas du JSON
        return "" if not _port_open() else None
    if not isinstance(data, dict) or "webSocketDebuggerUrl" not in data:
        return None
    return str(data.get("Browser") or "navigateur CDP")


def is_ours(profile=None):
    """Le Chrome du profil Voxtunnel tourne-t-il ? Son verrou de profil le
    dit : SingletonLock (Linux, macOS), lien vers '<machine>-<pid>' ;
    lockfile (Windows), tenu ouvert tant que Chrome vit. (DevToolsActivePort
    n'est plus ecrit quand le port est fixe.)"""
    profile = profile or profile_dir()
    if IS_WIN:
        path = os.path.join(profile, "lockfile")
        if not os.path.exists(path):
            return False
        try:
            with open(path, "a"):
                return False      # libre : reste d'un Chrome mort
        except PermissionError:
            return True
        except OSError:
            return False
    try:
        target = os.readlink(os.path.join(profile, "SingletonLock"))
    except OSError:
        return False
    pid = target.rsplit("-", 1)[-1]
    if not pid.isdigit():
        return False
    try:
        os.kill(int(pid), 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _port_open():
    import socket
    s = socket.socket()
    s.settimeout(1)
    try:
        return s.connect_ex(("127.0.0.1", PORT)) == 0
    finally:
        s.close()


def launch_chrome(binary, popen=subprocess.Popen, new_window=False):
    """Lance le Chrome dedie, detache : il survit au tunnel et au tray. Si
    ce Chrome tourne deja, le process lance lui passe la demande (nouvelle
    fenetre) et s'arrete."""
    os.makedirs(profile_dir(), exist_ok=True)
    flags = ({"creationflags": NO_WINDOW | getattr(
        subprocess, "DETACHED_PROCESS", 0)} if IS_WIN
        else {"start_new_session": True})
    return popen(chrome_cmd(binary, new_window=new_window), stdin=subprocess.DEVNULL,
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)


def ensure_local(wait_s=15, probe=None, launch=None, sleep=time.sleep,
                 fresh=False, ours=None):
    """Le Chrome Voxtunnel repond ici, lance au besoin -> (statut, message).
    fresh : la case vient d'etre cochee, il faut une fenetre neuve meme si
    ce Chrome tourne deja."""
    probe = probe or local_version
    ours = ours or is_ours
    launch = launch or launch_chrome
    found = probe()
    if found is None:
        return FATAL, ("port %d d'ici tenu par autre chose qu'un navigateur "
                       "CDP" % PORT)
    if found and not ours():
        return FATAL, ("port %d d'ici tenu par un Chrome lancé hors de "
                       "Voxtunnel : le fermer, la case en ouvrira un à part"
                       % PORT)
    binary = find_chrome()
    if found:
        if fresh and binary:
            try:
                launch(binary, new_window=True)
            except OSError as e:
                return FATAL, "nouvelle fenêtre Chrome : %s" % e
        return OK, found
    if not binary:
        return FATAL, "Chrome ou Chromium absent de cette machine"
    try:
        launch(binary)
    except OSError as e:
        return FATAL, "lancement de Chrome : %s" % e
    deadline = wait_s * 4
    for _ in range(deadline):
        sleep(0.25)
        found = probe()
        if found:
            return OK, found
    return RETRY, ("Chrome lancé mais muet sur le port %d (un Chrome déjà "
                   "ouvert sur ce profil ?)" % PORT)


def preflight_cmd(host):
    return ["ssh"] + SSH_OPTS + [host, REMOTE_PREFLIGHT]


def tunnel_cmd(host):
    return (["ssh"] + SSH_OPTS + [
        "-o", "ControlMaster=no", "-o", "ControlPath=none",
        "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=3",
        "-o", "IPQoS=throughput",
        "-R", FORWARD, host, REMOTE_BEAT])


def install_hint():
    return "sudo apt-get install -y curl"


def parse_preflight(out):
    """Sortie de REMOTE_PREFLIGHT -> (OK | RETRY | FATAL, message)."""
    lines = [l.strip() for l in (out or "").splitlines() if l.strip()]
    if not lines:
        return RETRY, "réponse du serveur illisible"
    if "NOFETCH" in lines:
        return FATAL, ("ni curl ni python3 sur le serveur. Sur le serveur : "
                       + install_hint())
    last = lines[-1]
    if last == "free":
        return OK, ""
    if last.startswith("freed"):
        return OK, "port %d repris à %s" % (PORT, last[6:] or "?")
    if last.startswith("foreign"):
        return FATAL, ("port %d du serveur tenu par %s : pas un tunnel "
                       "Voxtunnel, je n'y touche pas" % (PORT, last[8:] or "?"))
    if last == "denied":
        return FATAL, ("port %d du serveur tenu par un autre utilisateur. "
                       "Sur le serveur : sudo ss -ltnp 'sport = :%d'"
                       % (PORT, PORT))
    if last == "stuck":
        return RETRY, "port %d du serveur toujours occupé 3 s après l'arrêt" % PORT
    return RETRY, "réponse du serveur illisible"


def preflight(host, run=subprocess.run, fresh=False):
    """Navigateur ici (lance si besoin, fenetre neuve si fresh), puis cote
    serveur. Bloquant (quelques secondes) : a lancer hors du fil de
    l'interface."""
    status, message = ensure_local(fresh=fresh)
    if status != OK:
        return status, message
    kw = dict(capture_output=True, text=True, stdin=subprocess.DEVNULL,
              creationflags=NO_WINDOW)
    try:
        remote = run(preflight_cmd(host), timeout=40, **kw)
    except (OSError, subprocess.SubprocessError) as e:
        return RETRY, "ssh vers %s : %s" % (host, e)
    if remote.returncode != 0:
        lines = (remote.stderr or "").strip().splitlines()
        return RETRY, lines[-1] if lines else "ssh vers %s impossible" % host
    return parse_preflight(remote.stdout)


def parse_beat(line):
    """Ligne du tunnel -> ('up',), ('pages', n), ('mute',) quand Chrome ne
    repond pas au bout du tunnel, ('refused',) quand le serveur a refuse le
    port, ou None."""
    line = line.strip()
    if line == "UP":
        return ("up",)
    if line == "X":
        return ("mute",)
    if FORWARD_FAILED in line:
        return ("refused",)
    if line.startswith("P ") and line[2:].isdigit():
        return ("pages", int(line[2:]))
    return None


def backoff(attempt):
    """Attente avant la relance numero `attempt` (0 = la premiere)."""
    return BACKOFF_S[min(max(attempt, 0), len(BACKOFF_S) - 1)]


def describe(beat):
    """Battement -> (texte court pour l'interface, tout va bien)."""
    if beat[0] == "pages":
        n = beat[1]
        return ("Chrome visible du serveur (%d onglet%s)"
                % (n, "s" if n > 1 else "")), True
    if beat[0] == "mute":
        return ("Chrome fermé ici : décocher puis recocher pour le rouvrir",
                False)
    return "tunnel ouvert", False


def main():
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        print("usage: vox_cdp.py <host>", file=sys.stderr)
        return 2
    host = sys.argv[1]
    status, message = preflight(host, fresh=True)
    if status != OK:
        print("vox_cdp: " + message, file=sys.stderr)
        return 1
    if message:
        print("vox_cdp: " + message)
    print("vox_cdp: tunnel Chrome vers %s (port %d). Ctrl-C pour couper."
          % (host, PORT))
    print("vox_cdp: sur le serveur, CDP sur http://127.0.0.1:%d" % PORT)
    proc = subprocess.Popen(tunnel_cmd(host), stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True)
    last = None
    try:
        for line in proc.stdout:
            beat = parse_beat(line)
            if beat is None:
                print("  " + line.rstrip())
            elif beat[0] == "refused":
                print("vox_cdp: le serveur a refusé le port %d" % PORT,
                      file=sys.stderr)
                proc.terminate()
            elif beat != last:
                last = beat
                print("  " + describe(beat)[0])
    except KeyboardInterrupt:
        proc.terminate()
    return proc.wait()


if __name__ == "__main__":
    sys.exit(main())
