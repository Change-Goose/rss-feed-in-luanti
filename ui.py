from deps import ensure_packages

ensure_packages({
    "feedparser": "feedparser",
    "tkinterdnd2": "tkinterdnd2",
})

from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except ImportError:
    HAS_DND = False

APP_TITLE = "RSS-Feed in Luanti"
BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
FEEDS_DIR = BASE_DIR / "Feeds"


def make_feed_filename(source: str) -> str:
    """Create the exact same readable .txt filename used by main.py and init.lua."""
    cleaned = re.sub(r"^https?://", "", source.strip(), flags=re.IGNORECASE)
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", cleaned).strip("_")
    if not slug:
        slug = "feed"
    if slug.endswith(".txt"):
        return slug
    return f"{slug}.txt"


def find_worlds():
    """Find Luanti/Minetest world folders containing world.mt."""
    home = Path.home()
    bases = [home / ".luanti", home / ".minetest"]
    if sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA", "")
        localappdata = os.environ.get("LOCALAPPDATA", "")
        if appdata:
            bases.extend([Path(appdata) / "Luanti", Path(appdata) / "Minetest"])
        if localappdata:
            bases.extend([Path(localappdata) / "Luanti", Path(localappdata) / "Minetest"])

    worlds = []
    for base in bases:
        w_root = base / "worlds"
        if w_root.exists():
            for child in sorted(w_root.iterdir()):
                if child.is_dir() and (child / "world.mt").exists():
                    resolved = str(child.resolve())
                    if resolved not in worlds:
                        worlds.append(resolved)
    return worlds


class RSSFeedUI:
    def __init__(self, root, worlds):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("760x620")
        self.root.resizable(False, False)

        FEEDS_DIR.mkdir(parents=True, exist_ok=True)
        self.worlds = worlds
        self.config = self.load_json(
            CONFIG_PATH,
            {"max_message_length": 200, "scan_interval_minutes": 1, "feeds": []},
        )
        self.build_ui()
        self.refresh_feeds_tree()
        self.load_world_subscriptions()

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

    def world_sub_path(self) -> Path:
        w = Path(self.world_var.get().strip())
        w.mkdir(parents=True, exist_ok=True)
        return w / "rss_subscribed_feeds.json"

    def build_ui(self):
        add_frame = ttk.LabelFrame(self.root, text="General RSS Feeds (Mod config.json)", padding=10)
        add_frame.pack(fill="x", padx=10, pady=(8, 4))

        row = ttk.Frame(add_frame)
        row.pack(fill="x")

        self.source_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.source_var, width=56).pack(side="left", padx=(0, 5), fill="x", expand=True)
        ttk.Button(row, text="File...", command=self.browse_file).pack(side="left", padx=2)
        ttk.Button(row, text="Add Feed", command=self.add_feed).pack(side="left", padx=(2, 0))

        dnd_text = (
            "Drag and drop RSS/XML file here"
            if HAS_DND
            else "Drag & drop library not installed; use File... or enter URL/path"
        )
        drop_box = tk.Label(add_frame, text=dnd_text, bg="#e8eef5", fg="#222222", relief="groove", height=2)
        drop_box.pack(fill="x", pady=(8, 0))

        if HAS_DND:
            drop_box.drop_target_register(DND_FILES)
            drop_box.dnd_bind("<<Drop>>", self.on_drop)

        list_frame = ttk.LabelFrame(self.root, text="Available RSS Feeds", padding=10)
        list_frame.pack(fill="both", expand=True, padx=10, pady=4)

        self.tree = ttk.Treeview(list_frame, columns=("source", "added_at"), show="headings", height=7)
        self.tree.heading("source", text="Feed URL / File Path")
        self.tree.heading("added_at", text="Added At")
        self.tree.column("source", width=520)
        self.tree.column("added_at", width=170, anchor="center")
        self.tree.pack(side="left", fill="both", expand=True)

        sb = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscroll=sb.set)
        sb.pack(side="right", fill="y")

        action_row = ttk.Frame(self.root)
        action_row.pack(fill="x", padx=10, pady=(0, 6))
        ttk.Button(action_row, text="Subscribe Selected to World", command=self.subscribe_selected).pack(side="left")
        ttk.Button(action_row, text="Delete Selected Feed", command=self.delete_feed).pack(side="right")

        world_frame = ttk.LabelFrame(self.root, text="World Feed Subscription List", padding=10)
        world_frame.pack(fill="x", padx=10, pady=4)

        w_top = ttk.Frame(world_frame)
        w_top.pack(fill="x")

        self.world_var = tk.StringVar(value=self.worlds[0] if self.worlds else str(BASE_DIR))
        self.combo_world = ttk.Combobox(w_top, textvariable=self.world_var, values=self.worlds, width=58)
        self.combo_world.pack(side="left", padx=(0, 5), fill="x", expand=True)
        self.combo_world.bind("<<ComboboxSelected>>", lambda _e: self.load_world_subscriptions())

        ttk.Button(w_top, text="Browse World...", command=self.browse_world).pack(side="left", padx=2)
        ttk.Button(w_top, text="Unsubscribe Selected", command=self.unsubscribe_selected).pack(side="left", padx=(2, 0))

        self.sub_listbox = tk.Listbox(world_frame, height=4)
        self.sub_listbox.pack(fill="x", pady=(6, 0))

        cfg_frame = ttk.LabelFrame(self.root, text="Scanner Settings (config.json)", padding=10)
        cfg_frame.pack(fill="x", padx=10, pady=(4, 10))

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

        ttk.Button(cfg_frame, text="Save Settings", command=self.save_settings).grid(row=0, column=4, padx=(15, 5))

    def browse_file(self):
        path = filedialog.askopenfilename(
            title="Select RSS/XML File",
            filetypes=[("RSS / XML", "*.xml *.rss"), ("All files", "*.*")],
        )
        if path:
            self.source_var.set(path)

    def browse_world(self):
        folder = filedialog.askdirectory(title="Select Luanti World Directory")
        if folder:
            self.world_var.set(str(Path(folder).resolve()))
            self.load_world_subscriptions()

    def on_drop(self, event):
        self.source_var.set(event.data.strip("{}"))
        self.add_feed()

    def add_feed(self):
        source = self.source_var.get().strip()
        if not source:
            messagebox.showwarning("Missing Input", "Enter a URL or file path.")
            return

        feeds = self.config.setdefault("feeds", [])
        if any(f.get("source") == source for f in feeds if isinstance(f, dict)):
            messagebox.showinfo("Duplicate", "This feed is already in config.json.")
            return

        feeds.append({
            "source": source,
            "added_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        (FEEDS_DIR / make_feed_filename(source)).touch(exist_ok=True)
        self.save_json(CONFIG_PATH, self.config)
        self.source_var.set("")
        self.refresh_feeds_tree()

    def delete_feed(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("No Selection", "Select a feed to delete.")
            return

        feeds = self.config.get("feeds", [])
        for item_id in selected:
            src = self.tree.item(item_id, "values")[0]
            feeds = [f for f in feeds if f.get("source") != src]
            txt_file = FEEDS_DIR / make_feed_filename(src)
            if txt_file.exists():
                try:
                    txt_file.unlink()
                except OSError:
                    pass

        self.config["feeds"] = feeds
        self.save_json(CONFIG_PATH, self.config)
        self.refresh_feeds_tree()

    def refresh_feeds_tree(self):
        for row in self.tree.get_children():
            self.tree.delete(row)
        for item in self.config.get("feeds", []):
            if isinstance(item, dict):
                self.tree.insert("", "end", values=(item.get("source", ""), item.get("added_at", "")))

    def load_world_subscriptions(self):
        subs = self.load_json(self.world_sub_path(), {})
        if not isinstance(subs, list):
            subs = []
        self.sub_listbox.delete(0, tk.END)
        for s in subs:
            if isinstance(s, str):
                self.sub_listbox.insert(tk.END, s)

    def subscribe_selected(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("No Selection", "Select a feed above to subscribe.")
            return

        sub_path = self.world_sub_path()
        subs = self.load_json(sub_path, [])
        if not isinstance(subs, list):
            subs = []
        for item_id in selected:
            src = self.tree.item(item_id, "values")[0]
            if src not in subs:
                subs.append(src)

        self.save_json(sub_path, subs)
        self.load_world_subscriptions()

    def unsubscribe_selected(self):
        idxs = list(self.sub_listbox.curselection())
        if not idxs:
            messagebox.showwarning("No Selection", "Select a subscribed feed in the world list.")
            return

        sub_path = self.world_sub_path()
        subs = self.load_json(sub_path, [])
        if not isinstance(subs, list):
            subs = []
        to_remove = {self.sub_listbox.get(i) for i in idxs}
        subs = [s for s in subs if s not in to_remove]
        self.save_json(sub_path, subs)
        self.load_world_subscriptions()

    def save_settings(self):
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
    worlds = find_worlds()
    root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
    RSSFeedUI(root, worlds)
    root.mainloop()


if __name__ == "__main__":
    main()
