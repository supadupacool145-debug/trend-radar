#!/usr/bin/env python3
"""Fills niches.json: this week's top long-form videos and Shorts in many niches.
Usage: python3 niches.py KEYFILE BUDGET SIX_BUDGET
SIX_BUDGET is the part of BUDGET's day spent on the slower 6-month comparison, redone weekly per niche.
Works through the niches oldest first and stops before spending more than BUDGET quota units,
so every niche gets refreshed every couple of days within YouTube's free daily limit."""
import json, sys, re, os, statistics, collections, urllib.request, urllib.parse, urllib.error, datetime as dt

NICHES = {   # name: (group, search words)
    "Personal finance": ("Money", "personal finance"), "Investing & stocks": ("Money", "investing stocks"),
    "Business stories": ("Money", "business documentary"), "Side hustles": ("Money", "side hustle make money online"),
    "AI tools & news": ("Tech & AI", "AI tools"), "AI-made videos": ("Tech & AI", "AI animation story"),
    "Tech & gadgets": ("Tech & AI", "tech review"),
    "Study & jazz music": ("Music & sound", "jazz music study"), "Lofi": ("Music & sound", "lofi mix"),
    "Rain & sleep sounds": ("Music & sound", "sleep sounds"),
    "Reddit stories": ("Stories", "reddit stories"), "Scary stories": ("Stories", "scary stories"),
    "Animated explainers": ("Stories", "animated explained"), "Movie recaps": ("Stories", "movie explained"),
    "Podcast clips": ("Stories", "podcast clips"),
    "Science": ("Learning", "science explained"), "Space": ("Learning", "space universe"),
    "Psychology": ("Learning", "psychology facts"), "Self-improvement": ("Learning", "self improvement discipline"),
    "Geography": ("Learning", "geography countries explained"),
    "Gaming": ("Lifestyle", "gaming"), "Sports": ("Lifestyle", "sports story"), "Fitness": ("Lifestyle", "workout fitness"),
    "Cooking": ("Lifestyle", "cooking recipe"), "Cars": ("Lifestyle", "cars"), "DIY & crafts": ("Lifestyle", "diy build"),
}
FILE, SMALL, PER_NICHE = "niches.json", 100000, 420
key, budget, six_budget = open(sys.argv[1]).read().strip(), int(sys.argv[2]), int(sys.argv[3])
now = dt.datetime.now(dt.timezone.utc)
used = 0

def get(ep, **p):
    global used
    used += 100 if ep == "search" else 1
    p["key"] = key
    with urllib.request.urlopen("https://www.googleapis.com/youtube/v3/" + ep + "?" + urllib.parse.urlencode(p), timeout=30) as r:
        return json.load(r)

def chunks(xs): return [xs[i:i + 50] for i in range(0, len(xs), 50)]
def secs(iso):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    return sum(int(x or 0) * k for x, k in zip(m.groups(), (86400, 3600, 60, 1))) if m else 0
def views(v): return int(v.get("statistics", {}).get("viewCount", 0) or 0)

# other people's songs re-uploaded, and Hindi written in English letters (YouTube often doesn't label it)
COPIED = re.compile(r"slowed|reverb|sped up|8d audio|lyric|mashup|\bcover\b|full song|jukebox", re.I)
HINGLISH = re.compile(r"\b(ka|ki|ke|kya|hai|hain|kaise|kyun|kyu|nahi|mein|aur|asli|sach|kahani|paisa|paise|apna|tera|meri|mera|wala|wali|bhai|karo|ho)\b", re.I)

KIDS = re.compile(r"for kids|kids.? (songs?|video|toy|car)|nursery|rhymes|toddler|year.olds|wheels on the|toy (car|truck)|mini(ature)? (truck|tractor|doll|cooking)|tiny cooking|jcb|roblox", re.I)

def usable(v, long):
    if COPIED.search(v["snippet"]["title"]) or len(HINGLISH.findall(v["snippet"]["title"])) >= 2: return False
    if v.get("status", {}).get("madeForKids") or KIDS.search(v["snippet"]["title"]): return False
    s, n = v["snippet"], secs(v.get("contentDetails", {}).get("duration"))
    if n == 0 or (n > 180) != long or s.get("liveBroadcastContent", "none") != "none" or views(v) < 3000: return False
    if not (s.get("defaultAudioLanguage") or "en").lower().startswith(("en", "zxx")): return False
    letters = [c for c in s["title"] if c.isalpha()]
    return sum(ord(c) >= 0x250 for c in letters) < 4

STOP = set("his her she him they them their who official new now day get got one out up the a an and of to in on for is it this that with my your me i you so we be at by from or are was what when how not no all just shorts short video videos 2026 2027 viral trending fyp youtube".split())

def collect(q):
    vids = {}
    for long in (True, False):
        r = get("search", part="id", type="video", videoDuration="medium" if long else "short", order="viewCount", q=q, maxResults=50,
                relevanceLanguage="en", regionCode="US", publishedAfter=(now - dt.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        ids = [i["id"]["videoId"] for i in r.get("items", [])]
        if ids:
            for v in get("videos", part="snippet,statistics,contentDetails,status", id=",".join(ids))["items"]:
                if usable(v, long): vids[v["id"]] = (v, long)
    subs, recent = {}, {}
    for c in chunks(sorted({v["snippet"]["channelId"] for v, _ in vids.values()})):
        for ch in get("channels", part="statistics,contentDetails", id=",".join(c)).get("items", []):
            subs[ch["id"]] = int(ch["statistics"].get("subscriberCount", 0) or 0)
            try:
                r = get("playlistItems", part="contentDetails", playlistId=ch["contentDetails"]["relatedPlaylists"]["uploads"], maxResults=20)
                recent[ch["id"]] = [i["contentDetails"]["videoId"] for i in r.get("items", [])]
            except urllib.error.HTTPError as e:
                if e.code != 404: raise
    past = {}
    for c in chunks(sorted({x for l in recent.values() for x in l})):
        for v in get("videos", part="statistics,contentDetails", id=",".join(c))["items"]:
            past[v["id"]] = (views(v), secs(v["contentDetails"].get("duration")) > 180)
    out = {"long": [], "short": []}
    for i, (v, long) in vids.items():
        s, cid = v["snippet"], v["snippet"]["channelId"]
        age = max(1.0, (now - dt.datetime.fromisoformat(s["publishedAt"].replace("Z", "+00:00"))).total_seconds() / 3600)
        # normal = median of the channel's recent uploads of the same kind (Shorts against Shorts, videos against videos)
        o = [past[x][0] for x in recent.get(cid, []) if x != i and x in past and past[x][1] == long]
        base = statistics.median(o) if len(o) >= 3 else None
        out["long" if long else "short"].append({"id": i, "title": s["title"], "channel": s["channelTitle"], "subs": subs.get(cid, 0),
            "views": views(v), "secs": secs(v["contentDetails"]["duration"]), "vph": round(views(v) / age), "published": s["publishedAt"],
            "normal": round(base) if base is not None else None, "outlier": round(views(v) / max(base, 100), 1) if base is not None else None})
    res = {}
    for kind, rows in out.items():
        rows.sort(key=lambda r: r["outlier"] or 0, reverse=True)
        win = [r for r in rows if (r["outlier"] or 0) >= 3]
        words = collections.Counter(w for r in rows for w in set(re.findall(r"[^\W_][\w']+", r["title"].lower())) if w not in STOP and len(w) > 2 and not w.isdigit())
        res[kind] = {"videos": rows[:24], "found": len(rows), "medianVph": round(statistics.median([r["vph"] for r in rows])) if rows else 0,
                     "smallShare": round(100 * sum(r["subs"] < SMALL for r in rows) / len(rows)) if rows else 0,
                     "smallWins": sum(r["subs"] < SMALL for r in win), "medianSecs": round(statistics.median([r["secs"] for r in (win or rows)])) if rows else 0,
                     "words": [w for w in words.most_common(10) if w[1] > 1]}
    return res

def six_months(q, length):
    """Biggest videos of the last 180 days (two 90-day halves) and what kind of channels made them."""
    vids, chans = {}, {}
    for a, b in ((180, 90), (90, 0)):
        iso = lambda d: (now - dt.timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%SZ")
        ids = [i["id"]["videoId"] for i in get("search", part="id", type="video", videoDuration=length, order="viewCount", q=q, maxResults=50,
               relevanceLanguage="en", regionCode="US", publishedAfter=iso(a), publishedBefore=iso(b)).get("items", [])]
        if ids:
            for v in get("videos", part="snippet,statistics,contentDetails,status", id=",".join(ids))["items"]:
                if usable(v, True): vids[v["id"]] = v
    for c in chunks(sorted({v["snippet"]["channelId"] for v in vids.values()})):
        for ch in get("channels", part="snippet,statistics", id=",".join(c)).get("items", []):
            made = dt.datetime.fromisoformat(ch["snippet"]["publishedAt"].replace("Z", "+00:00"))
            chans[ch["id"]] = (int(ch["statistics"].get("subscriberCount", 0) or 0), (now - made).days)
    small = [v for v in vids.values() if chans.get(v["snippet"]["channelId"], (SMALL,))[0] < SMALL]
    small.sort(key=views, reverse=True)
    top, seen = [], set()
    for v in small:      # one example per channel
        cid = v["snippet"]["channelId"]
        if cid in seen or len(top) == 4: continue
        seen.add(cid)
        top.append({"id": v["id"], "title": v["snippet"]["title"], "channel": v["snippet"]["channelTitle"], "subs": chans[cid][0], "days": chans[cid][1],
                    "views": views(v), "secs": secs(v["contentDetails"]["duration"]), "published": v["snippet"]["publishedAt"]})
    return {"found": len(vids), "channels": len(chans), "small": sum(s < SMALL for s, _ in chans.values()), "new": sum(d < 365 for _, d in chans.values()),
            "smallViews": round(statistics.median([views(v) for v in small])) if small else 0,
            "medianSecs": round(statistics.median([secs(v["contentDetails"]["duration"]) for v in small])) if small else 0, "top": top}

data = json.load(open(FILE)) if os.path.exists(FILE) else {"niches": {}}
old, six = data["niches"], data.setdefault("six", {})
week = (now - dt.timedelta(days=6.5)).isoformat(timespec="minutes")
RULES = 3   # raise this when the rules change, so older results are redone first
FIRST = {"Cars", "Gaming", "Fitness", "DIY & crafts"}   # kids' videos skewed these most
done_at = lambda n: six[n]["updated"] if six.get(n, {}).get("rules") == RULES else ("0" if n in six and n not in FIRST else "")
for name in sorted(NICHES, key=done_at):
    if used + 210 > six_budget or done_at(name) > week: break
    try:
        res = six_months(NICHES[name][1], "long" if NICHES[name][0] == "Music & sound" else "medium")   # music: full mixes, not single songs
    except urllib.error.HTTPError as e:
        print("6-month scan stopped at", name, e.code); break
    except Exception as e:
        print("6-month skipped", name, type(e).__name__); continue
    if res["found"]: six[name] = {"rules": RULES, "updated": now.isoformat(timespec="minutes"), **res}
    print("6 months:", name, {k: res[k] for k in ("found", "channels", "small", "new", "smallViews")})
for name in sorted(NICHES, key=lambda n: old.get(n, {}).get("updated", "")):
    if used + PER_NICHE > budget: break
    group, q = NICHES[name]
    try:
        res = collect(q)
    except urllib.error.HTTPError as e:
        print("stopped at", name, e.code); break
    except Exception as e:
        print("skipped", name, type(e).__name__); continue
    if not res["long"]["found"] and not res["short"]["found"]: print("nothing for", name); continue
    hist = [h for h in old.get(name, {}).get("history", []) if h[0] != now.strftime("%Y-%m-%d")]
    old[name] = {"updated": now.isoformat(timespec="minutes"), **res,
                 "history": (hist + [[now.strftime("%Y-%m-%d"), res["long"]["medianVph"], res["short"]["medianVph"]]])[-90:]}
    print(name, res["long"]["found"], res["short"]["found"], "units so far", used)
data["niches"] = {n: {**old[n], "group": g} for n, (g, _) in NICHES.items() if n in old}
json.dump(data, open(FILE, "w"), separators=(",", ":"))
print("done,", len(data["niches"]), "of", len(NICHES), "niches filled,", used, "units")
