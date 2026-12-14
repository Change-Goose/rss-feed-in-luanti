import argparse
import hashlib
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
    """Parse CLI arguments for the RSS background worker."""
    parser = argparse.ArgumentParser(description="RSS-Feed in Luanti plain-text RSS worker")
    parser.add_argument(
        "--mod-dir",
        default=str(BASE_DIR),
        help="Path to the rss_feed_in_luanti mod folder",
    )
    return parser.parse_args()


def feed_key(source: str) -> str:
    """Create a deterministic safe filename key for a feed source."""
    return hashlib.sha1(source.strip().encode("utf-8")).hexdigest()[:16]


def to_plain_text(raw_value: str) -> str:
    """Convert HTML or markdown-like text into clean plain text without JS or tags."""
    if not raw_value:
        return ""
    text = str(raw_value)
    # Remove script/style blocks completely
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    # Remove HTML tags
    text = re.sub(r"<[^>]+>", " ", text)
    # Decode HTML entities
    text = html.unescape(text)
    # Strip basic markdown formatting symbols (*, _, `, #, [, ])
    text = re.sub(r"[*_`#\[\]]+", " ", text)
    # Strip control characters and normalize whitespace
    text = re.sub(r"[\r\n\t]+", " ", text)
    return " ".join(text.split())


def load_config(config_path: Path) -> dict:
    """Load Python-only config.json."""
    default = {
        "max_message_length": 200,
        "scan_interval_minutes": 1,
        "feeds": [],
    }
    if not config_path.exists():
        config_path.write_text(json.dumps(default, indent=4) + "\n", encoding="utf-8")
        return default
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "max_message_length": int(data.get("max_message_length", 200)),
                "scan_interval_minutes": int(data.get("scan_interval_minutes", 1)),
                "feeds": data.get("feeds") if isinstance(data.get("feeds"), list) else [],
            }
    except (json.JSONDecodeError, OSError, ValueError):
        pass
    return default


def load_seen(seen_path: Path) -> list:
    """Load already processed entry IDs."""
    if not seen_path.exists():
        return []
    try:
        data = json.loads(seen_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_seen(seen_path: Path, seen: list):
    """Persist processed entry IDs."""
    seen_path.write_text(json.dumps(seen[-3000:], indent=2) + "\n", encoding="utf-8")


def append_plain_message(txt_path: Path, feed_title: str, source_url: str, message_body: str):
    """Append a single plain-text message block to Feeds/<key>.txt."""
    # Single-line record format so Lua can parse each message cleanly
    safe_title = to_plain_text(feed_title) or "RSS Feed"
    safe_url = to_plain_text(source_url)
    safe_body = to_plain_text(message_body)
    line = f"[{safe_title}] ({safe_url}) :: {safe_body}\n"
    with open(txt_path, "a", encoding="utf-8") as f:
        f.write(line)


def is_pid_running(pid: int) -> bool:
    """Return True if a process with PID is currently alive."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError, OSError):
        return False


def acquire_lock(lock_path: Path):
    """Prevent multiple scanner instances from running simultaneously."""
    if lock_path.exists():
        try:
            old_pid = int(lock_path.read_text(encoding="utf-8").strip())
            if is_pid_running(old_pid):
                print(f"[Info] Scanner already running (PID {old_pid}).")
                sys.exit(0)
        except (ValueError, OSError):
            pass
    lock_path.write_text(str(os.getpid()), encoding="utf-8")


def release_lock(lock_path: Path):
    """Remove PID lock on clean exit."""
    if lock_path.exists():
        try:
            lock_path.unlink()
        except OSError:
            pass


def scan_once(mod_dir: Path):
    """Scan all general feeds from config.json and write plain text messages to Feeds/<key>.txt."""
    feeds_dir = mod_dir / "Feeds"
    feeds_dir.mkdir(parents=True, exist_ok=True)
    config_path = mod_dir / "config.json"
    seen_path = mod_dir / "seen_entries.json"

    cfg = load_config(config_path)
    seen = load_seen(seen_path)
    max_len = max(20, cfg["max_message_length"])

    for feed_entry in cfg["feeds"]:
        if isinstance(feed_entry, str):
            source = feed_entry.strip()
        elif isinstance(feed_entry, dict):
            source = (feed_entry.get("source") or "").strip()
        else:
            continue

        if not source:
            continue

        key = feed_key(source)
        txt_path = feeds_dir / f"{key}.txt"
        txt_path.touch(exist_ok=True)

        parsed = feedparser.parse(source)
        feed_title = to_plain_text(parsed.feed.get("title", "RSS Feed")) or "RSS Feed"

        for entry in getattr(parsed, "entries", [])[:5]:
            entry_id = str(entry.get("id") or entry.get("link") or entry.get("title") or "").strip()
            if not entry_id or entry_id in seen:
                continue

            seen.append(entry_id)

            title = to_plain_text(entry.get("title", ""))
            summary = to_plain_text(entry.get("summary") or entry.get("description") or "")
            if title and summary and summary != title:
                body = f"{title}: {summary}"
            else:
                body = title or summary or "New feed item"

            if len(body) > max_len:
                body = body[: max_len - 3].rstrip() + "..."

            append_plain_message(txt_path, feed_title, source, body)

    save_seen(seen_path, seen)


def main():
    args = parse_args()
    mod_dir = Path(args.mod_dir).resolve()
    mod_dir.mkdir(parents=True, exist_ok=True)
    lock_path = mod_dir / "scanner.lock"

    acquire_lock(lock_path)
    try:
        while True:
            scan_once(mod_dir)
            cfg = load_config(mod_dir / "config.json")
            interval = max(1, cfg["scan_interval_minutes"])
            time.sleep(interval * 60)
    finally:
        release_lock(lock_path)


if __name__ == "__main__":
    main()
