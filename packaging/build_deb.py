"""Build the .deb that installs footprint-ai: the command and the app (Ubuntu 24.04 or newer, Debian 13 or newer).

    python3 packaging/build_deb.py           # builds dist/footprint-ai_<version>_all.deb
    python3 packaging/build_deb.py --check   # builds it, then runs what was packaged, on a private display
    python3 packaging/build_deb.py --check-installed   # the same check on the installed package

GTK, libadwaita and PyGObject are the system's own (apt installs them with the
package); the rest is this repository's files. Nothing is downloaded or
compiled. Needs dpkg-deb, and xvfb and dbus-run-session to check; no root.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "footprint-ai"
PACKAGE = "footprint-ai"
APP_ID = "io.github.gluontools.FootprintAI"  # footprint_window.APP_ID
SUMMARY = "Tokens, energy, CO2 and water behind the AI assistance in your repositories"
DESCRIPTION = """ Counts the tokens Claude Code used on each of your git repositories, from
 its session files on this computer, and estimates the energy, CO2 and water
 behind them. Keeps a badge and a summary in the repositories you choose, from
 a window, the command line or a commit hook."""
FILES = ("footprint_ai.py", "footprint_repos.py", "footprint_updates.py", "footprint_window.py",
         "coefficients.json", "equivalents.json")
COMMANDS = {"footprint-ai": "footprint_ai", "footprint-ai-app": "footprint_window"}
DEPENDS = ["python3 (>= 3.12)", "python3-gi", "gir1.2-gtk-4.0 (>= 4.12)", "gir1.2-adw-1 (>= 1.5)", "git"]
RECOMMENDS = ["fonts-noto-color-emoji"]


def version() -> str:
    return re.search(r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)


def write(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)


def commit() -> str | None:
    """The commit packaged, for the app to pin a repository's GitHub check to it. None if GitHub doesn't have these files."""
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True).stdout.strip()
    if git("status", "--porcelain", "--", *FILES, "action.yml"):
        return None
    if os.environ.get("GITHUB_EVENT_NAME") == "push":  # a shallow checkout, without the branch it is on
        return git("rev-parse", "HEAD") or None
    sys.path.insert(0, str(ROOT))
    import footprint_repos
    return footprint_repos.own_commit()


def build() -> Path:
    tree = ROOT / "build" / "deb"
    shutil.rmtree(tree, ignore_errors=True)
    home = tree / "usr" / "lib" / PACKAGE
    for name in FILES:  # beside each other: a commit hook runs /usr/lib/footprint-ai/footprint_ai.py
        write(home / name, (ROOT / name).read_text(encoding="utf-8"))
    packaged = commit()
    if packaged:
        write(home / "commit", packaged + "\n")
    for command, module in COMMANDS.items():
        # -I: only the system's packages and ours, never what pip left in the user's home
        write(tree / "usr" / "bin" / command, f"""#!/usr/bin/python3 -I
import sys

sys.path.insert(0, "/usr/lib/{PACKAGE}")
from {module} import main

sys.exit(main())
""", 0o755)

    # Named after the application id, so the desktop matches windows to the entry
    write(tree / "usr" / "share" / "applications" / f"{APP_ID}.desktop", f"""[Desktop Entry]
Type=Application
Name={NAME}
Comment={SUMMARY}
Exec=/usr/bin/footprint-ai-app
Icon={APP_ID}
Terminal=false
Categories=Utility;
Keywords=ai;claude;tokens;energy;carbon;co2;water;footprint;
StartupWMClass={APP_ID}
""")
    write(tree / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg",
          (ROOT / "icon.svg").read_text(encoding="utf-8"))
    write(tree / "usr" / "share" / "doc" / PACKAGE / "copyright",
          f"{NAME}: https://github.com/GluonTools/{PACKAGE}\nCopyright (C) 2026 The footprint-ai contributors.\n"
          "GNU General Public License, version 3 or (at your option) any later version:\n\n"
          + (ROOT / "LICENSE").read_text(encoding="utf-8"))

    size = sum(f.stat().st_size for f in tree.rglob("*") if f.is_file()) // 1024
    write(tree / "DEBIAN" / "control", f"""Package: {PACKAGE}
Version: {version()}
Architecture: all
Maintainer: GluonTools <noreply@github.com>
Installed-Size: {size}
Depends: {", ".join(DEPENDS)}
Recommends: {", ".join(RECOMMENDS)}
Section: utils
Priority: optional
Homepage: https://github.com/GluonTools/{PACKAGE}
Description: {SUMMARY}
{DESCRIPTION}
""")
    write(tree / "DEBIAN" / "postinst", f"""#!/bin/sh
set -e
if [ "$1" = configure ]; then
    # Compile once, for a faster start (the app cannot write here later)
    python3 -I -m compileall -q /usr/lib/{PACKAGE} || true
fi
""", 0o755)
    write(tree / "DEBIAN" / "prerm", f"""#!/bin/sh
set -e
rm -rf /usr/lib/{PACKAGE}/__pycache__
""", 0o755)

    for path in [tree, *tree.rglob("*")]:  # whatever the umask of who builds it
        path.chmod(0o755 if path.is_dir() or os.access(path, os.X_OK) else 0o644)
    target = ROOT / "dist" / f"{PACKAGE}_{version()}_all.deb"
    target.parent.mkdir(exist_ok=True)
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(tree), str(target)], check=True)
    print(f"{target} ({target.stat().st_size / 1e3:.0f} kB)")
    return target


def check(root: Path) -> None:
    """The packaged command answers, and the app opens a window and keeps it open.
    On a private display and in a throwaway home folder."""
    home = root / "usr" / "lib" / PACKAGE
    with tempfile.TemporaryDirectory() as tmp:
        env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_") and k not in ("WAYLAND_DISPLAY", "DISPLAY", "CLAUDE_CONFIG_DIR")}
        env.update(HOME=tmp, FOOTPRINT_NO_UPDATE_CHECK="1", PYTHONDONTWRITEBYTECODE="1", GDK_BACKEND="x11",
                   GDK_DEBUG="no-portals", GTK_A11Y="none", GSETTINGS_BACKEND="memory")

        def command(name: str) -> list[str]:
            if root == Path("/"):
                return [f"/usr/bin/{name}"]
            launcher = Path(tmp) / name  # the packaged one, looking where it was unpacked
            write(launcher, (root / "usr/bin" / name).read_text().replace(f"/usr/lib/{PACKAGE}", str(home)), 0o755)
            return [str(launcher)]

        said = subprocess.run([*command("footprint-ai"), "--version"], env=env, check=True, capture_output=True, text=True).stdout.strip()
        if said != f"footprint-ai {version()}":
            sys.exit(f"The command says {said!r}, not version {version()}.")
        # a bus that starts no services: the desktop's own would leave things mounted in the throwaway home
        bus = Path(tmp) / "bus.conf"
        bus.write_text("""<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen>
<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy>
</busconfig>
""")
        log = Path(tmp) / "log"
        with log.open("w") as out:
            p = subprocess.Popen(["dbus-run-session", f"--config-file={bus}", "--", "xvfb-run", "-a", *command("footprint-ai-app")], env=env, stdout=out,
                                 stderr=subprocess.STDOUT, start_new_session=True)
        try:
            time.sleep(8)  # without a window, a GTK application ends at once
            running = p.poll() is None
        finally:
            if p.poll() is None:
                os.killpg(p.pid, 15)
                p.wait(timeout=10)
        text = log.read_text()
    if not running or "Traceback" in text:
        sys.exit(f"The app did not open:\n{text}")
    print(f"{said}: the command answers, the app opens and stays open.")


def main() -> None:
    if "--check-installed" in sys.argv:
        check(Path("/"))
        return
    target = build()
    if "--check" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["dpkg-deb", "-x", str(target), tmp], check=True)
            check(Path(tmp))


if __name__ == "__main__":
    main()
