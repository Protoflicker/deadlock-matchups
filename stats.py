# Win rates from deadlock-api.com, packed into the mod for when the live page can't be reached.
# docs/live-2.html has the same math in JS, change both.
# Everything is log odds, 0.04 is about one percent near 50%.
import calendar
import gzip
import hashlib
import html
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

API = "https://api.deadlock-api.com/"
DAY = 86400
DAYS = 30
LANE_SECONDS = 540
RANKS = "Initiate Seeker Acolyte Sentinel Mystic Ritualist Emissary Oracle Phantom Ascendant Eternus".split()

# how much a hero's win rate moves per day, and after a patch that names it or doesn't
DRIFT, DAY_NOISE, NAMED, OTHERS = 0.015, 0.01, 0.08, 0.03
PULL = 12000  # matches of all ranks mixed into the win rate of one rank

# win chance in points by games on the hero, 1.2M ranked matches, Nov/Dec 2026
EXPERIENCE = [[0, -7.7], [10, -4.8], [25, -0.9], [50, 1.1], [100, 1.4]]

# what a hero loses when you swap to it before the match, log odds x 1000 by hero id, Dec 2026
CHANGE = {
    1: -1, 2: 4, 3: -72, 4: -3, 6: -55, 7: -13, 8: 77, 10: -43, 11: 32, 12: -10, 13: -32, 14: -94, 15: -58, 16: -106,
    17: -79, 18: -42, 19: -91, 20: 24, 25: -3, 27: -54, 31: -80, 35: -13, 50: -59, 52: 14, 58: -56, 60: -103, 63: -48,
    64: -55, 65: -1, 66: -30, 67: -36, 69: -27, 72: 20, 76: -24, 77: -116, 78: -64, 79: -41, 80: -35, 81: -72, 84: -28,
    85: -2, 86: -44, 87: -56, 88: -42,
}
CHANGE_OTHERS = -33


def fetch(folder, address, **query):
    # answers are kept for an hour
    url = API + address + ("?" + urllib.parse.urlencode(query) if query else "")
    name = os.path.join(folder, hashlib.sha1(url.encode()).hexdigest()[:20] + ".json.gz")
    if os.path.exists(name) and time.time() - os.path.getmtime(name) < 3600:
        with gzip.open(name, "rt", encoding="utf-8") as f:
            return json.load(f)
    request = urllib.request.Request(url, headers={"User-Agent": "DeadlockMatchups", "Accept-Encoding": "gzip"})
    for last in (False, True):
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:
                data = answer.read()
                if answer.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
            break
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or last:
                raise
            time.sleep(min(30, float(e.headers.get("Retry-After") or 2)))
        except (urllib.error.URLError, TimeoutError):
            if last:
                raise
            time.sleep(2)
    os.makedirs(folder, exist_ok=True)
    with gzip.open(name, "wb", compresslevel=3) as f:
        f.write(data)
    return json.loads(data)


def tidy(folder):
    for name in os.listdir(folder) if os.path.isdir(folder) else ():
        path = os.path.join(folder, name)
        if name.endswith(".json.gz") and time.time() - os.path.getmtime(path) > DAY:
            os.remove(path)


def questions(until):
    # only the daily win rates are up to the hour, the rest is slow to query and ends at midnight UTC
    def ranked(address, end, **more):
        return "v1/analytics/" + address, dict(match_mode="ranked", min_unix_timestamp=end - DAYS * DAY, max_unix_timestamp=end, **more)

    midnight = until - until % DAY
    return {
        "heroes": ("v1/assets/heroes", dict(only_active="true")),
        "posts": ("v2/patches", {}),
        "days": ranked("hero-stats", until, bucket="start_time_day"),
        "ranks": ranked("hero-stats", midnight, bucket="avg_badge"),
        "foes": ranked("hero-counter-stats", midnight, same_lane_filter="false"),
        "laneFoes": ranked("hero-counter-stats", midnight, same_lane_filter="true"),
        "friends": ranked("hero-synergy-stats", midnight, same_lane_filter="false"),
        "laneFriends": ranked("hero-synergy-stats", midnight, same_lane_filter="true"),
        "lanes": ranked("lane-matchup-stats", midnight, sample_time_s=LANE_SECONDS, min_matches=20, group_by="hero_ids,enemy_hero_ids"),
    }


OLDER = (0, 3600, DAY)  # if the site is busy: an hour ago, a day ago


def newest(folder, name, until):
    for back in OLDER:
        address, query = questions(until - back)[name]
        try:
            return fetch(folder, address, **query), back
        except (urllib.error.URLError, TimeoutError):
            if back == OLDER[-1]:
                raise


def logit(p):
    return math.log(p / (1 - p))


def chance(z):
    return 1 / (1 + math.exp(-z))


def heroes(rows):
    found = []
    for h in rows:
        if h.get("disabled") or h.get("development_state", "release") != "release" or not h.get("player_selectable", True):
            continue
        picture = re.search(r"/([a-z0-9_]+)_sm\.png", (h.get("images") or {}).get("icon_image_small") or "")
        found.append({"id": h["id"], "class": h["class_name"], "name": h["name"],
                      "picture": picture.group(1) if picture else h["class_name"].replace("hero_", "")})
    return sorted(found, key=lambda h: h["id"])


def updates(posts, pool):
    # {day: heroes named in the patch notes}
    out = {}
    for post in posts:
        if "Street Brawl" in post["title"]:
            continue
        lines = [line.strip() for line in html.unescape(re.sub(r"<[^>]+>", "\n", post["content"])).split("\n")]
        changes = [line[1:].strip() for line in lines if line.startswith("-")]
        if len(changes) >= 5:
            day = calendar.timegm(time.strptime(post["pub_date"][:10], "%Y-%m-%d"))
            named = {i for i, h in enumerate(pool) if any(line.startswith(h["name"] + ":") for line in changes)}
            out[day] = out.get(day, set()) | named
    return out


def levels(rows, order, changed):
    # kalman filter over the daily win rates, with more noise around patches
    place = {h: i for i, h in enumerate(order)}
    days = {}
    for r in rows:
        if r["hero_id"] in place:
            days.setdefault(r["bucket"], {})[place[r["hero_id"]]] = (r["wins"], r["matches"])
    value, doubt = [0.0] * len(order), [0.15 ** 2] * len(order)
    for day in sorted(days):
        named = [changed[d] for d in (day, day - DAY) if d in changed]
        for i in range(len(order)):
            doubt[i] += DRIFT ** 2
            if named:
                doubt[i] += (NAMED if any(i in n for n in named) else OTHERS) ** 2
            won, played = days[day].get(i, (0, 0))
            if played < 20:
                continue
            weight = doubt[i] / (doubt[i] + 4 / played + DAY_NOISE ** 2)
            value[i] += weight * (logit((won + 5) / (played + 10)) - value[i])
            doubt[i] *= 1 - weight
    return value


def rank_parts(rows, order):
    # difference to the average of all ranks, from the rank itself and the ones next to it
    place = {h: i for i, h in enumerate(order)}
    won = [[0] * len(order) for _ in range(len(RANKS) + 2)]
    played = [[0] * len(order) for _ in range(len(RANKS) + 2)]
    for r in rows:
        rank, i = r["bucket"] // 10, place.get(r["hero_id"])
        if i is not None and 1 <= rank <= len(RANKS):
            won[rank][i] += r["wins"]
            played[rank][i] += r["matches"]
    out = []
    for rank in range(1, len(RANKS) + 1):
        row = []
        for i in range(len(order)):
            middle = logit((sum(w[i] for w in won) + 10) / (sum(p[i] for p in played) + 20))
            near = range(rank - 1, rank + 2)
            row.append(logit((sum(won[k][i] for k in near) + PULL * chance(middle)) / (sum(played[k][i] for k in near) + PULL)) - middle)
        out.append(row)
    return out


def table(rows, first, second, order, mirrored=False):
    place = {h: i for i, h in enumerate(order)}
    out = {}
    for r in rows:
        a, b = place.get(r[first]), place.get(r[second])
        if a is None or b is None or a == b:
            continue
        out[a, b] = (r["wins"], r["matches_played"])
        if mirrored:
            out[b, a] = out[a, b]
    return out


def minus(a, b):
    return {k: (w - b.get(k, (0, 0))[0], n - b.get(k, (0, 0))[1]) for k, (w, n) in a.items()}


def effects(pairs, expected, size):
    # what a pair adds to the expected result, shrunk for small samples
    raw = {}
    for (a, b), (w, n) in pairs.items():
        if n >= 30:
            raw[a, b] = (logit((w + 5) / (n + 10)) - expected(a, b), 4 / n)
    spread = sum(d * d for d, _ in raw.values()) / len(raw) - sum(v for _, v in raw.values()) / len(raw)
    spread = max(spread, 1e-6)
    out = [[0.0] * size for _ in range(size)]
    for (a, b), (d, v) in raw.items():
        out[a][b] = d * spread / (spread + v)
    return out


def lane_souls(rows, order):
    # souls ahead after nine minutes, ridge regression over all 2v2 lanes
    place = {h: i for i, h in enumerate(order)}
    size = len(order)
    left, weight, users = [], [], {}

    def use(key, row, sign):
        users.setdefault(key, []).append((row, sign))

    for r in rows:
        mine, theirs = r["hero_ids"], r["enemy_hero_ids"]
        if not mine < theirs or not r["sample_matches"] or any(h not in place for h in mine + theirs):
            continue
        row = len(left)
        left.append(float(r["net_worth_diff"]))
        weight.append(r["sample_matches"])
        (a, b), (c, d) = [place[h] for h in mine], [place[h] for h in theirs]
        for h, sign in ((a, 1), (b, 1), (c, -1), (d, -1)):
            use(("hero", h), row, sign)
        for x in (a, b):
            for y in (c, d):
                if x != y:
                    use(("against", min(x, y), max(x, y)), row, 1 if x < y else -1)
        use(("beside", min(a, b), max(a, b)), row, 1)
        use(("beside", min(c, d), max(c, d)), row, -1)
    noise = 2300.0 ** 2
    pull = {"hero": noise / 400 ** 2, "against": noise / 100 ** 2, "beside": noise / 60 ** 2}
    value = dict.fromkeys(users, 0.0)
    total = {k: sum(weight[row] for row, _ in u) + pull[k[0]] for k, u in users.items()}
    for _ in range(14):
        for key, u in users.items():
            step = (sum(weight[row] * sign * left[row] for row, sign in u) - pull[key[0]] * value[key]) / total[key]
            value[key] += step
            for row, sign in u:
                left[row] -= sign * step
    hero = [value.get(("hero", h), 0.0) for h in range(size)]
    middle = sum(hero) / size
    against = [[0.0] * size for _ in range(size)]
    beside = [[0.0] * size for _ in range(size)]
    for key, v in value.items():
        if key[0] == "against":
            against[key[1]][key[2]], against[key[2]][key[1]] = v, -v
        elif key[0] == "beside":
            beside[key[1]][key[2]] = beside[key[2]][key[1]] = v
    return [h - middle for h in hero], against, beside


def account_number(text):
    digits = re.sub(r"\D", "", text or "")
    if not digits:
        return None
    n = int(digits)
    return n - 76561197960265728 if n > 76561197960265728 else n


def games_per_hero(folder, account):
    rows = fetch(folder, "v1/players/hero-stats", account_ids=account)
    return {r["hero_id"]: r["matches_played"] for r in rows if r["matches_played"]}


def work(rows, until):
    pool = heroes(rows["heroes"])
    order = [h["id"] for h in pool]
    size = len(order)
    now = levels(rows["days"], order, updates(rows["posts"], pool))
    month = {h: [0, 0] for h in order}
    for r in rows["days"]:
        if r["hero_id"] in month:
            month[r["hero_id"]][0] += r["wins"]
            month[r["hero_id"]][1] += r["matches"]
    s = [logit((month[h][0] + 10) / (month[h][1] + 20)) for h in order]
    versus = lambda a, b: s[a] - s[b]
    together = lambda a, b: s[a] + s[b]
    foes = table(rows["foes"], "hero_id", "enemy_hero_id", order)
    lane = table(rows["laneFoes"], "hero_id", "enemy_hero_id", order)
    friends = table(rows["friends"], "hero_id1", "hero_id2", order, True)
    partner = table(rows["laneFriends"], "hero_id1", "hero_id2", order, True)
    souls = lane_souls(rows["lanes"], order)
    return {
        "until": until,
        "matches": round(sum(n for _, n in month.values()) / 12),
        "heroes": pool,
        # all ranks first, then Initiate to Eternus
        "strength": [now] + [[now[i] + part[i] for i in range(size)] for part in rank_parts(rows["ranks"], order)],
        "laneAgainst": effects(lane, versus, size),
        "mapAgainst": effects(minus(foes, lane), versus, size),
        "laneBeside": effects(partner, together, size),
        "mapBeside": effects(minus(friends, partner), together, size),
        "souls": souls[0],
        "soulsAgainst": souls[1],
        "soulsBeside": souls[2],
    }


LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def pack(data):
    # two letters per number, unpack() in matchups.js reads it
    size = len(data["heroes"])
    text = []

    def two(v):
        v = max(0, min(4095, math.floor(v + 0.5) + 2048))
        text.append(LETTERS[v >> 6] + LETTERS[v & 63])

    def half(square, by):  # the other half is the same, or the same with the other sign
        for a in range(size):
            for b in range(a + 1, size):
                two(square[a][b] * by)

    for row in data["strength"]:
        for v in row:
            two(v * 1000)
    for key in ("laneAgainst", "mapAgainst", "laneBeside", "mapBeside"):
        half(data[key], 1000)
    for v in data["souls"]:
        two(v)
    half(data["soulsAgainst"], 1)
    half(data["soulsBeside"], 1)
    names = ";".join(",".join([str(h["id"]), h["class"], urllib.parse.quote(h["name"], safe=""), h["picture"]]) for h in data["heroes"])
    return "/".join(["2", str(data["until"]), str(data["matches"]), names, "".join(text)])


def build(folder, until=None):
    until = until or int(time.time()) // 3600 * 3600
    tidy(folder)
    print("Downloading win rates")
    with ThreadPoolExecutor(4) as crew:
        waiting = {name: crew.submit(newest, folder, name, until) for name in questions(until)}
        rows = {name: w.result()[0] for name, w in waiting.items()}
    until -= waiting["days"].result()[1]
    if until < time.time() - DAY:
        rows["posts"] = [p for p in rows["posts"] if p["pub_date"][:10] <= time.strftime("%Y-%m-%d", time.gmtime(until))]
    return work(rows, until)
