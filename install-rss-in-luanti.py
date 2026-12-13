import os
from pathlib import Path
import stat
import subprocess
import sys
import venv

MOD_NAME = "rss_feed_in_luanti"
BASE_DIR = Path(__file__).resolve().parent
VENV_DIR = BASE_DIR / ".venv"


def get_venv_python():
    """Return the path to the Python executable inside .venv."""
    if sys.platform.startswith("win"):
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def setup_venv_and_packages():
    """Create a virtual environment if needed and install required packages."""
    venv_py = get_venv_python()
    if not venv_py.exists():
        print("[Installer] Creating virtual environment (.venv)...")
        builder = venv.EnvBuilder(with_pip=True)
        builder.create(str(VENV_DIR))

    for pkg in ("feedparser", "tkinterdnd2"):
        print(f"[Installer] Installing '{pkg}' into .venv...")
        try:
            subprocess.check_call(
                [str(venv_py), "-m", "pip", "install", "--quiet", pkg]
            )
        except subprocess.CalledProcessError:
            print(f"[Installer] Warning: Could not install optional/package '{pkg}'.")


def find_luanti_bases():
    """Find Luanti or Minetest directories on Linux and Windows."""
    home = Path.home()
    candidates = [
        home / ".minetest",
        home / ".luanti",
        BASE_DIR.parent.parent,
    ]
    if sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA", "")
        localappdata = os.environ.get("LOCALAPPDATA", "")
        if appdata:
            candidates.extend([
                Path(appdata) / "Minetest",
                Path(appdata) / "Luanti",
            ])
        if localappdata:
            candidates.extend([
                Path(localappdata) / "Minetest",
                Path(localappdata) / "Luanti",
            ])

    found = []
    for cand in candidates:
        resolved = cand.resolve()
        if resolved.exists() and resolved not in found:
            found.append(resolved)
    return found


def trust_mod_in_configs():
    """Scan Luanti/Minetest config files and ensure rss_feed_in_luanti is trusted."""
    bases = find_luanti_bases()
    if not bases:
        print("[Installer] No Luanti/Minetest directory found yet.")
        return

    for base in bases:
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


def create_desktop_shortcut():
    """Create a desktop shortcut for ui.py on Linux or Windows."""
    venv_py = get_venv_python()
    python_exe = str(venv_py) if venv_py.exists() else sys.executable
    ui_script = str(BASE_DIR / "ui.py")
    icon_png = BASE_DIR / "icon.png"

    if sys.platform.startswith("linux"):
        desktop_entry = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=RSS-Feed in Luanti Manager\n"
            "Comment=Manage RSS feeds and world settings for RSS Feed in Luanti\n"
            f'Exec="{python_exe}" "{ui_script}"\n'
            f'Path={BASE_DIR}\n'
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
                print(f"[Installer] Created Linux shortcut: {entry_path}")

    elif sys.platform.startswith("win"):
        desktop_dir = Path.home() / "Desktop"
        desktop_dir.mkdir(parents=True, exist_ok=True)
        lnk_path = desktop_dir / "RSS-Feed_in_Luanti Manager.lnk"
        ps_script = (
            f'$ws = New-Object -ComObject WScript.Shell; '
            f'$sc = $ws.CreateShortcut("{lnk_path}"); '
            f'$sc.TargetPath = "{python_exe}"; '
            f'$sc.Arguments = "\\"{ui_script}\\""; '
            f'$sc.WorkingDirectory = "{BASE_DIR}"; '
            f'$sc.Save()'
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            check=False,
        )
        print(f"[Installer] Created Windows shortcut: {lnk_path}")


def main():
    print("=== RSS-Feed_in_Luanti Installer ===")
    setup_venv_and_packages()
    trust_mod_in_configs()
    create_desktop_shortcut()
    print("=== Installation complete! ===")


if __name__ == "__main__":
    main()
