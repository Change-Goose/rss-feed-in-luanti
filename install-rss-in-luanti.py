import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import urllib.request
import venv

MOD_NAME = "rss_feed_in_luanti"
APP_TITLE = "RSS-Feed in Luanti"
GITHUB_RAW_BASE = "https://raw.githubusercontent.com/Change-Goose/rss-feed-in-luanti/refs/heads/main"

GITHUB_FILES = [
    "init.lua",
    "main.py",
    "ui.py",
    "deps.py",
    "mod.conf",
]

SCRIPT_DIR = Path(__file__).resolve().parent


def find_luanti_bases():
    """Find existing Luanti or Minetest base directories."""
    home = Path.home()
    candidates = [
        home / ".luanti",
        home / ".minetest",
    ]
    if sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA", "")
        localappdata = os.environ.get("LOCALAPPDATA", "")
        if appdata:
            candidates.extend([Path(appdata) / "Luanti", Path(appdata) / "Minetest"])
        if localappdata:
            candidates.extend([Path(localappdata) / "Luanti", Path(localappdata) / "Minetest"])

    found = []
    for cand in candidates:
        resolved = cand.resolve()
        if resolved.exists() and resolved not in found:
            found.append(resolved)

    if not found:
        default_base = (home / ".luanti").resolve()
        default_base.mkdir(parents=True, exist_ok=True)
        found.append(default_base)

    return found


def resolve_mod_dir():
    """Resolve the target mod directory inside mods/rss_feed_in_luanti."""
    if SCRIPT_DIR.parent.name == "mods" and SCRIPT_DIR.name == MOD_NAME:
        return SCRIPT_DIR
    bases = find_luanti_bases()
    return bases[0] / "mods" / MOD_NAME


def download_mod_files(mod_dir: Path):
    """Download mod scripts from GitHub into mod_dir."""
    mod_dir.mkdir(parents=True, exist_ok=True)
    for filename in GITHUB_FILES:
        url = f"{GITHUB_RAW_BASE}/{filename}"
        dest = mod_dir / filename
        print(f"[Installer] Downloading {filename}...")
        try:
            with urllib.request.urlopen(url, timeout=20) as resp:
                dest.write_bytes(resp.read())
        except Exception as exc:
            local_src = SCRIPT_DIR / filename
            if local_src.exists() and local_src.resolve() != dest.resolve():
                shutil.copy2(local_src, dest)
                print(f"[Installer] Copied local {filename} ({exc})")
            else:
                print(f"[Installer] Warning: Could not fetch {filename}: {exc}")


def ensure_python_mod_layout(mod_dir: Path):
    """Create Feeds folder and Python-only config.json in the mod directory."""
    feeds_dir = mod_dir / "Feeds"
    feeds_dir.mkdir(parents=True, exist_ok=True)

    config_path = mod_dir / "config.json"
    if not config_path.exists():
        default_config = {
            "max_message_length": 200,
            "scan_interval_minutes": 1,
            "feeds": []
        }
        config_path.write_text(json.dumps(default_config, indent=4) + "\n", encoding="utf-8")
        print("[Installer] Created Python config.json")


def setup_venv(mod_dir: Path) -> Path:
    """Create .venv inside mod_dir and install feedparser (and optional tkinterdnd2)."""
    venv_dir = mod_dir / ".venv"
    venv_py = (venv_dir / "Scripts" / "python.exe") if sys.platform.startswith("win") else (venv_dir / "bin" / "python")

    if not venv_py.exists():
        print("[Installer] Creating virtual environment (.venv)...")
        venv.EnvBuilder(with_pip=True).create(str(venv_dir))

    for pkg in ("feedparser", "tkinterdnd2"):
        print(f"[Installer] Installing {pkg}...")
        try:
            subprocess.check_call([str(venv_py), "-m", "pip", "install", "--quiet", pkg])
        except subprocess.CalledProcessError:
            print(f"[Installer] Note: Could not install {pkg}.")

    return venv_py


def setup_autostart(mod_dir: Path, python_exe: Path):
    """Register main.py in OS autostart so it runs without needing Lua trust."""
    main_script = mod_dir / "main.py"

    if sys.platform.startswith("linux"):
        autostart_dir = Path.home() / ".config" / "autostart"
        autostart_dir.mkdir(parents=True, exist_ok=True)
        entry_path = autostart_dir / "rss_feed_in_luanti_scanner.desktop"
        content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=RSS-Feed in Luanti Scanner\n"
            "Comment=Background RSS fetcher writing plain text messages for Luanti\n"
            f'Exec="{python_exe}" "{main_script}" --mod-dir "{mod_dir}"\n'
            f"Path={mod_dir}\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n"
        )
        entry_path.write_text(content, encoding="utf-8")
        entry_path.chmod(entry_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        print(f"[Installer] Added Linux autostart entry: {entry_path}")

        # Start scanner right away in background so it works immediately after install
        subprocess.Popen(
            [str(python_exe), str(main_script), "--mod-dir", str(mod_dir)],
            cwd=str(mod_dir),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    elif sys.platform.startswith("win"):
        startup_dir = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        startup_dir.mkdir(parents=True, exist_ok=True)
        bat_path = startup_dir / "rss_feed_in_luanti_scanner.bat"
        bat_path.write_text(
            f'@echo off\r\ncd /d "{mod_dir}"\r\nstart "" "{python_exe}" "{main_script}" --mod-dir "{mod_dir}"\r\n',
            encoding="utf-8",
        )
        print(f"[Installer] Added Windows startup script: {bat_path}")

        subprocess.Popen(
            [str(python_exe), str(main_script), "--mod-dir", str(mod_dir)],
            cwd=str(mod_dir),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
        )


def create_ui_shortcut(mod_dir: Path, python_exe: Path):
    """Create desktop and menu shortcut for ui.py."""
    ui_script = mod_dir / "ui.py"
    icon_png = mod_dir / "icon.png"

    if sys.platform.startswith("linux"):
        entry_text = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={APP_TITLE}\n"
            "Comment=Manage RSS feeds and per-world subscriptions\n"
            f'Exec="{python_exe}" "{ui_script}"\n'
            f"Path={mod_dir}\n"
            + (f"Icon={icon_png}\n" if icon_png.exists() else "Icon=applications-internet\n")
            + "Terminal=false\n"
            "Categories=Utility;Network;\n"
        )
        apps_dir = Path.home() / ".local" / "share" / "applications"
        desktop_dir = Path.home() / "Desktop"
        for target_dir in (apps_dir, desktop_dir):
            if target_dir.exists() or target_dir == apps_dir:
                target_dir.mkdir(parents=True, exist_ok=True)
                p = target_dir / "rss_feed_in_luanti.desktop"
                p.write_text(entry_text, encoding="utf-8")
                p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

        if shutil.which("update-desktop-database"):
            subprocess.run(["update-desktop-database", str(apps_dir)], check=False)
        if shutil.which("kbuildsycoca6"):
            subprocess.run(["kbuildsycoca6"], check=False)
        elif shutil.which("kbuildsycoca5"):
            subprocess.run(["kbuildsycoca5"], check=False)

    elif sys.platform.startswith("win"):
        desktop_dir = Path.home() / "Desktop"
        desktop_dir.mkdir(parents=True, exist_ok=True)
        lnk_path = desktop_dir / f"{APP_TITLE}.lnk"
        ps_cmd = (
            f'$ws = New-Object -ComObject WScript.Shell; '
            f'$sc = $ws.CreateShortcut("{lnk_path}"); '
            f'$sc.TargetPath = "{python_exe}"; '
            f'$sc.Arguments = "\\"{ui_script}\\""; '
            f'$sc.WorkingDirectory = "{mod_dir}"; '
            f'$sc.Save()'
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            check=False,
        )


def main():
    print("=== RSS-Feed in Luanti Installer ===")
    mod_dir = resolve_mod_dir()
    print(f"[Installer] Mod folder: {mod_dir}")
    download_mod_files(mod_dir)
    ensure_python_mod_layout(mod_dir)
    venv_py = setup_venv(mod_dir)
    setup_autostart(mod_dir, venv_py)
    create_ui_shortcut(mod_dir, venv_py)
    print("=== Done! ===")


if __name__ == "__main__":
    main()
