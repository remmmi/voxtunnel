# Voxtunnel

**Your mic, your phone and your Chrome, tunneled straight to your servers.**

**Votre micro, votre telephone et votre Chrome, en tunnel direct vers vos serveurs.**

![CI](https://github.com/remmmi/voxtunnel/actions/workflows/smoke.yml/badge.svg)

[English](#english) | [Francais](#francais) | [Website](https://remmmi.github.io/voxtunnel/) | [Latest release](https://github.com/remmmi/voxtunnel/releases/latest)

<p align="center"><img src="docs/voxtunnel-window.png" width="600" alt="Voxtunnel window: master Transmission toggle, then one row per server with a voice switch, an adb box and a chrome box, and the buffer slider"></p>

---

## English

One SSH tunnel per server, three lanes:

- **Your mic goes up.** Voxtunnel streams your local microphone to the
  virtual sound card of the server, where speech-to-text, voice
  assistants or Claude Code voice input record it like a real microphone.
- **Your phone is driven from there.** Tick `adb` and the phone plugged
  into your machine answers `adb shell`, `adb install` on the server.
- **Your Chrome too.** Tick `chrome` and a Chrome opens on your screen,
  on a profile of its own; the server drives it over the DevTools
  protocol (chrome-devtools-mcp, Playwright, Puppeteer) while you watch.

No cloud relay, no account: just your SSH keys.

- **One switch per server.** The tray app reads `~/.ssh/config` and
  builds a switchboard out of your existing hosts and keys. Nothing to
  configure.
- **A master Transmission toggle.** Cut every stream in one click
  without losing your per-host selection; flip it back and the streams
  return.
- **Fast.** Raw PCM through SSH, about 150-200 ms end to end, with a
  latency/robustness slider right in the window.
- **Honest indicators.** A monitor glyph per host shows whether the
  remote end is ready to listen; a dead stream flips its switch off and
  tells you why.
- **Two-minute install.** Debian packages for both ends, or two small
  scripts. The server side is one kernel module, purely additive.

```
local machine                      server (VPS)
-----------------                  -------------------------------
mic -> arecord ---- ssh (PCM/Opus) --> aplay -> snd-aloop loopback
                                                  ^
                                       any recorder reads it as a mic
                                       (default, or plughw:Loopback,0,0)

phone (USB) <- adb server <-- ssh -R --- adb        127.0.0.1:5037
Chrome      <- DevTools   <-- ssh -R --- MCP, Playwright  127.0.0.1:9222
```

### Platforms

| Platform | Status | Where |
|---|---|---|
| Linux client | Supported, tested on real hardware | `client/` + Debian package |
| Windows via WSL2 | Works with the Linux client (window shown by WSLg, no tray icon) | `client-windows/` |
| Windows native | Experimental, CI-tested only | `client-windows/` |
| macOS | Experimental, CI-tested only | `client-macos/` |
| Server | Linux only (snd-aloop) | `server/` + Debian package |

The tray app itself is cross-platform (one file, per-OS capture
backend); a smoke test runs on Linux, macOS and Windows in CI on every
push. Experimental means exactly that: never validated on real
hardware — feedback via issues is what will remove the label.

### Requirements

Client (local Linux desktop):

| Package (Debian name)      | Purpose                         |
|----------------------------|---------------------------------|
| `openssh-client`           | transport                       |
| `alsa-utils`               | `arecord` capture (or `ffmpeg`) |
| `python3`, `python3-pyqt5` | tray app                        |
| `sox` (optional)           | `--tone` test signal            |
| `ffmpeg` (optional)        | Opus at 24 kbit/s instead of raw PCM at 768 (with `opus-tools` on the server; raw PCM otherwise) |

Server (VPS): `alsa-utils` and the `snd-aloop` kernel module; `opus-tools`
(recommended by the package, asked by the script) to receive Opus at
24 kbit/s instead of raw PCM at 768, which holds on slow uplinks. SSH key
authentication is required (`BatchMode=yes`, no password prompts).

### Install

Server — Debian package from the
[latest release](https://github.com/remmmi/voxtunnel/releases/latest)
(loads snd-aloop now and at every boot):

```
sudo apt install ./voxtunnel-server_*.deb
```

or with the script, as root:
`git clone https://github.com/remmmi/voxtunnel.git && sudo voxtunnel/server/setup-vps.sh --persist`

Client — Debian package, then run `voxtunnel`:

```
sudo apt install ./voxtunnel_*.deb
```

or from source, without root:

```
git clone https://github.com/remmmi/voxtunnel.git
cd voxtunnel/client
./voxtunnel.sh --check    # VPS_HOST=user@my-vps ./voxtunnel.sh --check
./install.sh              # menu launcher; --autostart for session start
python3 voxtunnel-tray.py
```

### The tray app

Every `Host` with an `IdentityFile` in `~/.ssh/config` gets a switch
(wildcards and `github.com` are skipped; add exclusions in
`~/.config/voxtunnel/ignore`, one host per line). Several streams can
run at once. Left click the tray icon to show the window, right click
for the same switches in a menu. The icon is the VOX wordmark: in the
site colours when transmission is enabled, red with a diagonal cut when
it is off, grey while idle. Logs per host in
`~/.cache/voxtunnel/<host>.log`. No automatic reconnect by design: a
dead stream turns its switch off and shows the error.

### adb through the tunnel

Each host row has an `adb` box: tick it and the phone plugged into your
machine answers `adb devices`, `adb shell`, `adb install` on that server
(`127.0.0.1:5037`, an SSH reverse forward to your local adb server). It
needs the `adb` package on both ends, same protocol version. Separate SSH
connection: voice and adb never slow each other down, and the box is
independent of the voice switch and of Transmission. A fallen tunnel
reopens by itself while the box is ticked; green = the server sees a
phone, orange = tunnel up but no phone (tooltip says why).

### Chrome through the tunnel

Same idea for a browser: the `chrome` box opens a Chrome on your machine,
with a profile of its own (`~/.config/voxtunnel/chrome`, apart from your
everyday Chrome), and puts its DevTools port on that server's
`127.0.0.1:9222`. There, Playwright
(`chromium.connect_over_cdp("http://127.0.0.1:9222")`), Puppeteer
(`browserURL`) or `chrome-devtools-mcp --browserUrl http://127.0.0.1:9222`
drive it as a local browser, while you watch it on your screen. Every tick
opens a new window, so the server never lands in a tab you were using; a
reconnect after an outage opens nothing. A Chrome started outside Voxtunnel
that holds port 9222 here is refused, not reused. The server only needs
`curl` or `python3`. Same rules as adb: own SSH connection, reopened by
itself, green = the server sees the browser. While the box is ticked, any
user of that server can drive this browser: tick it only toward servers
you alone use.

Accounts and passwords: the profile starts empty. Tick the box once, sign
in by hand in that window to the accounts the agent needs (for Google,
only the account you want it to use; Google picks the first one signed
in), and let Chrome save the passwords you choose. All of it stays in
`~/.config/voxtunnel/chrome` from one tick to the next. Do not turn on
Chrome sync of passwords there, and assume that whatever this profile
holds can be read from the server. To start over, close that window and
delete the folder.

### The engine without the GUI

`voxtunnel.sh` works on its own, configured by environment variables
(`VPS_HOST`, `MIC`, `RATE`, `BUFFER_US`, `PERIOD_US`):

```
VPS_HOST=user@my-vps ./voxtunnel.sh --check   # verify both ends
VPS_HOST=user@my-vps ./voxtunnel.sh           # stream until Ctrl-C
VPS_HOST=user@my-vps ./voxtunnel.sh --tone    # 1 kHz test tone
```

Dropouts (xruns)? Raise the buffers: `BUFFER_US=200000 PERIOD_US=50000`.

Two machines, one server? A loopback face takes one stream at a time. The
last stream started stops the previous one (its switch falls back to OFF)
and keeps the microphone; `--check` names who holds the face (pid, start
time, client address) without stopping anything.

Silent after updating the client? Clients before 1.4 wrote to
`plughw:Loopback,0,0`, so recorders had to read `1,0`; the voice now
comes out on `0,0`, the server's `default` device. A recorder set to
`1,0` by hand must move to `0,0` or `default`.

### Debian packages, versioning, safety

`./build-deb.sh` builds `voxtunnel_<version>_all.deb` (client) and
`voxtunnel-server_<version>_all.deb` (server); prebuilt packages are
attached to each release. Version lives in `voxtunnel-tray.py`
(`__version__`), one git tag per release. Each folder ships a
`CLAUDE.md` so Claude Code (or any agent) can install that side without
breaking the machine. Tested on Debian with KDE Plasma (client) and a
Debian VPS (server).

---

## Francais

Un tunnel SSH par serveur, trois voies :

- **Votre micro monte.** Voxtunnel streame votre micro local vers la
  carte son virtuelle du serveur : la transcription vocale, un assistant
  ou la saisie vocale de Claude Code l'enregistrent comme un vrai micro.
- **Votre telephone est pilote depuis la-bas.** Cochez `adb` et le
  telephone branche sur votre machine repond a `adb shell`,
  `adb install` sur le serveur.
- **Votre Chrome aussi.** Cochez `chrome` et un Chrome s'ouvre sur votre
  ecran, avec son propre profil ; le serveur le pilote par le protocole
  DevTools (chrome-devtools-mcp, Playwright, Puppeteer) pendant que vous
  regardez.

Pas de relais cloud, pas de compte : juste vos cles SSH.

- **Un interrupteur par serveur.** L'app tray lit `~/.ssh/config` et
  construit un tableau de bord avec vos hosts et cles existants. Rien a
  configurer.
- **Un interrupteur maitre « Transmission ».** Coupez tous les streams
  d'un clic sans perdre votre selection par host ; retablissez, ils
  reviennent.
- **Rapide.** PCM brut dans SSH, environ 150-200 ms de bout en bout,
  avec un slider latence/robustesse directement dans la fenetre.
- **Des voyants honnetes.** Un petit ordinateur par host indique si le
  bout distant est pret a ecouter ; un stream mort repasse son
  interrupteur a OFF en expliquant pourquoi.
- **Installe en deux minutes.** Paquets Debian pour les deux bouts, ou
  deux petits scripts. Cote serveur : un module noyau, purement additif.

```
machine locale                     serveur (VPS)
-----------------                  -------------------------------
micro -> arecord -- ssh (PCM/Opus) --> aplay -> loopback snd-aloop
                                                  ^
                                       tout enregistreur le lit comme
                                       un micro (default, ou
                                       plughw:Loopback,0,0)

telephone (USB) <- serveur adb <-- ssh -R --- adb       127.0.0.1:5037
Chrome          <- DevTools    <-- ssh -R --- MCP, Playwright  127.0.0.1:9222
```

### Plateformes

| Plateforme | Statut | Ou |
|---|---|---|
| Client Linux | Supporte, teste sur du vrai materiel | `client/` + paquet Debian |
| Windows via WSL2 | Fonctionne avec le client Linux (fenetre via WSLg, pas d'icone tray) | `client-windows/` |
| Windows natif | Experimental, teste en CI uniquement | `client-windows/` |
| macOS | Experimental, teste en CI uniquement | `client-macos/` |
| Serveur | Linux uniquement (snd-aloop) | `server/` + paquet Debian |

L'app tray est multi-plateforme (un seul fichier, backend de capture
par OS) ; un test de fumee tourne sur Linux, macOS et Windows en CI a
chaque push. Experimental veut dire : jamais valide sur du vrai
materiel — les retours en issue feront tomber l'etiquette.

### Installation

Serveur — paquet Debian de la
[derniere release](https://github.com/remmmi/voxtunnel/releases/latest)
(charge snd-aloop immediatement et a chaque demarrage) :

```
sudo apt install ./voxtunnel-server_*.deb
```

ou avec le script, en root :
`git clone https://github.com/remmmi/voxtunnel.git && sudo voxtunnel/server/setup-vps.sh --persist`

Client — paquet Debian, puis lancez `voxtunnel` :

```
sudo apt install ./voxtunnel_*.deb
```

ou depuis les sources, sans root :

```
git clone https://github.com/remmmi/voxtunnel.git
cd voxtunnel/client
./voxtunnel.sh --check    # VPS_HOST=user@mon-vps ./voxtunnel.sh --check
./install.sh              # lanceur de menu ; --autostart pour le demarrage
python3 voxtunnel-tray.py
```

### L'app tray

Chaque `Host` de `~/.ssh/config` avec un `IdentityFile` recoit un
interrupteur (jokers et `github.com` ignores ; exclusions dans
`~/.config/voxtunnel/ignore`, un host par ligne). Plusieurs streams
peuvent tourner en meme temps. Clic gauche sur l'icone tray : la
fenetre ; clic droit : les memes interrupteurs en menu. L'icone est le
logotype VOX : aux couleurs du site quand la transmission est active,
rouge avec une entaille en diagonale quand elle est coupee, grise au
repos. Logs par host dans
`~/.cache/voxtunnel/<host>.log`. Pas de reconnexion automatique, par
choix : un stream mort repasse a OFF et affiche l'erreur.

### adb dans le tunnel

Chaque ligne de host a une case `adb` : cochee, le telephone branche sur
votre machine repond a `adb devices`, `adb shell`, `adb install` sur ce
serveur (`127.0.0.1:5037`, un renvoi SSH vers votre serveur adb local).
Il faut le paquet `adb` aux deux bouts, meme version de protocole.
Connexion SSH a part : la voix et adb ne se ralentissent jamais, et la
case ne depend ni de l'interrupteur de voix ni de Transmission. Un tunnel
tombe se rouvre seul tant que la case est cochee ; vert = le serveur voit
un telephone, orange = tunnel ouvert sans telephone (l'infobulle dit
pourquoi).

### Chrome dans le tunnel

Meme principe pour un navigateur : la case `chrome` ouvre un Chrome sur
votre machine, avec un profil a lui (`~/.config/voxtunnel/chrome`, a part
de votre Chrome de tous les jours), et pose son port DevTools sur le
`127.0.0.1:9222` du serveur. La-bas, Playwright
(`chromium.connect_over_cdp("http://127.0.0.1:9222")`), Puppeteer
(`browserURL`) ou `chrome-devtools-mcp --browserUrl http://127.0.0.1:9222`
le pilotent comme un navigateur local, pendant que vous le regardez a
l'ecran. Chaque coche ouvre une fenetre neuve : le serveur ne tombe
jamais dans un onglet que vous utilisiez ; une reconnexion apres coupure
n'ouvre rien. Un Chrome lance hors de Voxtunnel qui tiendrait le port 9222
ici est refuse, pas repris. Le serveur n'a besoin que de `curl` ou `python3`. Memes regles qu'adb :
connexion SSH a part, relancee seule, vert = le serveur voit le navigateur.
Tant que la case est cochee, tout utilisateur du serveur peut piloter ce
navigateur : ne la cocher que vers un serveur dont vous etes seul
utilisateur.

Comptes et mots de passe : le profil part vide. Cochez la case une fois,
connectez-vous a la main dans cette fenetre aux comptes dont l'agent a
besoin (pour Google, seulement le compte voulu : Google prend le premier
connecte), et laissez Chrome enregistrer les mots de passe choisis. Tout
reste dans `~/.config/voxtunnel/chrome` d'une coche a l'autre. N'activez
pas la synchro des mots de passe de Chrome dans ce profil, et considerez
que tout ce qu'il contient est lisible depuis le serveur. Pour repartir de
zero : fermer cette fenetre et supprimer le dossier.

### Le moteur sans interface

`voxtunnel.sh` fonctionne seul, par variables d'environnement
(`VPS_HOST`, `MIC`, `RATE`, `BUFFER_US`, `PERIOD_US`) :

```
VPS_HOST=user@mon-vps ./voxtunnel.sh --check   # verifie les deux bouts
VPS_HOST=user@mon-vps ./voxtunnel.sh           # streame jusqu'a Ctrl-C
VPS_HOST=user@mon-vps ./voxtunnel.sh --tone    # ton de test 1 kHz
```

Micro-coupures (xruns) ? Remontez les tampons :
`BUFFER_US=200000 PERIOD_US=50000`.

Deux machines, un serveur ? Une face du loopback ne prend qu'un flux a la
fois. Le dernier flux lance arrete le precedent (son interrupteur retombe
sur OFF) et garde le micro ; `--check` nomme qui tient la face (pid, heure
de depart, adresse du client) sans rien arreter.

Silence apres mise a jour du client ? Avant la 1.4 le client ecrivait sur
`plughw:Loopback,0,0` et l'enregistreur devait lire `1,0` ; la voix sort
maintenant sur `0,0`, le peripherique `default` du serveur. Un enregistreur
regle a la main sur `1,0` doit passer sur `0,0` ou `default`.

### Paquets, versions, securite

`./build-deb.sh` construit les deux paquets, joints a chaque release.
La version vit dans `voxtunnel-tray.py` (`__version__`), un tag git par
release. Chaque dossier contient un `CLAUDE.md` pour que Claude Code
(ou tout agent) installe ce cote-la sans rien casser. Teste sur Debian
avec KDE Plasma (client) et un VPS Debian (serveur).
