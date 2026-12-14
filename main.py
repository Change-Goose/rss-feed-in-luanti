import argparse
import html
import json
import os
from pathlib import Path
import re
import sys
import time

from deps import ensure_packages

ensure_packages({
    "feedparser": "feedparser",
})

import feedparser  # noqa: E402

feedparser.USER_AGENT = "RSS-Feed-in-Luanti/1.0 (+https://github.com/Change-Goose/rss-feed-in-luanti)"

BASE_DIR = Path(__file__).resolve().parent


def parse_args():
    """Parse command-line options for the RSS scanner."""
    parser = argparse.ArgumentParser(description="RSS-Feed in Luanti background scanner")
    parser.add_argument(
        "--mod-dir",
        default=str(BASE_DIR),
        help="Mod directory containing config.json, feed.json, and queue.json",
    )
    parser.add_argument(
        "--world",
        default="",
        help="Optional active world path",
    )
    return parser.parse_args()


def discover_world_dirs(mod_dir: Path, active_world: str):
    """Scan existing Luanti/Minetest world folders containing world.mt."""
    worlds = []
    candidates = [
        Path.home() / ".luanti" / "worlds",
        Path.home() / ".minetest" / "worlds",
        mod_dir.parent.parent / "worlds",
    ]
    if sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA", "")
        localappdata = os.environ.get("LOCALAPPDATA", "")
        if appdata:
            candidates.extend([
                Path(appdata) / "Luanti" / "worlds",
                Path(appdata) / "Minetest" / "worlds",
            ])
        if localappdata:
            candidates.extend([
                Path(localappdata) / "Luanti" / "worlds",
                Path(localappdata) / "Minetest" / "worlds",
            ])

    for root in candidates:
        if root.exists() and root.is_dir():
            for child in sorted(root.iterdir()):
                if child.is_dir() and (child / "world.mt").exists():
                    resolved = str(child.resolve())
                    if resolved not in worlds:
                        worlds.append(resolved)

    if active_world:
        resolved_active = str(Path(active_world).resolve())
        if resolved_active not in worlds:
            worlds.append(resolved_active)

    return worlds


def load_json(path: Path, default):
    """Load JSON from mod folder or initialize it with default content."""
    if not path.exists():
        try:
            path.write_text(json.dumps(default, indent=4) + "\n", encoding="utf-8")
        except OSError:
            pass
        return json.loads(json.dumps(default))
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return json.loads(json.dumps(default))


def save_json(path: Path, data):
    """Write JSON data with indentation."""
    path.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")


def clean_text(raw_html):
    """Decode HTML entities, strip tags, and normalize whitespace."""
    if not raw_html:
        return ""
    text = html.unescape(str(raw_html))
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(text.split())


def is_pid_running(pid):
    """Check whether a process ID is currently running."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError, OSError):
        return False


def acquire_lock(lock_path: Path):
    """Prevent duplicate scanner processes in the mod directory."""
    if lock_path.exists():
        try:
            old_pid = int(lock_path.read_text(encoding="utf-8").strip())
            if is_pid_running(old_pid):
                print(f"[Info] Scanner already running (PID {old_pid}). Exiting.")
                sys.exit(0)
        except (ValueError, OSError):
            pass

    lock_path.write_text(str(os.getpid()), encoding="utf-8")


def release_lock(lock_path: Path):
    """Remove lock file on exit."""
    if lock_path.exists():
        try:
            lock_path.unlink()
        except OSError:
            pass


def scan_once(mod_dir: Path, active_world: str):
    """Scan feeds from mod_dir/feed.json and write new items to mod_dir/queue.json."""
    config_path = mod_dir / "config.json"
    feed_path = mod_dir / "feed.json"
    queue_path = mod_dir / "queue.json"
    seen_path = mod_dir / "seen_entries.json"

    config = load_json(config_path, {"max_message_length": 200, "scan_interval_minutes": 1})
    feeds = load_json(feed_path, [])
    seen_entries = load_json(seen_path, [])
    queue = load_json(queue_path, [])

    worlds = discover_world_dirs(mod_dir, active_world)
    target_worlds = worlds if worlds else ([str(Path(active_world).resolve())] if active_world else [""])

    max_len = max(20, int(config.get("max_message_length", 200)))
    queued_count = 0

    print(
        f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] "
        f"Scanning {len(feeds)} feed(s) across {len(worlds)} world(s)..."
    )

    for item in feeds:
        source = (item.get("source") or "").strip()
        if not source:
            continue

        assigned_world = (item.get("world") or "").strip()
        destinations = [assigned_world] if assigned_world else target_worlds

        parsed = feedparser.parse(source)
        if getattr(parsed, "bozo", False) and not getattr(parsed, "entries", None):
            print(f"[Warn] Feed parse error for '{source}': {getattr(parsed, 'bozo_exception', 'unknown')}")
            continue

        feed_title = clean_text(parsed.feed.get("title", "RSS Feed")) or "RSS Feed"

        for entry in parsed.entries[:5]:
            entry_id = str(entry.get("id") or entry.get("link") or entry.get("title") or "").strip()
            if not entry_id or entry_id in seen_entries:
                continue

            seen_entries.append(entry_id)

            title = clean_text(entry.get("title", ""))
            summary = clean_text(entry.get("summary") or entry.get("description") or "")
            if title and summary and summary != title:
                message_text = f"{title}: {summary}"
            else:
                message_text = title or summary or "New feed item"

            if len(message_text) > max_len:
                message_text = message_text[: max_len - 3].rstrip() + "..."

            for dest_world in destinations:
                queue.append({
                    "target_world": dest_world,
                    "feed_name": feed_title,
                    "url": source,
                    "content": message_text,
                })
                queued_count += 1

            print(f" -> Queued entry from '{feed_title}': {message_text[:60]}")

    if len(seen_entries) > 2000:
        seen_entries = seen_entries[-2000:]

    save_json(seen_path, seen_entries)
    if queued_count > 0:
        save_json(queue_path, queue)
        print(f"[{time.strftime('%H:%M:%S')}] Queued {queued_count} message(s) in {queue_path}")


def main():
    args = parse_args()
    mod_dir = Path(args.mod_dir).resolve()
    mod_dir.mkdir(parents=True, exist_ok=True)
    lock_path = mod_dir / "scanner.lock"

    acquire_lock(lock_path)
    try:
        print(f"=== RSS-Feed in Luanti Scanner Started ({mod_dir}) ===")
        while True:
            scan_once(mod_dir, args.world)
            config_path = mod_dir / "config.json"
            config = load_json(config_path, {"scan_interval_minutes": 1})
            interval_minutes = max(1, int(config.get("scan_interval_minutes", 1)))
            time.sleep(interval_minutes * 60)
    finally:
        release_lock(lock_path)


if __name__ == "__main__":
    main()
