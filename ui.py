from deps import ensure_packages

ensure_packages({
    "feedparser": "feedparser",
    "tkinterdnd2": "tkinterdnd2",
})

from datetime import datetime
import json
import os
from pathlib import Path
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
BASE_DIR = Path(__file__).resolve().parent


def ensure_desktop_shortcut():
    """Create a desktop shortcut for ui.py on Linux and Windows if missing."""
    python_exe = sys.executable
    ui_script = str(BASE_DIR / "ui.py")
    icon_png = BASE_DIR / "icon.png"

    if sys.platform.startswith("linux"):
        desktop_entry = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=RSS-Feed_in_Luanti Manager\n"
            "Comment=Manage RSS feeds and world settings for RSS-Feed_in_Luanti\n"
            f'Exec="{python_exe}" "{ui_script}"\n'
            f"Path={BASE_DIR}\n"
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
                if not entry_path.exists():
                    entry_path.write_text(desktop_entry, encoding="utf-8")
                    mode = entry_path.stat().st_mode
                    entry_path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    elif sys.platform.startswith("win"):
        desktop_dir = Path.home() / "Desktop"
        desktop_dir.mkdir(parents=True, exist_ok=True)
        lnk_path = desktop_dir / "RSS-Feed_in_Luanti Manager.lnk"
        if not lnk_path.exists():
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


def detect_luanti_bases():
    """Find Luanti or Minetest base directories on Linux and Windows."""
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


def find_worlds():
    """Discover existing world directories containing world.mt."""
    worlds = []
    for base in detect_luanti_bases():
        worlds_root = base / "worlds"
        if worlds_root.exists():
            for child in sorted(worlds_root.iterdir()):
                if child.is_dir() and (child / "world.mt").exists():
                    worlds.append(str(child))
    return worlds


def trust_mod_in_luanti_config():
    """Ensure rss_feed_in_luanti is present in secure.trusted_mods."""
    for base in detect_luanti_bases():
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


class RSSManagerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("RSS-Feed_in_Luanti - Manager")
        self.root.geometry("720x580")
        self.root.resizable(False, False)

        ensure_desktop_shortcut()
        trust_mod_in_luanti_config()

        discovered_worlds = find_worlds()
        default_world = discovered_worlds[0] if discovered_worlds else str(BASE_DIR)

        self.world_var = tk.StringVar(value=default_world)
        self.feeds = []
        self.config = {"max_message_length": 200, "scan_interval_minutes": 5}

        self.setup_ui(discovered_worlds)
        self.load_world_data()

    def world_paths(self):
        world_dir = Path(self.world_var.get().strip() or str(BASE_DIR))
        world_dir.mkdir(parents=True, exist_ok=True)
        return {
            "feed": world_dir / "rss_feed.json",
            "config": world_dir / "rss_config.json",
        }

    def load_json(self, filepath, default):
        path = Path(filepath)
        if not path.exists():
            path.write_text(json.dumps(default, indent=4), encoding="utf-8")
            return json.loads(json.dumps(default))
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return json.loads(json.dumps(default))

    def save_json(self, filepath, data):
        Path(filepath).write_text(json.dumps(data, indent=4), encoding="utf-8")

    def setup_ui(self, discovered_worlds):
        # --- World Selection ---
        world_frame = ttk.LabelFrame(self.root, text="Target Luanti World", padding=10)
        world_frame.pack(fill="x", padx=10, pady=(8, 4))

        self.combo_world = ttk.Combobox(
            world_frame,
            textvariable=self.world_var,
            values=discovered_worlds,
            width=62,
        )
        self.combo_world.pack(side="left", padx=(0, 5), fill="x", expand=True)
        self.combo_world.bind("<<ComboboxSelected>>", lambda _e: self.load_world_data())

        btn_world = ttk.Button(world_frame, text="Browse World...", command=self.browse_world)
        btn_world.pack(side="left", padx=2)

        btn_reload = ttk.Button(world_frame, text="Load World", command=self.load_world_data)
        btn_reload.pack(side="left", padx=(2, 0))

        # --- Add Feed ---
        add_frame = ttk.LabelFrame(self.root, text="Add New RSS Feed (URL or File Path)", padding=10)
        add_frame.pack(fill="x", padx=10, pady=4)

        input_row = ttk.Frame(add_frame)
        input_row.pack(fill="x")

        self.source_var = tk.StringVar()
        self.entry_source = ttk.Entry(input_row, textvariable=self.source_var, width=55)
        self.entry_source.pack(side="left", padx=(0, 5), fill="x", expand=True)

        btn_browse = ttk.Button(input_row, text="Browse File...", command=self.browse_file)
        btn_browse.pack(side="left", padx=2)

        btn_add = ttk.Button(input_row, text="Add Feed", command=self.add_feed)
        btn_add.pack(side="left", padx=(2, 0))

        dnd_text = (
            "Drag and drop an RSS/XML file here"
            if HAS_DND
            else "Tip: Drag & Drop unavailable in this environment; use Browse File or paste path"
        )
        self.lbl_dnd = tk.Label(
            add_frame,
            text=dnd_text,
            bg="#e8eef5",
            fg="#333333",
            relief="groove",
            height=2,
        )
        self.lbl_dnd.pack(fill="x", pady=(8, 0))

        if HAS_DND:
            self.lbl_dnd.drop_target_register(DND_FILES)
            self.lbl_dnd.dnd_bind("<<Drop>>", self.handle_drop)

        # --- Feed List ---
        list_frame = ttk.LabelFrame(self.root, text="World RSS Feeds", padding=10)
        list_frame.pack(fill="both", expand=True, padx=10, pady=4)

        columns = ("source", "added_at")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings", height=9)
        self.tree.heading("source", text="Feed URL / File Path")
        self.tree.heading("added_at", text="Added On")
        self.tree.column("source", width=480)
        self.tree.column("added_at", width=170, anchor="center")
        self.tree.pack(side="left", fill="both", expand=True)

        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscroll=scrollbar.set)
        scrollbar.pack(side="right", fill="y")

        btn_delete = ttk.Button(self.root, text="Delete Selected Feed", command=self.delete_feed)
        btn_delete.pack(anchor="e", padx=10, pady=(0, 6))

        # --- World Config ---
        cfg_frame = ttk.LabelFrame(self.root, text="World Chat & Scanner Settings", padding=10)
        cfg_frame.pack(fill="x", padx=10, pady=(0, 10))

        ttk.Label(cfg_frame, text="Max Chat Length (chars):").grid(row=0, column=0, sticky="w", padx=5)
        self.len_var = tk.IntVar(value=200)
        spin_len = ttk.Spinbox(cfg_frame, from_=20, to=1000, increment=10, textvariable=self.len_var, width=8)
        spin_len.grid(row=0, column=1, sticky="w", padx=5)

        ttk.Label(cfg_frame, text="Scan Interval (min):").grid(row=0, column=2, sticky="w", padx=(15, 5))
        self.interval_var = tk.IntVar(value=5)
        combo_interval = ttk.Combobox(
            cfg_frame,
            textvariable=self.interval_var,
            values=[1, 5, 10, 15, 30, 60],
            width=7,
            state="readonly",
        )
        combo_interval.grid(row=0, column=3, sticky="w", padx=5)

        btn_save_cfg = ttk.Button(cfg_frame, text="Save Settings", command=self.save_settings)
        btn_save_cfg.grid(row=0, column=4, padx=(15, 5))

    def browse_world(self):
        folder = filedialog.askdirectory(title="Select Luanti World Folder")
        if folder:
            self.world_var.set(folder)
            self.load_world_data()

    def load_world_data(self):
        paths = self.world_paths()
        self.feeds = self.load_json(paths["feed"], [])
        self.config = self.load_json(
            paths["config"],
            {"max_message_length": 200, "scan_interval_minutes": 5},
        )
        self.len_var.set(int(self.config.get("max_message_length", 200)))
        self.interval_var.set(int(self.config.get("scan_interval_minutes", 5)))
        self.refresh_feed_list()

    def handle_drop(self, event):
        file_path = event.data.strip("{}")
        self.source_var.set(file_path)
        self.add_feed()

    def browse_file(self):
        file_path = filedialog.askopenfilename(
            title="Select RSS/XML File",
            filetypes=[("RSS / XML Files", "*.xml *.rss"), ("All Files", "*.*")],
        )
        if file_path:
            self.source_var.set(file_path)

    def add_feed(self):
        source = self.source_var.get().strip()
        if not source:
            messagebox.showwarning("Input Error", "Please enter a valid URL or file path.")
            return

        for item in self.feeds:
            if item.get("source") == source:
                messagebox.showinfo("Duplicate", "This feed is already in the list.")
                return

        paths = self.world_paths()
        self.feeds.append({
            "source": source,
            "added_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        self.save_json(paths["feed"], self.feeds)
        self.source_var.set("")
        self.refresh_feed_list()

    def delete_feed(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("Selection Error", "Please select a feed to delete.")
            return

        paths = self.world_paths()
        for item_id in selected:
            values = self.tree.item(item_id, "values")
            source_to_remove = values[0]
            self.feeds = [f for f in self.feeds if f.get("source") != source_to_remove]

        self.save_json(paths["feed"], self.feeds)
        self.refresh_feed_list()

    def refresh_feed_list(self):
        for row in self.tree.get_children():
            self.tree.delete(row)
        for feed in self.feeds:
            self.tree.insert("", "end", values=(feed.get("source", ""), feed.get("added_at", "")))

    def save_settings(self):
        try:
            max_len = int(self.len_var.get())
            interval = int(self.interval_var.get())
            if max_len < 20 or interval < 1:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid Input", "Please enter valid numbers for settings.")
            return

        paths = self.world_paths()
        self.config["max_message_length"] = max_len
        self.config["scan_interval_minutes"] = interval
        self.save_json(paths["config"], self.config)
        messagebox.showinfo("Saved", "World settings saved successfully.")


if __name__ == "__main__":
    root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
    app = RSSManagerApp(root)
    root.mainloop()
