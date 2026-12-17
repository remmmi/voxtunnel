# Voxtunnel — client (local machine)

This folder is the LOCAL side of Voxtunnel: it captures the microphone and
streams it over SSH to the ALSA loopback card of a remote server. See the
repository README for the full picture.

## Files

- `voxtunnel.sh` — the streaming engine (bash). One process per stream,
  configured entirely through environment variables (`VPS_HOST`, `MIC`,
  `RATE`, `BUFFER_US`, `PERIOD_US`). Run `./voxtunnel.sh --help`.
  A loopback face takes one writer: the preflight reads its owner in
  `/proc/asound/Loopback/pcm<D>p/sub<S>/status` on the server (`SINK_GUARD`)
  and prints it (pid, command, user, start time, SSH client address).
  `--check` only names it; a stream stops it and takes the face, so the
  last stream started keeps the microphone and the previous client's
  switch falls back to OFF. Only an `aplay` is stopped: any other owner
  (a sound server), or another user's process, ends the preflight with
  its name. Covered by `tests/test_engine.py` (fake `ssh`, no audio).
- `voxtunnel-tray.py` — PyQt5 tray/window app. Discovers hosts from
  `~/.ssh/config` (Host blocks that declare an IdentityFile), shows one
  toggle per host plus a master "Transmission" toggle, and runs one
  `voxtunnel.sh` process per active host.
- `vox_buffer.py` — link test and automatic buffer sizing, imported by the
  tray (no Qt inside, covered by `tests/test_buffer.py`). Before a stream it
  probes the link through `ssh <host> cat` at the bit rate of the chosen
  codec (1920-byte blocks for pcm, 60 for opus: a pcm-rate probe saturates
  a slow uplink by itself) and picks a starting buffer per host; a buffer
  measured under one codec is dropped when the host switches codec. During
  the stream it counts the remote `aplay` underruns in the host
  log and asks the tray to restart that stream with a larger buffer. Nothing
  is installed on the server. `python3 vox_buffer.py <host>` runs the probe
  alone and prints the recommended buffer; it never opens the microphone.
- `vox_codec.py` — codec choice and the encode/decode commands, imported
  by the tray (no Qt inside, covered by `tests/test_codec.py`). Two modes:
  `pcm` (raw s16, 768 kbit/s, no dependency) and `opus` (Ogg Opus
  24 kbit/s through `ffmpeg -c:a libopus` here and `opusdec | aplay` on
  the server). The listener probe reports whether `opusdec` exists on
  each host; the tray picks `opus` only when both ends can, otherwise
  `pcm`, and shows the mode in the host row (`actif (opus) - 300 ms`).
  It also holds the loopback face: the listener probe opens the server's
  `default` capture for 0.3 s once per host (`sink_probe_cmd`, answer
  `C0`/`C1`) and the client writes to the opposite face, `1,0` unless a
  custom asoundrc moved `default`.
  `voxtunnel.sh` carries the same ffmpeg options in bash (`CODEC=auto`
  by default): change both together.
- `vox_update.py` — update check and install, imported by the tray (no Qt
  inside, covered by `tests/test_update.py`). The latest GitHub release of
  the repository is the reference: the tray queries it shortly after launch,
  every hour and when its menu opens (right click, once a minute at most),
  announces a newer version in the window footer and the
  tray menu (the footer reads `v<version> à jour` otherwise), and on click downloads the client `.deb`, checks its SHA-256
  against the release metadata and installs it through `pkexec apt-get`
  (Debian package installs only; any other install opens the release page).
  After a successful install the tray relaunches itself: the switches that
  were ON and the Transmission state go to `~/.config/voxtunnel/resume.json`,
  which the next instance reads, deletes and applies. Running streams need
  not be stopped first: dpkg replaces files by rename. Each host row also shows the
  `voxtunnel-server` package version read over the existing listener probe;
  a click pushes the server `.deb` by `scp` and installs it with `sudo -n`,
  falling back to a command to paste when sudo needs a password.
  It also builds the listener probe command (`listen_cmd`): the probe runs
  every 3 s toward a host with a live stream and every 30 s toward the
  others, through an OpenSSH master connection of its own (`ControlMaster`,
  sockets in `probe_control_dir()`), so a host sees one connection instead
  of one per probe. The audio stream keeps its own connection. Windows, or
  a socket path too long, falls back to one connection per probe.
  `python3 vox_update.py` prints the latest release.
- `vox_adb.py` — adb tunnel, imported by the tray (no Qt inside, covered by
  `tests/test_adb.py`). Each host row has an `adb` box, independent of the
  voice switch and of Transmission: it opens `ssh -R 127.0.0.1:5037` so the
  `adb` of the server reaches the adb server of this machine, which holds
  the phone over USB. Its SSH connection is its own (`ControlPath=none`,
  `IPQoS=throughput`): voice and adb never wait on each other. The preflight
  wants `adb` on both ends with the same protocol version (a client of
  another version kills the server it reaches) and frees port 5037 on the
  server when an `adb` or an `sshd` of the same user holds it (a local adb
  server started during an outage, a ghost tunnel): the last tunnel takes
  the port. Every 5 s the server lists the phones through the tunnel; the
  box is green when it sees one, orange otherwise, the tooltip says why.
  Unlike voice, a fallen tunnel is reopened by the tray (2, 5, 10, 30 s)
  as long as its box is ticked; the boxes survive the post-update relaunch.
  Log in `~/.cache/voxtunnel/<host>.adb.log`. `python3 vox_adb.py <host>`
  runs preflight and tunnel in the foreground, without retry.
- `vox_cdp.py` — Chrome DevTools tunnel, imported by the tray (no Qt
  inside, covered by `tests/test_cdp.py`), built on the same pattern as
  `vox_adb.py` and run by the same `TunnelManager` of the tray. The
  `chrome` box makes sure a browser answers CDP on `127.0.0.1:9222` here
  (starts Chrome detached with `--remote-debugging-port` and the
  dedicated profile `~/.config/voxtunnel/chrome`: Chrome 136+ ignores the
  port on the default profile), then opens
  `ssh -R 127.0.0.1:9222`. Same port on both ends, so the `ws://` URLs of
  `/json/version` stay valid on the server. The server preflight wants
  `curl` or `python3` and frees port 9222 only from a ghost Voxtunnel
  tunnel (an `sshd` of the same user, found through the `: vox_cdp;`
  marker of its heartbeat loop); anything else holding it is reported.
  Each tick opens a new window: when that Chrome already runs (known by
  the lock of its profile, `SingletonLock` or `lockfile`; Chrome no longer
  writes `DevToolsActivePort` for a fixed port) it gets `--new-window`.
  Only the first attempt after a tick asks for one (`fresh=True` from
  `TunnelManager`); reconnects after an outage open nothing. A Chrome of
  another profile holding port 9222 here is refused, never reused.
  Every 5 s the server counts the tabs through the tunnel. Unticking stops
  the tunnel, not the browser. Log in `~/.cache/voxtunnel/<host>.cdp.log`.
  `python3 vox_cdp.py <host>` runs preflight and tunnel in the foreground.
- `install.sh` — user-level install of the desktop launcher (no root).
- `voxtunnel.desktop.in` — launcher template; `@DIR@` is replaced by
  the absolute path of this folder at install time.
- `icons/` — SVG tray icons: the VOX wordmark, outlines vectorised from
  Orbitron 900 (the site's display font), so no font needs to be installed.
  Site colours = transmitting, grey = idle, red with a diagonal cut = off.

## Installing without breaking the machine

Everything is user-level. Do NOT install anything system-wide beyond the
distribution packages listed below, and do not modify any audio
configuration: the client only READS the microphone through the existing
ALSA/PulseAudio/PipeWire stack.

1. Check dependencies (install with the distro package manager if missing):
   - `python3` and PyQt5 (`python3-pyqt5` on Debian/Ubuntu,
     `python3-qt5` on Fedora, `python-pyqt5` on Arch)
   - `alsa-utils` (for `arecord`) or `ffmpeg` as fallback recorder
   - optional: `ffmpeg` with `libopus` (Debian's has it) for the Opus mode
   - `openssh-client`
   - optional: `sox` (only for `voxtunnel.sh --tone`)
   - optional: `adb` (only for the adb tunnel)
   - optional: Chrome or Chromium (only for the Chrome tunnel)
2. `./install.sh` installs the menu launcher for the current user only
   (`~/.local/share/applications`). `./install.sh --autostart` also copies
   it to `~/.config/autostart`. Nothing else is written outside
   `~/.cache/voxtunnel/` (logs), `~/.config/voxtunnel/` (optional
   `ignore` file, `resume.json` for the few seconds of a post-update
   relaunch) and `$XDG_RUNTIME_DIR/voxtunnel/` (probe sockets;
   `~/.cache/voxtunnel/cm/` without `XDG_RUNTIME_DIR`).
3. Run `python3 voxtunnel-tray.py` (or the menu entry). A second launch exits
   immediately (single-instance lock in /tmp).

## Rules for agents

- Never commit or print the user's `~/.ssh/config` contents, host names or
  key paths: they are private. The app reads them at runtime only.
- Do not start a stream toward a host without the user asking: it sends
  live microphone audio.
- Never make the tray install anything by itself, locally or on a server:
  every install is one explicit click.
- SSH access must use keys (`BatchMode=yes`); never store passwords.
- Keep `voxtunnel.sh` free of automatic retry loops (see its header
  comment for why).
