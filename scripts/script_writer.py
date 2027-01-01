"""Beat-structured script writer for 'In this town' / 'In this world' shorts.

Adapted from the eleven-beat measured structure of
viewgum/in-this-town-story-skill (CC-BY-4.0): rule -> mechanism -> life ->
me -> plants -> trouble (~35%) -> worse -> idea (~64%) -> turn (~74%) ->
payoff -> new normal. Narration pace ~264 words/minute, median sentence
~7 words. All premises and sentences in this file are original.

Usage: write_script(premise, seconds=60, world="town") -> dict with
title/script/beats/check. CLI: python script_writer.py [--world town|world]
[--seconds 60] [--seed N]
"""
import random
import statistics

BEATS = [
    ("rule", "hook: place + impossible rule"),
    ("mechanism", "how it works + its cost"),
    ("life", "one-picture examples of life under the rule"),
    ("me", "the narrator enters, and the loved one"),
    ("plants", "habit/saying/object planted once, clearly"),
    ("trouble", "rule turns on the loved one; a clock starts (~35%)"),
    ("worse", "each try fails for a reason the rule gives"),
    ("idea", "one plant seen a new way (~64%)"),
    ("turn", "hero uses the rule against itself (~74%)"),
    ("payoff", "the save + one small human moment"),
    ("new_normal", "starts with Now; last line echoes the rule"),
]

TWISTS = {
    "wording_gap": "rule counts one thing; hero does the other thing",
    "backwards": "hero does the forbidden thing because this once it helps",
    "weakness_tool": "what made the hero the odd one out is the only thing that works",
    "keeper_victim": "whoever enforces the rule is trapped by it too",
    "hidden_kindness": "someone bore the rule's cost quietly, for the hero",
    "cheat_shown": "the apparent winner was bending the rule; the plain act beats him",
    "hand_over": "hero ends up holding the thing that ran the town, and runs it kindly",
}


def _sents(text):
    return [s.strip() for s in (text or "").replace("?", ".").split(".") if s.strip()]


def check_script(script, seconds=60):
    """Skill-style checks: pace (words/min), sentence length, beat positions
    are reported by write_script; here pace + median sentence length."""
    words = script.split()
    sents = _sents(script)
    lens = [len(s.split()) for s in sents] or [0]
    wpm = len(words) * 60.0 / max(1, seconds)
    return {
        "words": len(words),
        "target_words": int(seconds * 4.4),
        "words_per_minute": round(wpm),
        "pace_ok": 240 <= wpm <= 290,
        "median_sentence_words": statistics.median(lens),
        "sentence_ok": 5 <= statistics.median(lens) <= 9,
    }


def write_script(premise, seconds=48, world="town", seed=0):
    """Render one premise dict into an 11-beat narration script.

    Premise keys: rule, mechanism, examples[list], me, loved, plants[list],
    trouble, tries[list], idea, turn, payoff, final, final_last, twist_kind.
    """
    r = random.Random(seed * 31 + hash(premise.get("rule", "")) % 997)
    ex = list(premise.get("examples", []))
    plants = list(premise.get("plants", []))
    tries = list(premise.get("tries", []))

    # Beat word allocation tuned to the measured shares (trouble ~35%,
    # idea ~64%, turn ~74%): short life/me/plants before the trouble,
    # counted-out tries in 'worse' carry the middle of the runtime.
    _try_labels = ["Try one failed. ", "Try two failed faster. ", "Try three nearly worked. "]
    _worse = " ".join(
        _try_labels[i] + t for i, t in enumerate(tries[:3])) if tries else premise.get("worse", "")
    if tries:
        _worse += " It only got worse from there."
    _payoff_tail = r.choice([
        "Everyone watched in total silence.",
        "Somebody started clapping slowly.",
        "The whole street went quiet.",
        "Nobody said a word for a moment.",
    ])
    _final = premise.get("final", "").rstrip(".")
    beat_texts = [
        f"In this {world}, {premise['rule']}.",
        premise.get("mechanism") or (ex.pop(0) if ex else "There was no way around it."),
        " ".join(ex[:2]),
        premise.get("me") or f"I was the odd one out. {premise.get('loved', 'My mom')} knew it first.",
        " ".join(plants[:2]),
        "Until one afternoon. " + premise.get("trouble", ""),
        _worse,
        "That's when I realized. " + premise.get("idea", ""),
        premise.get("turn", ""),
        (premise.get("payoff", "") + " " + _payoff_tail).strip(),
        f"Now, {_final}. " + premise.get("final_last", ""),
    ]

    beats, pos = [], 0
    total_words = sum(len(t.split()) for t in beat_texts if t) or 1
    for (name, _desc), text in zip(BEATS, beat_texts):
        n = len(text.split())
        beats.append({
            "name": name, "text": text,
            "start_share": round(pos / total_words, 3),
            "end_share": round((pos + n) / total_words, 3),
        })
        pos += n
    script = " ".join(t for t in beat_texts if t).replace("  ", " ").strip()
    share = {b["name"]: b["start_share"] for b in beats}
    chk = check_script(script, seconds)
    chk.update({
        "trouble_share": share.get("trouble"),
        "idea_share": share.get("idea"),
        "turn_share": share.get("turn"),
        "trouble_ok": 0.28 <= (share.get("trouble") or 0) <= 0.42,
        "idea_ok": 0.57 <= (share.get("idea") or 0) <= 0.71,
        "turn_ok": 0.66 <= (share.get("turn") or 0) <= 0.82,
    })
    return {
        "title": f"In this {world}, {premise['rule']}",
        "script": script,
        "beats": beats,
        "check": chk,
        "twist_kind": premise.get("twist_kind", "wording_gap"),
        "world": world,
    }


# ---- original structured premises (town + world pools) ----
PREMISES = {
    "town": [
        {
            "rule": "every mirror shows you ten minutes in the future",
            "mechanism": "You never see yourself. You only see what is coming. Nobody could lie to a mirror.",
            "examples": [
                "The barber checked mirrors before every haircut.",
                "Brides studied mirrors instead of makeup artists.",
                "Thieves hated the town. Every mirror betrayed them.",
                "Kids raced mirrors just to watch themselves win.",
            ],
            "me": "I was the only one who hated mirrors. My mom used one every morning anyway.",
            "loved": "my mom",
            "plants": [
                "Mom kept a small mirror by the front door.",
                "She always said, tomorrow starts early here.",
                "My own mirror stayed face-down for a year.",
            ],
            "trouble": "The mirror showed mom falling on our stairs. Ten minutes was all we had.",
            "tries": [
                "I moved every rug in the hallway. The fall stayed.",
                "I hid the mirror under a blanket. I still saw it clearly.",
                "I stood on the stairs myself. Mom pushed me aside gently.",
            ],
            "idea": "The mirror never showed why she fell. It only showed when.",
            "turn": "I used my ten minutes to be waiting at the bottom of those stairs.",
            "payoff": "She landed in my arms, laughing hard. Then we both cried a little.",
            "final": "our hallway mirror watches the door every morning",
            "final_last": "Tomorrow starts early here.",
            "twist_kind": "weakness_tool",
        },
        {
            "rule": "the streetlights turn blue whenever somebody nearby tells the truth",
            "mechanism": "Blue means honest. Yellow means careful. White means nobody is speaking.",
            "examples": [
                "Couples walked slower under blue lights.",
                "Grandpas told their best stories after midnight.",
                "Shopkeepers dimmed lamps to dodge hard questions.",
                "Kids played truth games until the whole street glowed.",
            ],
            "me": "I lied so much the lights never changed for me. My little sister noticed everything.",
            "loved": "my little sister",
            "plants": [
                "Sister kept a blue ribbon on her bike handle.",
                "She said blue only visits brave people.",
                "Our street stayed yellow in my memory.",
            ],
            "trouble": "Sister vanished one evening as every light turned blue. The whole street pointed true north.",
            "tries": [
                "I asked questions nobody would answer honestly. The lights stayed yellow.",
                "I followed the bluest street. It only led in circles.",
                "I told one true thing out loud. Nothing changed at all.",
            ],
            "idea": "The lights never pointed at her. They pointed at whoever knew where she was.",
            "turn": "I stood under the brightest lamp and said the truest thing I knew.",
            "payoff": "The light went deep blue. Behind me, sister stepped out laughing.",
            "final": "our whole street glows blue most evenings now",
            "final_last": "Blue only visits brave people.",
            "twist_kind": "hidden_kindness",
        },
    ],
    "world": [
        {
            "rule": "every phone battery lasts forever, but only while its owner stays completely calm",
            "mechanism": "Anger drains it in seconds. Panic kills it instantly. Calm people never charge anything.",
            "examples": [
                "Surgeons kept full batteries through every operation.",
                "Pilots stayed famous for never shouting.",
                "Gamers rage-quit and lost everything at once.",
                "Old monks livestreamed sunsets for sixty years.",
            ],
            "me": "My battery died whenever I got two texts. My dad worked in an emergency room.",
            "loved": "my dad",
            "plants": [
                "Dad kept his phone face-up, always.",
                "He said calm is a kind of charger.",
                "My phone died three times before breakfast.",
            ],
            "trouble": "Dad's hospital called during a blackout. His battery was almost empty from worry.",
            "tries": [
                "I called everyone I knew. My battery died in seconds.",
                "I drove to the hospital myself. Every red light tested me.",
                "I read his old texts slowly. My hands kept shaking.",
            ],
            "idea": "His battery was never about the phone. It lasted exactly as long as he believed help was coming.",
            "turn": "I sent one calm message instead of fifty panicked ones.",
            "payoff": "His phone lit up at the hospital door. He just smiled at me.",
            "final": "I charge my phone by breathing before I dial",
            "final_last": "Calm is a kind of charger.",
            "twist_kind": "wording_gap",
        },
        {
            "rule": "gravity flips for exactly one second whenever a stranger says your name",
            "mechanism": "One second up, one second down. Objects learn nothing. People learn everything fast.",
            "examples": [
                "Waiters never shouted names across cafes.",
                "Teachers took attendance in whispers.",
                "Bakers dropped exactly one tray per morning.",
                "Babies heard their names only in soft rooms.",
            ],
            "me": "Strangers said my name all day at school. My grandpa heard his name only once a year.",
            "loved": "my grandpa",
            "plants": [
                "Grandpa kept his name written inside his hat.",
                "He said a name spoken with love still counts.",
                "I practiced saying it quietly every night.",
            ],
            "trouble": "Grandpa floated helplessly above his garden as strangers shouted his name for help.",
            "tries": [
                "I grabbed his coat. We both floated higher.",
                "I threw ropes from the fence. Gravity kept betraying us.",
                "I shouted stop at everyone. My own voice betrayed him too.",
            ],
            "idea": "Gravity never flipped for people who said his name with love. It only counted careless voices.",
            "turn": "I whispered his name once, the way he taught me.",
            "payoff": "He settled into his garden chair, grinning. His name rested there with him.",
            "final": "his hat still carries his name in soft pencil",
            "final_last": "A name spoken with love still counts.",
            "twist_kind": "backwards",
        },
    ],
}


def pick_premise(world="town", seed=0):
    pool = PREMISES.get(world, PREMISES["town"])
    return pool[seed % len(pool)]


if __name__ == "__main__":
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--world", default="town", choices=["town", "world"])
    ap.add_argument("--seconds", type=int, default=48)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    out = write_script(pick_premise(a.world, a.seed), seconds=a.seconds, world=a.world, seed=a.seed)
    print(out["title"])
    print()
    print(out["script"])
    print()
    print(json.dumps(out["check"], indent=2))
