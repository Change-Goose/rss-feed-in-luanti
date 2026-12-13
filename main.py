import argparse
import json
import os
import re
import sys
import time

from deps import ensure_packages

ensure_packages({
    "feedparser": "feedparser",
})

import feedparser  # noqa: E402

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def parse_args():
    """Parse CLI arguments for the RSS background scanner."""
    parser = argparse.ArgumentParser(description="RSS-Feed_in_Luanti background scanner")
    parser.add_argument(
        "--world",
        default=BASE_DIR,
        help="Path to the active Luanti world folder",
    )
    return parser.parse_args()


def load_json(filepath, default):
    """Load JSON file or initialize it with default data."""
    if not os.path.exists(filepath):
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(default, f, indent=4)
        except OSError:
            pass
        return default
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def save_json(filepath, data):
    """Save JSON data to disk."""
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)


def clean_html(raw_html):
    """Remove HTML tags and collapse whitespace."""
    if not raw_html:
        return ""
    cleanr = re.compile("<.*?>")
    cleantext = re.sub(cleanr, "", raw_html)
    return " ".join(cleantext.split())


def is_process_running(pid):
    """Return True if a process with the given PID is active."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError, OSError):
        return False


def acquire_lock(lock_file):
    """Prevent duplicate scanner processes for the same world."""
    if os.path.exists(lock_file):
        try:
            with open(lock_file, "r", encoding="utf-8") as f:
                old_pid = int(f.read().strip())
            if is_process_running(old_pid):
                print(f"[Info] Scanner already running (PID {old_pid}). Exiting.")
                sys.exit(0)
        except (ValueError, OSError):
            pass

    with open(lock_file, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))


def release_lock(lock_file):
    """Remove lock file on exit."""
    if os.path.exists(lock_file):
        try:
            os.remove(lock_file)
        except OSError:
            pass


def scan_feeds(world_dir):
    """Scan feeds configured for the target world and queue new items."""
    os.makedirs(world_dir, exist_ok=True)

    config_file = os.path.join(world_dir, "rss_config.json")
    feed_file = os.path.join(world_dir, "rss_feed.json")
    queue_file = os.path.join(world_dir, "rss_queue.json")
    history_file = os.path.join(world_dir, "rss_seen_entries.json")

    config = load_json(config_file, {"max_message_length": 200, "scan_interval_minutes": 5})
    feeds = load_json(feed_file, [])
    seen_entries = load_json(history_file, [])
    queue = load_json(queue_file, [])

    max_len = max(20, int(config.get("max_message_length", 200)))
    new_items_found = False

    print(f"[{time.strftime('%H:%M:%S')}] Scanning {len(feeds)} feed(s) in '{world_dir}'...")

    for feed_item in feeds:
        source = feed_item.get("source", "").strip()
        if not source:
            continue

        try:
            parsed = feedparser.parse(source)
            feed_title = parsed.feed.get("title", "Unknown Feed")

            for entry in parsed.entries[:3]:
                entry_id = entry.get("id") or entry.get("link") or entry.get("title")
                if not entry_id or entry_id in seen_entries:
                    continue

                seen_entries.append(entry_id)

                title = entry.get("title", "No Title")
                summary = clean_html(entry.get("summary", entry.get("description", "")))
                full_text = f"{title}: {summary}" if summary else title

                if len(full_text) > max_len:
                    full_text = full_text[: max_len - 3] + "..."

                queue.append({
                    "feed_name": feed_title,
                    "url": source,
                    "content": full_text,
                })
                new_items_found = True
                print(f" -> Queued new item from '{feed_title}'")

        except Exception as exc:
            print(f"[Error] Failed to parse '{source}': {exc}")

    if len(seen_entries) > 1000:
        seen_entries = seen_entries[-1000:]

    if new_items_found:
        save_json(queue_file, queue)
    save_json(history_file, seen_entries)


def main():
    args = parse_args()
    world_dir = os.path.abspath(args.world)
    os.makedirs(world_dir, exist_ok=True)
    lock_file = os.path.join(world_dir, "rss_scanner.lock")

    acquire_lock(lock_file)
    try:
        print(f"=== RSS-Feed_in_Luanti Scanner Started for '{world_dir}' ===")
        while True:
            scan_feeds(world_dir)
            config_file = os.path.join(world_dir, "rss_config.json")
            config = load_json(config_file, {"scan_interval_minutes": 5})
            interval_minutes = max(1, int(config.get("scan_interval_minutes", 5)))
            print(f"Waiting {interval_minutes} minute(s) until next scan...\n")
            time.sleep(interval_minutes * 60)
    finally:
        release_lock(lock_file)


if __name__ == "__main__":
    main()
