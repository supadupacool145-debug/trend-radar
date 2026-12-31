#!/usr/bin/env python3
"""Pulls this week's breakout YouTube Shorts and long-form videos per niche and writes data.json.
Usage: python3 fetch.py KEYFILE OLD_DATA_JSON_OR_- OUT_JSON
Quota: roughly 5,000 units a run (free limit is 10,000 a day), so run it once a day."""
import json, sys, re, statistics, urllib.request, urllib.parse, datetime as dt, collections

NICHES = {
    "Funny animals": "funny animals",
    "Fails": "funny fails",
    "Satisfying": "satisfying",
    "Pranks": "prank",
    "Wildlife": "wild animals",
}
key = open(sys.argv[1]).read().strip()
old = {} if sys.argv[2] == "-" else json.load(open(sys.argv[2]))
API = "https://www.googleapis.com/youtube/v3/"

used = 0
def get(ep, **p):
    global used
    used += 100 if ep == "search" else 1
    p["key"] = key
    with urllib.request.urlopen(API + ep + "?" + urllib.parse.urlencode(p), timeout=30) as r:
        return json.load(r)

def chunks(xs, n=50):
    for i in range(0, len(xs), n):
        yield xs[i:i + n]

def secs(iso):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    return sum(int(x or 0) * k for x, k in zip(m.groups(), (3600, 60, 1))) if m else 0

now = dt.datetime.now(dt.timezone.utc)
since = (now - dt.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
STOP = set("his her she him they them their who official trailer new now day get got one out up the a an and of to in on for is it this that with my your me i you so we be at by from or are was what when how not no all just #shorts shorts short #short funny".split())
out = {"updated": now.isoformat(timespec="minutes"), "niches": {}}

for name, q in NICHES.items():
    ids = []
    for order in ("viewCount", "relevance"):
        r = get("search", part="id", type="video", videoDuration="short", q=q, order=order,
                publishedAfter=since, maxResults=50, relevanceLanguage="en", regionCode="US")
        ids += [i["id"]["videoId"] for i in r.get("items", []) if i["id"]["videoId"] not in ids]
    vids = []
    for c in chunks(ids):
        vids += get("videos", part="snippet,statistics,contentDetails", id=",".join(c))["items"]
    vids = [v for v in vids if secs(v["contentDetails"].get("duration")) <= 180]
    chans = {}
    for c in chunks(sorted({v["snippet"]["channelId"] for v in vids})):
        for ch in get("channels", part="statistics,contentDetails", id=",".join(c))["items"]:
            chans[ch["id"]] = {"subs": int(ch["statistics"].get("subscriberCount", 0) or 0),
                               "uploads": ch["contentDetails"]["relatedPlaylists"]["uploads"], "base": None}
    # channel's usual views: median of its last 15 uploads
    recent = {}
    for cid, ch in chans.items():
        try:
            r = get("playlistItems", part="contentDetails", playlistId=ch["uploads"], maxResults=15)
            recent[cid] = [i["contentDetails"]["videoId"] for i in r.get("items", [])]
        except Exception:
            recent[cid] = []
    allr = sorted({x for l in recent.values() for x in l})
    views = {}
    for c in chunks(allr):
        for v in get("videos", part="statistics", id=",".join(c))["items"]:
            views[v["id"]] = int(v["statistics"].get("viewCount", 0) or 0)
    rows = []
    for v in vids:
        cid = v["snippet"]["channelId"]; vid = v["id"]
        vc = int(v["statistics"].get("viewCount", 0) or 0)
        others = [views[x] for x in recent.get(cid, []) if x != vid and x in views]
        base = statistics.median(others) if len(others) >= 3 else None
        age_h = max(1.0, (now - dt.datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))).total_seconds() / 3600)
        rows.append({
            "id": vid, "title": v["snippet"]["title"], "channel": v["snippet"]["channelTitle"],
            "subs": chans.get(cid, {}).get("subs", 0), "views": vc,
            "likes": int(v["statistics"].get("likeCount", 0) or 0),
            "secs": secs(v["contentDetails"].get("duration")), "ageH": round(age_h, 1),
            "vph": round(vc / age_h), "outlier": round(vc / max(base, 1), 1) if base is not None else None,
            "published": v["snippet"]["publishedAt"],
        })
    rows.sort(key=lambda r: (r["outlier"] or 0), reverse=True)
    good = [r for r in rows if r["outlier"]]
    words = collections.Counter()
    for r in good[:40]:
        for w in re.findall(r"[#\w']+", r["title"].lower()):
            if w not in STOP and len(w) > 2:
                words[w] += 1
    out["niches"][name] = {
        "query": q, "videos": rows[:60],
        "medianOutlier": round(statistics.median([r["outlier"] for r in good[:20]]), 1) if good else 0,
        "medianVph": round(statistics.median([r["vph"] for r in rows[:30]])) if rows else 0,
        "count10x": sum(1 for r in good if r["outlier"] >= 10),
        "medianSecs": round(statistics.median([r["secs"] for r in good[:20]])) if good else 0,
        "words": words.most_common(12),
    }

# what YouTube itself is pushing right now: the official US trending chart, Shorts only
trend, seen = [], set()
for cat, label in (("0", "All"), ("15", "Pets & Animals"), ("23", "Comedy"), ("24", "Entertainment")):
    tok = None
    for _ in range(2):
        try:
            p = dict(part="snippet,statistics,contentDetails", chart="mostPopular", regionCode="US", maxResults=50)
            if cat != "0": p["videoCategoryId"] = cat
            if tok: p["pageToken"] = tok
            r = get("videos", **p)
        except Exception:
            break
        for v in r.get("items", []):
            s = secs(v["contentDetails"].get("duration"))
            if v["id"] in seen or s > 180: continue
            seen.add(v["id"])
            age_h = max(1.0, (now - dt.datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))).total_seconds() / 3600)
            vc = int(v["statistics"].get("viewCount", 0) or 0)
            trend.append({"id": v["id"], "title": v["snippet"]["title"], "channel": v["snippet"]["channelTitle"],
                          "cat": label, "views": vc, "vph": round(vc / age_h), "secs": s,
                          "tags": [t.lower() for t in v["snippet"].get("tags", [])[:15]],
                          "published": v["snippet"]["publishedAt"]})
        tok = r.get("nextPageToken")
        if not tok: break
trend.sort(key=lambda r: r["vph"], reverse=True)
tw = collections.Counter()
for r in trend:
    for w in set(re.findall(r"[#\w']+", r["title"].lower()) + r["tags"]):
        if w.lstrip("#") not in STOP and len(w) > 2:
            tw[w.lstrip("#")] += 1
out["trending"] = {"videos": trend[:60], "words": tw.most_common(20)}

# ---------------------------------------------------------------- long-form videos (over 3 minutes)
VIDEO_NICHES = {
    "Documentary": "documentary",
    "Animals": "animals",
    "Funny": "funny moments",
    "Business & money": "business money",
    "True crime": "true crime",
    "History": "history",
}
CATS = {"1": "Film", "2": "Cars", "15": "Animals", "17": "Sports", "19": "Travel", "20": "Gaming", "22": "People & vlogs",
        "23": "Comedy", "24": "Entertainment", "25": "News", "26": "How-to", "27": "Education", "28": "Science & tech"}
MIN_VIEWS = 10000      # skip anything smaller, which also saves quota
BLOWN_HOURS, BLOWN_X = 72, 3

def age_hours(v):
    return max(1.0, (now - dt.datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))).total_seconds() / 3600)

def usable(v):
    """Finished long-form video, English as far as YouTube tells us, not music."""
    s = v["snippet"]
    if secs(v.get("contentDetails", {}).get("duration")) <= 180 or s.get("liveBroadcastContent", "none") != "none":
        return False
    if s.get("categoryId") == "10" or int(v.get("statistics", {}).get("viewCount", 0) or 0) < MIN_VIEWS:
        return False
    if not (s.get("defaultAudioLanguage") or "en").lower().startswith("en"):
        return False
    letters = [c for c in s["title"] if c.isalpha()]
    return not letters or sum(ord(c) < 0x250 for c in letters) / len(letters) > .7

def find(days, dur, q=None, pages=1):
    ids, tok = [], None
    for _ in range(pages):
        p = dict(part="id", type="video", videoDuration=dur, order="viewCount", maxResults=50, relevanceLanguage="en", regionCode="US",
                 publishedAfter=(now - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        if q: p["q"] = q
        if tok: p["pageToken"] = tok
        r = get("search", **p)
        ids += [i["id"]["videoId"] for i in r.get("items", [])]
        tok = r.get("nextPageToken")
        if not tok: break
    return ids

def longform():
    found = {n: list(dict.fromkeys(find(7, "medium", q) + find(7, "long", q) + find(3, "medium", q))) for n, q in VIDEO_NICHES.items()}
    wide = find(3, "medium", pages=2) + find(3, "long", pages=2)   # any topic
    vids = {}
    for c in chunks(list(dict.fromkeys([x for l in found.values() for x in l] + wide))):
        for v in get("videos", part="snippet,statistics,contentDetails", id=",".join(c))["items"]:
            if usable(v): vids[v["id"]] = v
    subs, recent = {}, {}
    for c in chunks(sorted({v["snippet"]["channelId"] for v in vids.values()})):
        for ch in get("channels", part="statistics,contentDetails", id=",".join(c)).get("items", []):
            subs[ch["id"]] = int(ch["statistics"].get("subscriberCount", 0) or 0)
            try:
                r = get("playlistItems", part="contentDetails", playlistId=ch["contentDetails"]["relatedPlaylists"]["uploads"], maxResults=25)
                recent[ch["id"]] = [i["contentDetails"]["videoId"] for i in r.get("items", [])]
            except Exception:
                recent[ch["id"]] = []
    # a channel's normal = median of its recent uploads that are also long-form, so its Shorts don't skew it
    longviews = {}
    for c in chunks(sorted({x for l in recent.values() for x in l})):
        for v in get("videos", part="statistics,contentDetails", id=",".join(c))["items"]:
            if secs(v["contentDetails"].get("duration")) > 180:
                longviews[v["id"]] = int(v["statistics"].get("viewCount", 0) or 0)
    rows = {}
    for i, v in vids.items():
        s, cid = v["snippet"], v["snippet"]["channelId"]
        vc, age = int(v["statistics"].get("viewCount", 0) or 0), age_hours(v)
        others = [longviews[x] for x in recent.get(cid, []) if x != i and x in longviews]
        base = statistics.median(others) if len(others) >= 3 else None
        rows[i] = {"id": i, "title": s["title"], "channel": s["channelTitle"], "subs": subs.get(cid, 0), "views": vc,
                   "cat": CATS.get(s.get("categoryId"), "Other"), "secs": secs(v["contentDetails"]["duration"]), "ageH": round(age, 1),
                   "vph": round(vc / age), "normal": round(base) if base is not None else None,
                   "outlier": round(vc / max(base, 100), 1) if base is not None else None, "published": s["publishedAt"]}
    res = {"updated": now.isoformat(timespec="minutes"), "niches": {}}
    for n, ids in found.items():
        rs = sorted((rows[i] for i in ids if i in rows), key=lambda r: r["outlier"] or 0, reverse=True)
        words = collections.Counter()
        for r in rs[:40]:
            for w in set(re.findall(r"[\w']+", r["title"].lower())):
                if w not in STOP and len(w) > 2 and not w.isdigit(): words[w] += 1
        res["niches"][n] = {"videos": rs[:50], "words": words.most_common(12),
                            "medianVph": round(statistics.median(sorted((r["vph"] for r in rs), reverse=True)[:30])) if rs else 0,
                            "count3x": sum(1 for r in rs if (r["outlier"] or 0) >= 3)}
    blown = [r for r in rows.values() if r["ageH"] <= BLOWN_HOURS and (r["outlier"] or 0) >= BLOWN_X]
    res["blown"] = sorted(blown, key=lambda r: r["vph"], reverse=True)[:120]
    day = now.strftime("%Y-%m-%d")
    h = [x for x in (old.get("longform") or {}).get("history", []) if x["date"] != day]
    res["history"] = (h + [{"date": day, "niches": {n: {k: d[k] for k in ("medianVph", "count3x")} for n, d in res["niches"].items()}}])[-120:]
    print("long-form:", len(rows), "videos,", len(blown), "blown up")
    return res

try:
    out["longform"] = longform()
except Exception as e:      # never let this stop the Shorts update; keep the last good copy
    print("long-form failed:", type(e).__name__, getattr(e, "code", ""), e)
    if old.get("longform"): out["longform"] = old["longform"]

# growth history: one snapshot per day per niche
hist = [h for h in old.get("history", []) if h["date"] != now.strftime("%Y-%m-%d")]
hist.append({"date": now.strftime("%Y-%m-%d"),
             "niches": {n: {"medianOutlier": d["medianOutlier"], "medianVph": d["medianVph"], "count10x": d["count10x"]}
                        for n, d in out["niches"].items()}})
out["history"] = hist[-120:]
json.dump(out, open(sys.argv[3], "w"), separators=(",", ":"))
print({n: (len(d["videos"]), d["medianOutlier"], d["count10x"]) for n, d in out["niches"].items()})
open(".units", "w").write(str(used))
print("quota units used:", used)
