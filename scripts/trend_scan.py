"""Scan world news (Google News RSS, free, no key) and pick one fresh topic.

Writes output/topic.json and remembers used topics in output/seen.json so the
same headline is not made twice. No copyrighted video is downloaded here -
only public headline metadata + a link used for source citation.
"""
import hashlib
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from urllib.parse import quote_plus, urlparse

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output"
UA = {"User-Agent": "Mozilla/5.0 (ViralForge; +https://news.google.com/rss)"}


def strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", " ", text or "").strip()


# Direct publisher RSS feeds have real summaries (better than Google News search snippets).
DIRECT_FEEDS = [  # (url, label) — entertainment channel positioning
    ("https://feeds.bbci.com/news/entertainment_and_arts/rss.xml", "entertainment"),
    ("https://feeds.npr.org/1001/rss.xml", "entertainment"),
    ("https://www.aljazeera.com/xml/rss/all.xml", "world news"),
]


def fetch_url(url: str, label: str) -> list[dict]:
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    root = ET.fromstring(r.content[:2_000_000])  # cap feed size
    items = []
    for it in root.iter("item"):
        title = strip_html(it.findtext("title", ""))
        link = (it.findtext("link", "") or "").strip()
        summary = strip_html(it.findtext("description", ""))
        if title and link:
            items.append({"title": title, "link": link, "summary": summary, "query": label})
    return items


def load_seen() -> list[str]:
    p = OUT / "seen.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def save_seen(seen: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "seen.json").write_text(json.dumps(seen[-500:], indent=2), encoding="utf-8")


def topic_hash(title: str) -> str:
    return hashlib.sha256(title.lower().strip().encode()).hexdigest()[:16]


_POOL_CACHE: dict = {"at": 0.0, "candidates": [], "errors": []}


def viral_score(c: dict) -> int:
    """Click/share potential: numbers, records, questions, surprising events."""
    t = c["title"].lower()
    s = 0
    if len(c.get("summary", "")) > len(c["title"]) * 1.3 + 40:
        s += 2
    s += sum(1 for w in ("viral", "record", "surprise", "shocking", "million", "billion",
                         "breakthrough", "secret", "first time", "wins", "dies",
                         "arrested", "marries") if w in t)
    if any(ch.isdigit() for ch in t):
        s += 1
    if "?" in c["title"]:
        s += 1
    if 30 <= len(c["title"]) <= 95:
        s += 1
    return s


def _scored_pool():
    # Default: ENTERTAINMENT channel — all good viral genres, entertainment-first
    default_queries = ("viral entertainment videos,bollywood entertainment news,funny viral moments,"
                       "comedy viral videos,celebrity entertainment news,viral music dance videos,"
                       "movie trailer film news,web series trending shows,animated series film news,"
                       "fantasy adventure story series,sports highlights cricket football,"
                       "gaming esports highlights,viral food street food,animal videos viral,"
                       "motivational stories,amazing facts today,space discovery science news,HardToonz,"
                       "trending entertainment stories")
    queries = [q.strip() for q in (os.getenv("NEWS_QUERIES") or default_queries).split(",") if q.strip()]
    seen = set(load_seen())
    # Cache fetched candidates for 10 min within a run (many picks per run would
    # otherwise re-fetch every feed each time); seen-filtering still applies per pick.
    cache = _POOL_CACHE
    if cache["candidates"] and time.time() - cache["at"] < 600:
        candidates, errors = cache["candidates"], cache["errors"]
    else:
        candidates = []
        errors = []
        for q in queries:
            try:
                url = ("https://news.google.com/rss/search?q=" + quote_plus(q)
                       + "&hl=en-US&gl=US&ceid=US:en")
                candidates.extend(fetch_url(url, q))
            except Exception as e:  # keep going if one feed fails
                errors.append(f"{q}: {e}")
        for url, label in DIRECT_FEEDS:
            try:
                candidates.extend(fetch_url(url, label))
            except Exception as e:
                errors.append(f"{url}: {e}")
        _POOL_CACHE["at"] = time.time()
        _POOL_CACHE["candidates"] = candidates
        _POOL_CACHE["errors"] = errors
    fresh = [c for c in candidates if topic_hash(c["title"]) not in seen]
    if not fresh:
        raise RuntimeError(f"No fresh topics found. Feed errors: {errors}")
    # Prefer topics with a substantive summary (direct RSS feeds) so template
    # scripts are not just the headline repeated; fall back to any fresh topic.
    rich = [c for c in fresh if len(c.get("summary", "")) > len(c["title"]) * 1.3 + 40]
    # Entertainment channel: prefer entertainment-labelled topics first, then
    # direct publisher links (article page fetchable -> full-length scripts)
    # over Google News redirect links (headline-only, thin scripts).
    _ent_hints = ("entertainment", "funny", "comedy", "bollywood", "celebrity", "sports", "dance", "music", "animal", "motivational", "facts", "hardtoonz", "gaming", "movie", "film", "series", "food")
    ent_pool = [c for c in fresh if any(h in (c.get("query") or "").lower() for h in _ent_hints)]
    direct = [c for c in fresh if "google" not in urlparse(c["link"]).netloc]
    pool = ent_pool or direct or rich or fresh
    pool.sort(key=viral_score, reverse=True)
    for c in pool:
        c["viral_score"] = viral_score(c)
    return pool, seen, errors, len(fresh)


def _finalize(topic: dict, seen: set, errors: list, fresh_count: int) -> dict:
    topic["picked_from"] = fresh_count
    topic["feed_errors"] = errors
    topic["source_domain"] = urlparse(topic["link"]).netloc
    seen.add(topic_hash(topic["title"]))
    OUT.mkdir(parents=True, exist_ok=True)
    save_seen(list(seen))
    return topic


_STORY_CHARS = ["mafia dad", "bodyguard", "girlfriend", "best friend", "evil stepdad",
                "secret admirer", "school bully", "billionaire boss", "robot twin",
                "time traveler grandpa", "alien neighbor", "haunted school principal", "game master"]
_STORY_EVENTS = ["sold me for $10 million", "locked me in his basement", "chased me through the city at midnight",
                 "hid a secret camera in my room", "traded me to a rival gang", "set a trap for me at school",
                 "stole my winning lottery ticket", "sent me to a dangerous island",
                 "swapped my homework with a dragon egg", "locked me inside a haunted mansion",
                 "sent me to Mars without a return ticket", "hid my exam answers under the floorboard",
                 "challenged me to a duel at midnight", "trapped me inside a video game"]
# Exact combos resembling known third-party titles are never generated (originality guard)
_STORY_FORBIDDEN = {
    ("bodyguard", "sold me for $10 million"),
    ("girlfriend", "sold me for $10 million"),
    ("mafia dad", "sold me for $10 million"),
}
_STORY_TWISTS = ["but I had already swapped places with him", "turns out I was the heir all along",
                 "what I found in that room changed everything", "and the real villain was someone else entirely"]
_STORY_EMOJIS = ["💔", "😳", "👺", "🎯", "🔥", "😱"]


def pick_story_topic(seed_offset: int = 0) -> dict:
    """Original first-person dramatic story premise (KaiPlotArmor-style format, invented here —
    not copied from any existing video). Deterministic rotation by date + seed_offset."""
    from datetime import date as _date
    n = _date.today().toordinal() + seed_offset * 7
    char = _STORY_CHARS[n % len(_STORY_CHARS)]
    event = _STORY_EVENTS[(n // len(_STORY_CHARS)) % len(_STORY_EVENTS)]
    while (char, event) in _STORY_FORBIDDEN:  # rotate event until combo is distinct
        event = _STORY_EVENTS[(_STORY_EVENTS.index(event) + 1) % len(_STORY_EVENTS)]
    twist = _STORY_TWISTS[(n // (len(_STORY_CHARS) * len(_STORY_EVENTS))) % len(_STORY_TWISTS)]
    emoji = _STORY_EMOJIS[n % len(_STORY_EMOJIS)]
    title = f"My {char} {event} {emoji}"
    beats = [
        f"I never thought my {char} would do this to me.",
        "It started on a normal evening, like any other day.",
        f"Then I discovered my {char} {event}.",
        "Every door was locked, and every phone was dead.",
        "I had to escape before it was too late.",
        "What I found next changed everything.",
        f"In the end, {twist}.",
    ]
    return {
        "title": title,
        "summary": " ".join(beats),
        "link": "",
        "query": "story",
        "story_premise": event,
        "source_domain": "original story",
    }


def pick_topic(seed_offset: int = 0) -> dict:
    """One viral topic for a Short (daily rotation among the top 10 scorers).

    seed_offset shifts the daily rotation so parallel matrix jobs pick
    different topics. If output/topic_override.json exists (a list or single
    dict), its first entry is used as the topic — for manual topics like a
    specific niche (e.g. HardToonz) that the free feeds don't surface.
    """
    ov = OUT / "topic_override.json"
    if not ov.exists() and (ROOT / "topic_override.json").exists():
        ov = ROOT / "topic_override.json"  # cloud: override committed at repo root (output/ is transient)
    if ov.exists():
        try:
            data = json.loads(ov.read_text(encoding="utf-8"))
            item = data[0] if isinstance(data, list) else data
            if isinstance(item, dict) and item.get("title"):
                item.setdefault("query", "manual")
                item.setdefault("source_domain", urlparse(item.get("link", "news")).netloc)
                return item
        except Exception:
            pass
    pool, seen, errors, fresh_count = _scored_pool()
    top = pool[:10]
    seed = int(hashlib.sha256(date.today().isoformat().encode()).hexdigest(), 16) + seed_offset * 9973
    topic = _finalize(top[seed % len(top)], seen, errors, fresh_count)
    (OUT / "topic.json").write_text(json.dumps(topic, indent=2, ensure_ascii=False), encoding="utf-8")
    return topic


def pick_topics(count: int = 5, seed_offset: int = 0) -> list[dict]:
    """Top-N viral topics for a long-form roundup video.

    seed_offset rotates the pool slice so parallel matrix jobs get different topics.
    """
    pool, seen, errors, fresh_count = _scored_pool()
    if seed_offset and pool:
        k = (seed_offset * count) % len(pool)
        pool = pool[k:] + pool[:k]
    topics = [_finalize(t, seen, errors, fresh_count) for t in pool[:count]]
    (OUT / "topics.json").write_text(json.dumps(topics, indent=2, ensure_ascii=False), encoding="utf-8")
    return topics


if __name__ == "__main__":
    t = pick_topic()
    print(json.dumps(t, indent=2, ensure_ascii=False))
    sys.exit(0)
