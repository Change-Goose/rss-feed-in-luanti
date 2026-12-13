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
APP_DISPLAY_NAME = "RSS-Feed in Luanti"
GITHUB_RAW_BASE = "https://raw.githubusercontent.com/Change-Goose/rss-feed-in-luanti/refs/heads/main"

# Code and config files hosted on GitHub (no .json files on GitHub)
GITHUB_FILES = [
    "init.lua",
    "main.py",
    "ui.py",
    "deps.py",
    "mod.conf",
]

SCRIPT_DIR = Path(__file__).resolve().parent


def find_luanti_bases():
    """Find ~/.luanti or ~/.minetest (and Windows equivalents if present)."""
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
        # Default to ~/.luanti if neither exists yet
        default_base = (home / ".luanti").resolve()
        default_base.mkdir(parents=True, exist_ok=True)
        found.append(default_base)

    return found


def resolve_mod_dir():
    """Determine the target mod folder inside ~/.luanti/mods/rss_feed_in_luanti or ~/.minetest/..."""
    # If this script is already inside a mods/<mod_name> folder, use it
    if SCRIPT_DIR.parent.name == "mods" and SCRIPT_DIR.name == MOD_NAME:
        return SCRIPT_DIR

    bases = find_luanti_bases()
    return bases[0] / "mods" / MOD_NAME


def download_mod_files(mod_dir: Path):
    """Download required files from GitHub raw URLs into the mod directory."""
    mod_dir.mkdir(parents=True, exist_ok=True)
    for filename in GITHUB_FILES:
        url = f"{GITHUB_RAW_BASE}/{filename}"
        dest = mod_dir / filename
        print(f"[Installer] Downloading {filename} from GitHub...")
        try:
            with urllib.request.urlopen(url, timeout=20) as resp:
                data = resp.read()
            dest.write_bytes(data)
        except Exception as exc:
            # If the script was run directly from a local folder containing the file, copy it as fallback
            local_src = SCRIPT_DIR / filename
            if local_src.exists() and local_src.resolve() != dest.resolve():
                shutil.copy2(local_src, dest)
                print(f"[Installer] Copied local {filename} (download failed: {exc})")
            else:
                print(f"[Installer] Warning: Could not download {filename}: {exc}")


def ensure_default_json_files(mod_dir: Path):
    """Create default JSON files locally (not downloaded from GitHub)."""
    defaults = {
        "config.json": {"max_message_length": 200, "scan_interval_minutes": 5},
        "feed.json": [],
        "queue.json": [],
    }
    for name, content in defaults.items():
        path = mod_dir / name
        if not path.exists():
            path.write_text(json.dumps(content, indent=4) + "\n", encoding="utf-8")
            print(f"[Installer] Created default {name}")


def setup_venv_and_packages(mod_dir: Path):
    """Create .venv inside the mod folder and install Python dependencies."""
    venv_dir = mod_dir / ".venv"
    venv_py = (venv_dir / "Scripts" / "python.exe") if sys.platform.startswith("win") else (venv_dir / "bin" / "python")

    if not venv_py.exists():
        print("[Installer] Creating virtual environment (.venv)...")
        builder = venv.EnvBuilder(with_pip=True)
        builder.create(str(venv_dir))

    for pkg in ("feedparser", "tkinterdnd2"):
        print(f"[Installer] Installing '{pkg}' in .venv...")
        try:
            subprocess.check_call([str(venv_py), "-m", "pip", "install", "--quiet", pkg])
        except subprocess.CalledProcessError:
            print(f"[Installer] Warning: Could not install '{pkg}'.")

    return venv_py


def trust_mod_in_configs():
    """Add rss_feed_in_luanti to secure.trusted_mods in Luanti/Minetest configs."""
    for base in find_luanti_bases():
        for cfg_name in ("luanti.conf", "minetest.conf"):
            cfg_path = base / cfg_name
            if not cfg_path.exists():
                continue

            lines = cfg_path.read_text(encoding="utf-8", errors="ignore").splitlines()
            updated = False
            found_key = False
            new_lines = []

            for line in lines:
                stripped = line.strip()
                if stripped.startswith("secure.trusted_mods"):
                    found_key = True
                    _, _, rhs = line.partition("=")
                    mods = [m.strip() for m in rhs.split(",") if m.strip()]
                    if MOD_NAME not in mods:
                        mods.append(MOD_NAME)
                        line = f"secure.trusted_mods = {', '.join(mods)}"
                        updated = True
                new_lines.append(line)

            if not found_key:
                new_lines.append(f"secure.trusted_mods = {MOD_NAME}")
                updated = True

            if updated:
                cfg_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
                print(f"[Installer] Updated {cfg_path} with trusted mod '{MOD_NAME}'.")


def refresh_desktop_database():
    """Refresh Linux desktop application database and caches."""
    apps_dir = Path.home() / ".local" / "share" / "applications"
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(apps_dir)], check=False)
    if shutil.which("xdg-desktop-menu"):
        subprocess.run(["xdg-desktop-menu", "forceupdate"], check=False)
    if shutil.which("kbuildsycoca6"):
        subprocess.run(["kbuildsycoca6"], check=False)
    elif shutil.which("kbuildsycoca5"):
        subprocess.run(["kbuildsycoca5"], check=False)


def create_desktop_shortcut(mod_dir: Path, python_exe: Path):
    """Create desktop and menu shortcuts pointing to ui.py inside mod_dir."""
    ui_script = mod_dir / "ui.py"
    icon_png = mod_dir / "icon.png"

    if sys.platform.startswith("linux"):
        desktop_entry = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={APP_DISPLAY_NAME}\n"
            "Comment=Manage RSS feeds and world settings for RSS-Feed in Luanti\n"
            f'Exec="{python_exe}" "{ui_script}"\n'
            f"Path={mod_dir}\n"
            + (f"Icon={icon_png}\n" if icon_png.exists() else "Icon=applications-internet\n")
            + "Terminal=false\n"
            "Categories=Utility;Network;\n"
        )
        apps_dir = Path.home() / ".local" / "share" / "applications"
        desktop_dir = Path.home() / "Desktop"
        filename = "rss_feed_in_luanti_ui.desktop"

        for target_dir in (apps_dir, desktop_dir):
            if target_dir.exists() or target_dir == apps_dir:
                target_dir.mkdir(parents=True, exist_ok=True)
                entry_path = target_dir / filename
                entry_path.write_text(desktop_entry, encoding="utf-8")
                mode = entry_path.stat().st_mode
                entry_path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

        refresh_desktop_database()
        print("[Installer] Created Linux .desktop entry and refreshed desktop database.")

    elif sys.platform.startswith("win"):
        desktop_dir = Path.home() / "Desktop"
        desktop_dir.mkdir(parents=True, exist_ok=True)
        lnk_path = desktop_dir / f"{APP_DISPLAY_NAME}.lnk"
        ps_script = (
            f'$ws = New-Object -ComObject WScript.Shell; '
            f'$sc = $ws.CreateShortcut("{lnk_path}"); '
            f'$sc.TargetPath = "{python_exe}"; '
            f'$sc.Arguments = "\\"{ui_script}\\""; '
            f'$sc.WorkingDirectory = "{mod_dir}"; '
            f'$sc.Save()'
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            check=False,
        )
        print(f"[Installer] Created Windows shortcut: {lnk_path}")


def main():
    print("=== RSS-Feed in Luanti Installer ===")
    mod_dir = resolve_mod_dir()
    print(f"[Installer] Target mod directory: {mod_dir}")
    download_mod_files(mod_dir)
    ensure_default_json_files(mod_dir)
    venv_py = setup_venv_and_packages(mod_dir)
    trust_mod_in_configs()
    create_desktop_shortcut(mod_dir, venv_py)
    print("=== Installation complete! ===")


if __name__ == "__main__":
    main()
