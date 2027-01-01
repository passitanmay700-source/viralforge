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
    # Monetization safety (advertiser-friendly): deprioritize graphic/sensitive news topics
    if any(w in t for w in ("killed", "death", "dies", "dead", "war", "attack", "blood", "murder", "shooting", "bomb", "explosion")):
        s -= 6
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
        "Every hour brought a new twist I never saw coming.",
        "Nobody believed me until the evidence appeared.",
        "I had one chance to fix everything, and the clock was ticking.",
        "Just when I thought it was all over, the truth came out.",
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


# "In This Town" format: one visible world rule per episode, kid narrator, twist ending.
# All rules below are original multi-sentence story beats (hook/world/different/conflict/climax/twist).
_TOWN_RULES = [
    ("every time you tell a lie, your shadow grows teeth and bites your heel",
     "The mayor's shadow chewed his shoe in the middle of a speech.",
     "Kids at school kept their shadows tied to chairs with ribbons.",
     "But me? My shadow was the only one that learned to bark back.",
     "Everyone laughed at me until my shadow escaped the ribbon.",
     "I apologized to everyone I lied to, and my shadow shrank back to normal.",
     "In this town, the truth was never far behind you."),
    ("every time you laugh, every flower near you laughs too",
     "The garden keeper had to wear earplugs all spring.",
     "My neighbor's roses giggled so loud the bees got confused.",
     "But me? My laughter made the flowers grow ten feet tall.",
     "Soon the whole street was hidden behind giant laughing roses.",
     "I told one sad joke and freed every flower in town.",
     "In this town, joy spread faster than anyone expected."),
    ("everyone trades their shadow for a pet at sunset",
     "Mrs. Park's shadow was a tiny dog that followed her to the bakery.",
     "My friend's shadow was a parrot that repeated his homework answers.",
     "But me? I traded mine for a dragon the size of a marble.",
     "By morning the dragon had grown bigger than our house.",
     "I taught the dragon to guard the town instead of scaring it.",
     "In this town, your shadow chose you, not the other way around."),
    ("every time you cry, it rains only on you",
     "The bus driver carried an umbrella just for sad passengers like him.",
     "My sister kept a raincoat in her school bag all year.",
     "But me? My tears made puddles that showed tomorrow's weather.",
     "One stormy night my puddle showed a flood coming.",
     "I cried on purpose to warn the whole town before the river rose.",
     "In this town, even sadness could save the day."),
    ("every time you run, the ground turns into a trampoline for one step",
     "Postmen bounced from house to house without touching the ground twice.",
     "My gym teacher timed bouncing laps around the track.",
     "But me? My bounce made every window rattle in the street.",
     "One morning I bounced so high I landed on the school roof.",
     "I used the bounces to reach a kite stuck forty feet up.",
     "In this town, every step was a small adventure."),
    ("everyone hiccups stars when they are scared",
     "The night guard's hiccups lit up the whole harbor.",
     "Babies in town hiccupped tiny stars instead of crying.",
     "But me? My stars spelled words nobody could read.",
     "One dark night my stars spelled the warning just in time.",
     "I hiccupped a sky full of stars to guide the lost boats home.",
     "In this town, being scared lit up the dark."),
    ("whatever you draw on walls comes alive at midnight",
     "The baker's painted cakes smelled delicious every night.",
     "Kids drew extra doors and woke up somewhere new.",
     "But me? I drew a dragon once, and it never left.",
     "My dragon drew friends for the lonely kids of the street.",
     "I drew a door home and stepped through just before midnight.",
     "In this town, every drawing had a life of its own."),
    ("every time you forget something, it appears on someone else's desk",
     "The librarian found umbrellas, keys and one wedding ring on her desk.",
     "My homework kept appearing on the teacher's desk.",
     "But me? Lost things from ten years ago appeared on mine.",
     "One lost thing opened a secret door under the school.",
     "I returned every lost thing it showed me, one by one.",
     "In this town, nothing forgotten was ever truly gone."),
    ("everyone sleeps hanging upside down from the ceiling at night",
     "Dad snored so loud my ceiling lamp swung all night.",
     "My cat learned to sleep upside down faster than anyone.",
     "But me? I was the only kid who woke up on the floor.",
     "One night I discovered the floor held a secret tunnel.",
     "I guided our whole street through the tunnel to safety.",
     "In this town, falling down was never the end."),
    ("every time you whisper a secret, the whole street hears it",
     "Grandmas learned sign language to keep their secrets safe.",
     "The mayor whispered once and the whole square knew by lunch.",
     "But me? My whisper only reached one person — the right one.",
     "That one whisper saved my best friend from a terrible mistake.",
     "I whispered one kind secret and the whole street smiled.",
     "In this town, secrets traveled faster than bicycles."),
    ("every time you hiccup, your hat flies to someone who needs it more",
     "My green hat kept landing on sad kids who needed a friend.",
     "The town mayor owned forty hats and lost them all weekly.",
     "But me? My hat chose a stranger every single time.",
     "One hiccup sent my hat across the river to a stranded boat.",
     "I chased my hat into a journey I will never forget.",
     "In this town, kindness always found its way back."),
    ("everyone swaps bodies with their shadow after every sunset",
     "Teachers became students for one hour every evening.",
     "My shadow did my homework better than I ever did.",
     "But me? My shadow refused to swap back one night.",
     "We took turns running the town until dawn together.",
     "At sunrise my shadow baked me a cake and forgave me.",
     "In this town, we were never just one person."),
    ("everyone has a tiny demon that hides one thing from them every day",
     "The baker's demon hid his rolling pin three mornings straight.",
     "My sister's demon hid her left shoe every single day of winter.",
     "But me? My demon hid my voice the day I had to sing on stage.",
     "Everyone laughed until it hid the mayor's speech notes too.",
     "I sang without a voice, and the hall heard my heart anyway.",
     "In this town, even demons taught you to be brave."),
    ("a small demon sits on your shoulder and repeats your last word",
     "Grandpa's demon repeated the word 'cookies' until midnight.",
     "Teachers in town banned the phrase 'I give up' completely.",
     "But me? My demon repeated 'sorry' until I actually meant it.",
     "One repeated word stopped a fight between two old friends.",
     "I listened to my demon, apologized, and it finally went quiet.",
     "In this town, the smallest voice carried the biggest lesson."),
    ("demons trade you dreams for shiny buttons at midnight",
     "Kids woke up rich in buttons and poor in good dreams.",
     "The mayor traded his best dream for a coat full of buttons.",
     "But me? I refused every trade, so my demon offered a gift instead.",
     "He showed me a dream of the town flooded the next morning.",
     "I warned everyone before the river rose, buttons forgotten.",
     "In this town, the best dreams were the ones you shared."),
    ("once a month every shadow in town grows little horns",
     "Cats in town looked extra serious on horn day.",
     "School photos that month were impossible to take seriously.",
     "But me? My shadow's horns glowed whenever I told the truth.",
     "The glow exposed the one liar who had stolen the festival funds.",
     "Horn day became the town's honesty day, celebrated yearly.",
     "In this town, even horns could point to the truth."),
]
_TOWN_EMOJIS = ["😳", "💔", "🔥", "🎯", "👺", "😱"]


_UNDERDOG = [
    ("He let bullies hit him every day for a year. Then they came for his mama's bakery 🥊", [
        "Every morning at the same corner, three boys waited for him.",
        "Rohan never fought back, because he had promised his mother he would never use his fists for anger.",
        "His mother ran a tiny bakery and every beating still hurt her more than him.",
        "One evening the bullies walked into her bakery and demanded free cakes for a month.",
        "That day Rohan stepped between them and his mother for the first time.",
        "He took every hit standing still, until the whole street surrounded them.",
        "People cheered his name while his mother stitched his torn shirt and cried with pride.",
    ]),
    ("She failed every exam on purpose for a year. Her brother had no idea why 💔", [
        "Anaya was once the top student in her whole school.",
        "Then her scholarship rules changed, and only one child per family could keep it.",
        "Her little brother studied day and night for his chance.",
        "So Anaya answered every exam wrong on purpose, one question at a time.",
        "He won the scholarship and never knew what it cost her.",
        "Years later, his first salary paid for her college fees.",
        "Some sacrifices are invisible until they change a life.",
    ]),
    ("He delivered food in the rain for 300 days to pay for his dad's surgery 🌧️", [
        "Kabir carried hot food through flooded streets on his old bicycle.",
        "Every delivery earned him a few coins toward his father's hospital bill.",
        "His father's operation date kept coming closer and closer.",
        "On the 300th day, the hospital called with good news.",
        "His father walked out of the hospital holding Kabir's hand.",
        "That bicycle still stands outside their home like a medal.",
        "Love rides further than any storm can reach.",
    ]),
    ("They laughed at his dance every day. Then the whole city stopped to watch ✨", [
        "Dev practiced his moves on the same street corner after school.",
        "Older boys mocked his steps and called him names every evening.",
        "He kept dancing because the pavement was his first stage.",
        "One festival day, the city's biggest stage needed one last performer.",
        "Dev danced like the whole street was watching, because it was.",
        "The crowd cheered so loud the judges stood up first.",
        "Every laugh he survived became one step of that dance.",
    ]),
    ("He saved 99 penalties in a row. Then he missed the only one that mattered 🧤", [
        "Irfan guarded the goal for his school like it was his own home.",
        "For a whole season, strikers broke down crying before taking shots at him.",
        "In the final match, one penalty decided the championship.",
        "The ball slipped past his fingertips by an inch.",
        "His teammates walked past him in silence after the match.",
        "Next season he saved the first hundred penalties without blinking.",
        "A keeper is measured by getting up after the one that got away.",
    ]),
    ("The old watchman guarded the school gate for 40 years. One night he could not open his eyes 🔦", [
        "Hari kaka opened the school gate every morning before the sun rose.",
        "Generations of children saluted him as their first teacher of the day.",
        "One winter night, his eyes filled with tears he could not wipe away.",
        "Doctors said a small surgery could fix his sight, but it cost a fortune.",
        "Hundreds of former students returned to the gate with donations in hand.",
        "The surgery worked, and he opened the gate the very next morning.",
        "Some guards become family without ever saying a word.",
    ]),
    ("He fixed broken toys for free for a year. Then a robot dog walked into his shop 🤖", [
        "Arman repaired every broken toy in his street without charging anyone.",
        "Kids brought him dolls with torn arms and cars missing wheels.",
        "One evening a small robot dog limped through his door on three legs.",
        "Its owner was a rich man, but the dog only trusted Arman's hands.",
        "Arman worked all night and the robot dog danced at sunrise.",
        "The rich man bought Arman's tiny shop a brand-new workshop.",
        "Kindness returns wearing the strangest disguises.",
    ]),
    ("Her grandmother sang one old song every night. Then the whole village recorded it 📻", [
        "Every evening Kamla dadi sang the same lullaby by the well.",
        "Children fell asleep listening to her voice under the stars.",
        "One day she stopped singing, saying her voice had grown tired.",
        "The village children hid phones inside baskets near the well.",
        "That night every phone glowed with one voice, singing together.",
        "The recording reached a music teacher in the big city.",
        "Her song now plays on the radio she once only dreamed about.",
    ]),
    ("The shy boy did magic tricks in secret for a year. His school finally saw one ✨", [
        "Yuvraj practiced card tricks alone in his bedroom mirror.",
        "At school he never spoke, afraid of getting every answer wrong.",
        "One day the assembly stage lost its main performer to fever.",
        "With shaking hands, Yuvraj pulled a flower from an empty box.",
        "The whole school stood up before he even took one bow.",
        "His teacher asked him to teach magic club every Friday.",
        "Some voices speak loudest through their hands.",
    ]),
    ("She took the blame for her twin sister's worst mistake. Nobody ever found out 💕", [
        "Tara and Myra did everything together, even their mistakes.",
        "One school morning, Myra broke the principal's trophy by accident.",
        "Tara stepped forward and said it was her, before anyone could ask.",
        "For a whole year Tara cleaned the trophy room every lunch break.",
        "Myra carried the secret like a stone in her pocket.",
        "Years later Myra paid for Tara's college without saying why.",
        "Love keeps accounts that nobody else can read.",
    ]),
    ("He rode a rusty cycle against brand-new racing bikes. The crowd held its breath 🚴", [
        "The annual town race had a prize nobody from their street had won.",
        "Every rider arrived on shining new bikes except little Salim.",
        "His cycle belonged to his grandfather and squeaked at every pedal.",
        "Halfway through the race, Salim's chain slipped off completely.",
        "He fixed it with muddy hands and chased the racers laughing.",
        "He crossed the finish line last, to the loudest cheer of the day.",
        "Some races are won by finishing with your whole heart.",
    ]),
    ("The blind grandfather beat every chess champion in town. With his grandson's eyes 👴", [
        "Chess nights at the tea stall belonged to Maya Ram for thirty years.",
        "After his eyesight faded, he still played by touch and memory.",
        "His grandson Kabir whispered each move into his ear like a secret.",
        "One by one the young champions fell silent at the board.",
        "In the final game the grandfather sacrificed his queen and smiled.",
        "Checkmate arrived while the whole stall held its breath.",
        "The eyes got younger. The mind was still unbeaten.",
    ]),
]


def pick_underdog_topic(seed_offset: int = 0) -> dict:
    """Original emotional underdog story premise (own invented stories, not copies of other videos)."""
    from datetime import date as _date
    n = _date.today().toordinal() + seed_offset * 7
    title, beats = _UNDERDOG[n % len(_UNDERDOG)]
    return {
        "title": title,
        "summary": " ".join(beats),
        "link": "",
        "query": "story",
        "story_premise": "underdog",
        "source_domain": "original story",
    }


def pick_town_topic(seed_offset: int = 0) -> dict:
    """One 'In This Town' / 'In This World' episode, written by script_writer
    (eleven-beat skill structure: rule -> trouble ~35% -> idea ~64% -> turn
    ~74% -> new normal, ~264 words for a 60 s Short). Every third episode
    seed is a World episode. Falls back to the legacy beat lists on error.
    Deterministic rotation by date + seed_offset."""
    from datetime import date as _date
    n = _date.today().toordinal() + seed_offset * 7
    try:
        from script_writer import PREMISES, write_script
        world = "world" if (n // 7) % 3 == 2 else "town"
        pool = PREMISES[world]
        premise = pool[n % len(pool)]
        out = write_script(premise, seconds=60, world=world, seed=seed_offset)
        emoji = _TOWN_EMOJIS[n % len(_TOWN_EMOJIS)]
        return {
            "title": out["title"] + f" {emoji}",
            "summary": out["script"],
            "link": "",
            "query": "town story" if world == "town" else "world story",
            "story_premise": premise["rule"],
            "town": True,
            "world": world == "world",
            "twist_kind": out["twist_kind"],
            "script_check": out["check"],
            "source_domain": "original story",
        }
    except Exception:
        rule, ex1, ex2, diff, conflict, climax, twist = _TOWN_RULES[n % len(_TOWN_RULES)]
        emoji = _TOWN_EMOJIS[n % len(_TOWN_EMOJIS)]
        title = f"In this town, {rule} {emoji}"
        beats = [
            f"In this town, {rule}.",
            ex1,
            ex2,
            diff,
            conflict,
            climax,
            twist,
        ]
        return {
            "title": title,
            "summary": " ".join(beats),
            "link": "",
            "query": "town story",
            "story_premise": rule,
            "town": True,
            "source_domain": "original story",
        }


# Re-export the cinematic Roblox horror story picker so callers can import it from trend_scan too
try:
    from cinematic_stories import pick_cinematic_topic  # noqa: F401
except Exception:
    def pick_cinematic_topic(seed_offset: int = 0, exclude_ids=None) -> dict:
        from cinematic_stories import pick_cinematic_topic as _p
        return _p(seed_offset, exclude_ids)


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
