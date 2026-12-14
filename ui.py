from deps import ensure_packages

ensure_packages({
    "feedparser": "feedparser",
    "tkinterdnd2": "tkinterdnd2",
})

from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except ImportError:
    HAS_DND = False

MOD_NAME = "rss_feed_in_luanti"
APP_TITLE = "RSS-Feed in Luanti"
BASE_DIR = Path(__file__).resolve().parent

CONFIG_PATH = BASE_DIR / "config.json"
FEED_PATH = BASE_DIR / "feed.json"
QUEUE_PATH = BASE_DIR / "queue.json"


def find_luanti_bases():
    """Find Luanti and Minetest directories."""
    home = Path.home()
    candidates = [
        home / ".luanti",
        home / ".minetest",
        BASE_DIR.parent.parent,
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
    return found


def find_worlds():
    """Find all worlds containing world.mt."""
    worlds = ["All Worlds"]
    for base in find_luanti_bases():
        worlds_dir = base / "worlds"
        if worlds_dir.exists():
            for entry in sorted(worlds_dir.iterdir()):
                if entry.is_dir() and (entry / "world.mt").exists():
                    resolved = str(entry.resolve())
                    if resolved not in worlds:
                        worlds.append(resolved)
    return worlds


def ensure_trusted_mod():
    """Ensure rss_feed_in_luanti is listed in secure.trusted_mods."""
    for base in find_luanti_bases():
        for cfg_name in ("luanti.conf", "minetest.conf"):
            cfg_path = base / cfg_name
            if not cfg_path.exists():
                continue

            lines = cfg_path.read_text(encoding="utf-8", errors="ignore").splitlines()
            updated = False
            found_key = False
            out_lines = []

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
                out_lines.append(line)

            if not found_key:
                out_lines.append(f"secure.trusted_mods = {MOD_NAME}")
                updated = True

            if updated:
                cfg_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")


def ensure_shortcuts():
    """Create desktop and application menu shortcuts pointing to ui.py in the mod folder."""
    venv_unix = BASE_DIR / ".venv" / "bin" / "python"
    venv_win = BASE_DIR / ".venv" / "Scripts" / "python.exe"
    if venv_win.exists():
        python_exe = str(venv_win)
    elif venv_unix.exists():
        python_exe = str(venv_unix)
    else:
        python_exe = sys.executable

    ui_script = str(BASE_DIR / "ui.py")
    icon_png = BASE_DIR / "icon.png"

    if sys.platform.startswith("linux"):
        entry_text = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={APP_TITLE}\n"
            "Comment=Manage RSS feeds and chat settings for Luanti\n"
            f'Exec="{python_exe}" "{ui_script}"\n'
            f"Path={BASE_DIR}\n"
            + (f"Icon={icon_png}\n" if icon_png.exists() else "Icon=applications-internet\n")
            + "Terminal=false\n"
            "Categories=Utility;Network;\n"
        )
        apps_dir = Path.home() / ".local" / "share" / "applications"
        desktop_dir = Path.home() / "Desktop"
        filename = "rss_feed_in_luanti.desktop"

        for target_dir in (apps_dir, desktop_dir):
            if target_dir.exists() or target_dir == apps_dir:
                target_dir.mkdir(parents=True, exist_ok=True)
                target_file = target_dir / filename
                target_file.write_text(entry_text, encoding="utf-8")
                mode = target_file.stat().st_mode
                target_file.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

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
            f'$sc.WorkingDirectory = "{BASE_DIR}"; '
            f'$sc.Save()'
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            check=False,
        )


class RSSFeedUI:
    def __init__(self, root, worlds):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("740x590")
        self.root.resizable(False, False)

        self.worlds = worlds
        self.feeds = self.load_json(FEED_PATH, [])
        self.config = self.load_json(CONFIG_PATH, {"max_message_length": 200, "scan_interval_minutes": 1})
        self.load_json(QUEUE_PATH, [])

        self.build_ui()
        self.refresh_tree()

    def load_json(self, path: Path, default):
        if not path.exists():
            path.write_text(json.dumps(default, indent=4) + "\n", encoding="utf-8")
            return json.loads(json.dumps(default))
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return json.loads(json.dumps(default))

    def save_json(self, path: Path, data):
        path.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")

    def build_ui(self):
        world_frame = ttk.LabelFrame(self.root, text="Target World", padding=10)
        world_frame.pack(fill="x", padx=10, pady=(8, 4))

        self.world_var = tk.StringVar(value=self.worlds[0] if self.worlds else "All Worlds")
        ttk.Combobox(world_frame, textvariable=self.world_var, values=self.worlds, width=65).pack(
            side="left", padx=(0, 5), fill="x", expand=True
        )
        ttk.Button(world_frame, text="Browse World...", command=self.browse_world).pack(side="left", padx=(2, 0))

        add_frame = ttk.LabelFrame(self.root, text="Add Feed (URL or File)", padding=10)
        add_frame.pack(fill="x", padx=10, pady=4)

        row = ttk.Frame(add_frame)
        row.pack(fill="x")

        self.source_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.source_var, width=55).pack(side="left", padx=(0, 5), fill="x", expand=True)
        ttk.Button(row, text="File...", command=self.browse_file).pack(side="left", padx=2)
        ttk.Button(row, text="Add", command=self.add_feed).pack(side="left", padx=(2, 0))

        dnd_label = (
            "Drop RSS/XML file here"
            if HAS_DND
            else "Drag & drop optional library not installed; use File... or paste path/URL"
        )
        drop_box = tk.Label(add_frame, text=dnd_label, bg="#e8eef5", fg="#222222", relief="groove", height=2)
        drop_box.pack(fill="x", pady=(8, 0))

        if HAS_DND:
            drop_box.drop_target_register(DND_FILES)
            drop_box.dnd_bind("<<Drop>>", self.on_drop)

        list_frame = ttk.LabelFrame(self.root, text="Configured Feeds", padding=10)
        list_frame.pack(fill="both", expand=True, padx=10, pady=4)

        cols = ("source", "world", "added_at")
        self.tree = ttk.Treeview(list_frame, columns=cols, show="headings", height=9)
        self.tree.heading("source", text="URL / File Path")
        self.tree.heading("world", text="Target World")
        self.tree.heading("added_at", text="Added At")
        self.tree.column("source", width=330)
        self.tree.column("world", width=210)
        self.tree.column("added_at", width=150, anchor="center")
        self.tree.pack(side="left", fill="both", expand=True)

        sb = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscroll=sb.set)
        sb.pack(side="right", fill="y")

        ttk.Button(self.root, text="Delete Selected", command=self.delete_feed).pack(anchor="e", padx=10, pady=(0, 6))

        cfg_frame = ttk.LabelFrame(self.root, text="Settings (config.json)", padding=10)
        cfg_frame.pack(fill="x", padx=10, pady=(0, 10))

        ttk.Label(cfg_frame, text="Max Length:").grid(row=0, column=0, sticky="w", padx=5)
        self.len_var = tk.IntVar(value=int(self.config.get("max_message_length", 200)))
        ttk.Spinbox(cfg_frame, from_=20, to=1000, increment=10, textvariable=self.len_var, width=8).grid(row=0, column=1, padx=5)

        ttk.Label(cfg_frame, text="Interval (min):").grid(row=0, column=2, sticky="w", padx=(15, 5))
        self.interval_var = tk.IntVar(value=int(self.config.get("scan_interval_minutes", 1)))
        ttk.Combobox(
            cfg_frame,
            textvariable=self.interval_var,
            values=[1, 5, 10, 15, 30, 60],
            width=7,
            state="readonly",
        ).grid(row=0, column=3, padx=5)

        ttk.Button(cfg_frame, text="Save", command=self.save_config).grid(row=0, column=4, padx=(15, 5))

    def browse_world(self):
        folder = filedialog.askdirectory(title="Select Luanti World")
        if folder:
            resolved = str(Path(folder).resolve())
            self.world_var.set(resolved)

    def browse_file(self):
        path = filedialog.askopenfilename(
            title="Select Feed File",
            filetypes=[("RSS / XML", "*.xml *.rss"), ("All files", "*.*")],
        )
        if path:
            self.source_var.set(path)

    def on_drop(self, event):
        self.source_var.set(event.data.strip("{}"))
        self.add_feed()

    def add_feed(self):
        source = self.source_var.get().strip()
        if not source:
            messagebox.showwarning("Missing Input", "Enter a URL or file path.")
            return

        selected_world = self.world_var.get().strip()
        world_val = "" if (not selected_world or selected_world == "All Worlds") else selected_world

        if any(f.get("source") == source and (f.get("world") or "") == world_val for f in self.feeds):
            messagebox.showinfo("Already Added", "This feed is already configured for this target.")
            return

        self.feeds.append({
            "source": source,
            "world": world_val,
            "added_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        self.save_json(FEED_PATH, self.feeds)
        self.source_var.set("")
        self.refresh_tree()

    def delete_feed(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("No Selection", "Select a feed to delete.")
            return

        for item_id in selected:
            vals = self.tree.item(item_id, "values")
            src_val = vals[0]
            world_disp = vals[1]
            world_val = "" if world_disp == "All Worlds" else world_disp
            self.feeds = [
                f for f in self.feeds
                if not (f.get("source") == src_val and (f.get("world") or "") == world_val)
            ]

        self.save_json(FEED_PATH, self.feeds)
        self.refresh_tree()

    def refresh_tree(self):
        for row in self.tree.get_children():
            self.tree.delete(row)
        for feed in self.feeds:
            world_disp = feed.get("world") or "All Worlds"
            self.tree.insert("", "end", values=(feed.get("source", ""), world_disp, feed.get("added_at", "")))

    def save_config(self):
        try:
            max_len = int(self.len_var.get())
            interval = int(self.interval_var.get())
            if max_len < 20 or interval < 1:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid Value", "Enter valid positive numbers.")
            return

        self.config["max_message_length"] = max_len
        self.config["scan_interval_minutes"] = interval
        self.save_json(CONFIG_PATH, self.config)
        messagebox.showinfo("Saved", "Settings saved to config.json.")


def main():
    ensure_trusted_mod()
    ensure_shortcuts()
    worlds = find_worlds()
    root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
    RSSFeedUI(root, worlds)
    root.mainloop()


if __name__ == "__main__":
    main()
