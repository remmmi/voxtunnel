---
name: voxtunnel
description: >
  Voxtunnel links a local machine to a server over SSH, three lanes: (1) voice, the local microphone
  streamed to the ALSA loopback card (snd-aloop) of the server for speech-to-text or Claude Code voice
  input; (2) adb, the Android phone plugged into the local machine driven from the server (port
  5037); (3) Chrome, a browser opened on the local screen driven from the server over CDP on
  localhost:9222 (chrome-devtools-mcp --browserUrl, Playwright connect_over_cdp, Puppeteer
  browserURL). Use it to install, verify, diagnose or roll back either side, and BEFORE driving
  that phone or that Chrome from the server. Triggers: voxtunnel, voice input or microphone on a
  VPS, snd-aloop, Loopback card, chrome, navigateur, browser, "pilote mon Chrome", CDP, DevTools,
  9222, chrome-devtools-mcp, Playwright on the server, adb, telephone, phone, Android, 5037.
---

# Voxtunnel

| The user wants | Lane | Go to |
|---|---|---|
| dictation, voice input, a microphone on the server | voice | sections 1 to 7 |
| `adb devices`, `adb shell` on the server, the phone plugged into the local machine | adb | [adb tunnel](#adb-tunnel-optional) |
| drive a browser from the server, CDP, port 9222, chrome-devtools-mcp, Playwright | Chrome | [Chrome tunnel](#chrome-tunnel-optional) |

Each lane is an independent box of the tray on the local machine (voice switch, `adb` box,
`chrome` box). On the server none of them needs a daemon: if the port does not answer, the box
is not ticked, and only the person at the local machine can tick it.

```
local machine (client)             server (VPS)
mic -> arecord ---- ssh (raw PCM) ---> aplay -> snd-aloop loopback
                                                  ^ recorders read default (plughw:Loopback,0,0)
```

Two sides, two packages, one repository: https://github.com/remmmi/voxtunnel. This skill never
installs anything on its own initiative: every step that changes the machine needs the user's
explicit agreement, and most need `sudo`.

## Rules (both sides)

- Inspect before changing anything. Never edit `/etc/asound.conf`, `~/.asoundrc`, PulseAudio or
  PipeWire configuration; never uninstall or reconfigure existing audio packages. Voxtunnel only
  **adds** a loopback card on the server and only **reads** the microphone on the client.
- No reboot. Do not reboot a server for this.
- Never print or commit the user's `~/.ssh/config`, host names or key paths.
- Never start a stream toward a host unless the user asks: it sends live microphone audio.
- SSH access uses keys only (`BatchMode=yes`); never store a password.
- If `sudo` asks for a password, do not try to work around it: give the user the exact command to
  run themselves.

## 1. Which side is this machine, and what is already there?

```bash
dpkg-query -W -f='${Package} ${Version} ${Status}\n' voxtunnel voxtunnel-server 2>/dev/null
lsmod | grep '^snd_aloop'                       # loopback module loaded?
aplay -l 2>/dev/null | grep Loopback            # loopback card visible?
ls /etc/modules-load.d/ | grep -i aloop         # loaded at boot?
[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && echo "graphical session"
```

| What you find | Meaning | What to do |
|---|---|---|
| headless machine reached over SSH, the user wants voice input here | **server** | §2 |
| desktop with a microphone, the user wants to talk to their servers | **client** | §3 |
| `voxtunnel-server` package installed, Loopback card visible | server done | §4 to verify |
| no package, but `snd_aloop` loaded, Loopback card visible and a file in `/etc/modules-load.d/` | server **working, outside the package** (set up by `setup-vps.sh` or by hand) | it works: say so. Offer the package (clean updates and removal), do not impose it |
| `snd_aloop` loaded but nothing in `/etc/modules-load.d/` | works until the next reboot | offer persistence (§2) |
| nothing | not installed | §2 or §3 |

A machine can be both (a desktop that also receives audio): treat each side separately.

## 2. Server side

Preferred on Debian and derivatives: the `voxtunnel-server` package from the latest release. It pulls
`alsa-utils`, loads `snd-aloop` now and at every boot
(`/etc/modules-load.d/voxtunnel-snd-aloop.conf`), and is removed cleanly by `apt purge`.

```bash
cd "$(mktemp -d)"
curl -fsSL https://api.github.com/repos/remmmi/voxtunnel/releases/latest \
  | python3 -c 'import json,sys
for a in json.load(sys.stdin)["assets"]:
    if a["name"].startswith("voxtunnel-server_"): print(a["browser_download_url"], a.get("digest",""))'
# download the URL printed above, then compare with the printed sha256 digest:
curl -fsSLO <url> && sha256sum voxtunnel-server_*.deb
sudo apt install ./voxtunnel-server_*.deb
```

Other distributions, or no package wanted: `server/setup-vps.sh --persist` from a clone of the
repository, as root. It is idempotent and writes one line to the same file as the package, unless a
file in `/etc/modules-load.d/` already loads the module (earlier versions of the script wrote
`snd-aloop.conf`).

Opus, optional: with `opus-tools` on the server the stream is Opus at 24 kbit/s instead of raw PCM at
768 (holds on slow or shared uplinks); without it the client falls back to raw PCM by itself. The
package recommends it, so `apt install` normally pulls it. If `command -v opusdec` finds nothing, ask
in one line ("Opus: 24 kbit/s instead of 768, costs the opus-tools package: install it?"), then
`sudo apt install opus-tools`; if sudo wants a password, give that command to the user and stop.

The SSH user that receives the stream must be allowed to open audio devices: on most distributions,
membership of the `audio` group. Check with `id -nG <user>`; if missing, propose
`sudo usermod -aG audio <user>` (effective at that user's next login) and change nothing else about
the user.

## 3. Client side

Debian package (tray app, engine, menu entry), then the user launches `voxtunnel`:

```bash
# same release lookup as §2, with the asset name starting with "voxtunnel_"
sudo apt install ./voxtunnel_*.deb
```

Without root, from a clone: check the dependencies (`python3`, PyQt5, `alsa-utils` or `ffmpeg`,
`openssh-client`; optional `sox`), then `client/install.sh` (menu launcher for the current user;
`--autostart` for session start) and `python3 client/voxtunnel-tray.py`. Nothing is written outside
`~/.local/share/applications`, `~/.config/autostart`, `~/.cache/voxtunnel/` and `~/.config/voxtunnel/`.

The tray builds one switch per `Host` of `~/.ssh/config` that declares an `IdentityFile`. Exclusions:
`~/.config/voxtunnel/ignore`, one host per line.

## 4. Verify

Server, alone:

```bash
aplay -l | grep Loopback
arecord -D plughw:Loopback,0,0 -f S16_LE -c1 -r48000 -d 3 /tmp/voxtunnel-test.wav   # silence is fine here
command -v opusdec && echo opus || echo "pcm only"                                   # see Opus in section 2
```

Both ends, from the client (ask the user first: `--tone` sends a 5 s test tone, the plain command
would send the microphone):

```bash
VPS_HOST=user@server ./voxtunnel.sh --check     # verifies both ends, sends nothing
VPS_HOST=user@server ./voxtunnel.sh --tone      # while the arecord above runs on the server
```

## 5. Diagnose

| Symptom | Look at | Usual cause |
|---|---|---|
| no Loopback card on the server | `lsmod \| grep snd_aloop`, `sudo modprobe snd-aloop` | module not loaded; kernel without `snd-aloop` (some minimal cloud kernels: install the distribution's `linux-modules-extra` / full kernel image, with agreement) |
| card gone after a reboot | `/etc/modules-load.d/` | no persistence file |
| `aplay: audio open error: Permission denied` in the host log | `id -nG <ssh user>` | user not in the `audio` group, or not logged in again since being added |
| switch flips back to OFF in the tray | `~/.cache/voxtunnel/<host>.log` on the client | the last lines give the reason (SSH refused, `aplay` missing, device busy) |
| switch falls to OFF on one machine when another turns ON for the same server | nothing to fix | one stream per loopback face: the last stream started stops the previous one and keeps the microphone |
| `aplay: audio open error: Device or resource busy` in the host log | `VPS_HOST=<host> ./voxtunnel.sh --check`, line `occupation` (pid, command, user, start time, client address) | the face is held by a process the engine does not stop (not an `aplay`, or another user's), or this client has no takeover (packages up to 1.4.1): stop the named pid on the server, or switch the other machine OFF |
| recording on the server is silent | read from `default` (the client writes to the face opposite to `default`'s capture, `Loopback,1,0` unless a custom asoundrc) | wrong device, or master Transmission toggle off; a recorder set to `plughw:Loopback,1,0` by hand (the device named by clients before 1.4) must move to `0,0`/`default` |
| dropouts (xruns) | buffer slider in the window; `BUFFER_US=200000 PERIOD_US=50000` for the bare engine | link jitter |
| host row says `actif (pcm)` where Opus was expected | `command -v opusdec` on the server, `ffmpeg -encoders \| grep libopus` on the client | `opus-tools` missing on the server, or `ffmpeg` without `libopus` here; the row updates at the next stream start |
| host missing from the tray | its `Host` block in `~/.ssh/config` | no `IdentityFile`, wildcard host, or listed in the ignore file |

No automatic reconnect, by design: a dead stream turns its switch off and shows the error. Do not add
a retry loop around the engine.

## adb tunnel (optional)

Each host row of the tray has an `adb` box: ticked, the phone plugged into the client answers
`adb devices`, `adb shell`... on the server, on its local port 5037 (an `ssh -R` to the client's adb
server, on its own SSH connection, independent of the voice switch). It needs the `adb` package on
both ends with the same first line of `adb version`; the tray refuses the tunnel otherwise and
copies `sudo apt-get install -y adb` when the server lacks it. Ask before installing it. Green box =
the server sees a phone; orange = tunnel up without a phone, the tooltip says why (not plugged,
USB debugging not accepted). `adb devices` empty on the server while the box is off is normal: that
is a local adb server, stopped by the tray at the next connection. Without the GUI:
`python3 vox_adb.py <host>` on the client. Log: `~/.cache/voxtunnel/<host>.adb.log`.

## Chrome tunnel (optional)

On the server, before driving the browser:

1. `curl -s localhost:9222/json/version` answers: the box is ticked, go on. No answer: ask the
   person to tick the `chrome` box of this server in the tray of their machine. Do not start a
   Chrome on the server, do not probe ports with `ss`, do not build a tunnel by hand.
2. Connect with `chrome-devtools-mcp --browserUrl http://localhost:9222`, Playwright
   `chromium.connect_over_cdp("http://localhost:9222")` or Puppeteer `browserURL`. The forward
   listens on IPv4 only: when a client resolves `localhost` to IPv6 first (Node 17+), give it the
   IPv4 loopback address instead.
3. Work in a page of your own: open one (`new_page` in chrome-devtools-mcp, `context.new_page()`
   in Playwright, `Target.createTarget` with `newWindow: true` in raw CDP). Never drive a tab you
   did not open: the person may be using it, and sees everything on their screen.
4. The browser runs a dedicated profile (`~/.config/voxtunnel/chrome` on the local machine),
   apart from the person's everyday Chrome. The accounts it holds are the ones the person signed
   in by hand there; if a login is missing, ask them to sign in in that window, never type a
   password you were not given for that purpose.

How it works, for install and diagnosis: the `chrome` box starts that Chrome on the client
(Chrome 136+ ignores the debugging port on the default profile) and puts its DevTools port on the
server's `localhost:9222` (`ssh -R`, own connection, reopened by itself). Each tick opens a new
window; reconnects after an outage open nothing; a Chrome started outside Voxtunnel holding port
9222 on the client is refused. The server needs `curl` or `python3` for the heartbeat. Port 9222
held on the server by anything but a ghost Voxtunnel tunnel (a Chrome running on the server
itself) is never killed: the tray reports it. Every local user of the server can drive that
browser while the box is ticked; say so before ticking it toward a shared server. Without the
GUI: `python3 vox_cdp.py <host>` on the client. Log: `~/.cache/voxtunnel/<host>.cdp.log`.

## 6. Updates

The application updates itself, not through this plugin: the tray checks the latest release shortly
after launch, every hour and on a right click of the tray icon, and installs on one explicit click, then relaunches itself with the same switches on (streams included); each
host row shows the server package version and can push the server `.deb`; that install pulls
`opus-tools` (recommended), and a server already up to date but without it shows an `opus ?` link
in the row that installs it (or copies the `sudo apt-get install -y opus-tools` command when sudo
needs a password). Updating a server by hand: run `sudo apt install opus-tools` with it, after the
one-line question of section 2. A server set up outside the package has nothing to update: the
kernel module comes with the kernel. This plugin only keeps the skill current.

## 7. Roll back

Server, package: `sudo apt purge voxtunnel-server`. Server, script or by hand:

```bash
sudo rmmod snd-aloop                                   # unload for this boot (fails if a stream is running)
sudo rm -f /etc/modules-load.d/voxtunnel-snd-aloop.conf /etc/modules-load.d/snd-aloop.conf
```

Remove a persistence file only if Voxtunnel put it there: ask when another tool on the machine may
rely on the loopback card. Client, package: `sudo apt purge voxtunnel`. Client, from source: delete
the launcher in `~/.local/share/applications` and `~/.config/autostart`. Nothing else was changed.
