#!/usr/bin/env python3
# Tests de client/vox_cdp.py : lecture du preflight et des battements,
# commandes du tunnel et de Chrome, lancement local avec une sonde
# factice, et les scripts serveur executes pour de vrai avec de faux `ss`
# et `curl` (aucun ssh, aucun Chrome).
# Lance par la CI : python tests/test_cdp.py
import os
import stat
import subprocess
import sys
import tempfile
import unittest

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(root, "client"))

import vox_adb as va  # noqa: E402
import vox_cdp as vc  # noqa: E402

FAKE_SS = '''#!/bin/sh
p=$(cat "$HOLDER" 2>/dev/null)
case "$(ps -o stat= -p "${p:-0}" 2>/dev/null)" in ""|Z*) exit 0 ;; esac
case "$1" in
  *p*) echo "LISTEN 0 128 127.0.0.1:9222 0.0.0.0:* users:((\\"x\\",pid=$p,fd=9))" ;;
  *) echo "LISTEN 0 128 127.0.0.1:9222 0.0.0.0:*" ;;
esac
'''
OCCUPANT = "#!/bin/sh\nread x\n"

# /json/list tel que Chrome l'ecrit : deux onglets et un service worker
JSON_LIST = '''[ {
   "id": "A",
   "type": "page",
   "url": "https://example.org/"
}, {
   "id": "B",
   "type": "service_worker",
   "url": "https://example.org/sw.js"
}, {
   "id": "C",
   "type": "page",
   "url": "about:blank"
} ]
'''


def script(path, body):
    with open(path, "w") as f:
        f.write(body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)


class Lecture(unittest.TestCase):
    def test_preflight_libre(self):
        self.assertEqual(vc.parse_preflight("free\n"), (vc.OK, ""))

    def test_preflight_tunnel_fantome_repris(self):
        status, message = vc.parse_preflight("freed sshd-session\n")
        self.assertEqual(status, vc.OK)
        self.assertIn("sshd", message)

    def test_preflight_sans_lecteur_http(self):
        status, message = vc.parse_preflight("NOFETCH\n")
        self.assertEqual(status, vc.FATAL)
        self.assertIn(vc.install_hint(), message)

    def test_preflight_port_etranger(self):
        self.assertEqual(vc.parse_preflight("foreign chrome\n")[0], vc.FATAL)
        self.assertEqual(vc.parse_preflight("denied\n")[0], vc.FATAL)
        self.assertEqual(vc.parse_preflight("stuck\n")[0], vc.RETRY)
        self.assertEqual(vc.parse_preflight("")[0], vc.RETRY)

    def test_battements(self):
        self.assertEqual(vc.parse_beat("UP\n"), ("up",))
        self.assertEqual(vc.parse_beat("P 3"), ("pages", 3))
        self.assertEqual(vc.parse_beat("X"), ("mute",))
        self.assertEqual(vc.parse_beat(
            "Warning: remote port forwarding failed for listen port 9222"),
            ("refused",))
        self.assertIsNone(vc.parse_beat("P x"))
        self.assertIsNone(vc.parse_beat("D 1 0"))

    def test_description(self):
        self.assertTrue(vc.describe(("pages", 0))[1])
        self.assertIn("2 onglets", vc.describe(("pages", 2))[0])
        self.assertFalse(vc.describe(("mute",))[1])

    def test_tunnel_a_part(self):
        cmd = vc.tunnel_cmd("alpha")
        self.assertIn("ControlPath=none", cmd)
        self.assertIn("127.0.0.1:9222:127.0.0.1:9222", cmd)
        self.assertEqual(cmd[-2], "alpha")
        # la boucle porte sa marque, celle d'adb ne la porte pas
        self.assertIn(vc.MARK, cmd[-1])
        self.assertNotIn(vc.MARK, va.REMOTE_BEAT)
        self.assertNotIn("echo UP; while :; do if o=", cmd[-1])

    def test_chrome_profil_dedie(self):
        cmd = vc.chrome_cmd("/usr/bin/chromium", "/tmp/p")
        self.assertIn("--remote-debugging-port=9222", cmd)
        self.assertIn("--remote-debugging-address=127.0.0.1", cmd)
        self.assertIn("--user-data-dir=/tmp/p", cmd)


class Local(unittest.TestCase):
    def launcher(self):
        launched = []
        return launched, lambda binary, new_window=False: launched.append(
            (binary, new_window))

    def with_chrome(self, fn):
        real = vc.find_chrome
        vc.find_chrome = lambda: "/usr/bin/chromium"
        try:
            return fn()
        finally:
            vc.find_chrome = real

    def test_coche_ouvre_une_fenetre_neuve(self):
        # le Chrome Voxtunnel tourne deja : la coche ouvre une autre fenetre
        launched, launch = self.launcher()
        status, message = self.with_chrome(lambda: vc.ensure_local(
            probe=lambda: "Chrome/131", launch=launch, ours=lambda: True,
            fresh=True))
        self.assertEqual((status, message), (vc.OK, "Chrome/131"))
        self.assertEqual(launched, [("/usr/bin/chromium", True)])

    def test_relance_garde_la_fenetre(self):
        # relance apres coupure : rien de lance, la fenetre d'avant sert
        launched, launch = self.launcher()
        status, _ = self.with_chrome(lambda: vc.ensure_local(
            probe=lambda: "Chrome/131", launch=launch, ours=lambda: True))
        self.assertEqual(status, vc.OK)
        self.assertEqual(launched, [])

    def test_chrome_etranger_refuse(self):
        # un Chrome lance hors de Voxtunnel n'est jamais repris
        launched, launch = self.launcher()
        status, message = self.with_chrome(lambda: vc.ensure_local(
            probe=lambda: "Chrome/131", launch=launch, ours=lambda: False,
            fresh=True))
        self.assertEqual(status, vc.FATAL)
        self.assertIn("hors de Voxtunnel", message)
        self.assertEqual(launched, [])

    @unittest.skipIf(os.name == "nt", "verrou en lien symbolique")
    def test_profil_reconnu(self):
        tmp = tempfile.mkdtemp()
        lock = os.path.join(tmp, "SingletonLock")
        self.assertFalse(vc.is_ours(tmp))
        os.symlink("machine-%d" % os.getpid(), lock)
        self.assertTrue(vc.is_ours(tmp))
        # verrou laisse par un Chrome mort
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        os.remove(lock)
        os.symlink("machine-%d" % dead.pid, lock)
        self.assertFalse(vc.is_ours(tmp))

    def test_nouvelle_fenetre_dans_la_commande(self):
        self.assertIn("--new-window",
                      vc.chrome_cmd("/usr/bin/chromium", "/tmp/p", True))
        self.assertNotIn("--new-window",
                         vc.chrome_cmd("/usr/bin/chromium", "/tmp/p"))

    def test_port_local_etranger(self):
        self.assertEqual(vc.ensure_local(probe=lambda: None)[0], vc.FATAL)

    def test_lance_puis_repond(self):
        answers = iter(["", "", "", "Chrome/131"])
        launched = []
        real = vc.find_chrome
        vc.find_chrome = lambda: "/usr/bin/chromium"
        try:
            status, _ = vc.ensure_local(probe=lambda: next(answers),
                                        launch=launched.append,
                                        sleep=lambda s: None)
        finally:
            vc.find_chrome = real
        self.assertEqual(status, vc.OK)
        self.assertEqual(launched, ["/usr/bin/chromium"])

    def test_lance_mais_muet(self):
        real = vc.find_chrome
        vc.find_chrome = lambda: "/usr/bin/chromium"
        try:
            status, _ = vc.ensure_local(wait_s=1, probe=lambda: "",
                                        launch=lambda b: None,
                                        sleep=lambda s: None)
        finally:
            vc.find_chrome = real
        self.assertEqual(status, vc.RETRY)

    def test_sans_chrome(self):
        real = vc.find_chrome
        vc.find_chrome = lambda: ""
        try:
            self.assertEqual(vc.ensure_local(probe=lambda: "")[0], vc.FATAL)
        finally:
            vc.find_chrome = real


@unittest.skipUnless(sys.platform.startswith("linux"), "scripts serveur")
class Serveur(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        script(os.path.join(self.bin, "ss"), FAKE_SS)
        self.holder = os.path.join(self.tmp, "holder")
        self.occupant = None

    def tearDown(self):
        if self.occupant:
            if self.occupant.poll() is None:
                self.occupant.kill()
            self.occupant.stdin.close()
            self.occupant.wait()

    def env(self, **extra):
        return dict(os.environ, HOLDER=self.holder,
                    PATH=self.bin + os.pathsep + os.environ["PATH"], **extra)

    def occupy(self, name):
        path = os.path.join(self.tmp, name)
        script(path, OCCUPANT)
        self.occupant = subprocess.Popen([path], stdin=subprocess.PIPE)
        with open(self.holder, "w") as f:
            f.write(str(self.occupant.pid))

    def run_preflight(self):
        return subprocess.run(["sh", "-c", vc.REMOTE_PREFLIGHT],
                              env=self.env(), capture_output=True, text=True,
                              timeout=20).stdout

    def test_port_libre(self):
        self.assertEqual(vc.parse_preflight(self.run_preflight()), (vc.OK, ""))

    def test_tunnel_fantome_arrete(self):
        self.occupy("sshd-session")
        out = self.run_preflight()
        self.assertIn("freed sshd-session", out)
        self.assertIsNotNone(self.occupant.wait(timeout=5))

    def test_navigateur_du_serveur_epargne(self):
        # un Chrome lance sur le VPS lui-meme n'est jamais tue
        self.occupy("chrome")
        out = self.run_preflight()
        self.assertIn("foreign chrome", out)
        self.assertIsNone(self.occupant.poll())

    def beat(self, curl_body):
        script(os.path.join(self.bin, "curl"), curl_body)
        proc = subprocess.Popen(["sh", "-c", vc.REMOTE_BEAT], env=self.env(),
                                stdout=subprocess.PIPE, text=True)
        try:
            return [proc.stdout.readline().strip() for _ in range(2)]
        finally:
            proc.kill()
            proc.stdout.close()
            proc.wait()

    def test_battement_compte_les_onglets(self):
        body = "#!/bin/sh\ncat <<'EOF'\n%sEOF\n" % JSON_LIST
        lines = self.beat(body)
        self.assertEqual(lines, ["UP", "P 2"])
        self.assertEqual(vc.parse_beat(lines[1]), ("pages", 2))

    def test_battement_chrome_ferme(self):
        self.assertEqual(self.beat("#!/bin/sh\nexit 7\n"), ["UP", "X"])


if __name__ == "__main__":
    unittest.main()
