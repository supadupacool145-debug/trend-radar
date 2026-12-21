#!/usr/bin/env python3
"""Pulls this week's breakout YouTube Shorts per niche and writes data.json.
Usage: python3 fetch.py KEYFILE OLD_DATA_JSON_OR_- OUT_JSON
Quota: about 150-200 units per niche (free limit is 10,000 a day)."""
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

def get(ep, **p):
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

# growth history: one snapshot per day per niche
hist = [h for h in old.get("history", []) if h["date"] != now.strftime("%Y-%m-%d")]
hist.append({"date": now.strftime("%Y-%m-%d"),
             "niches": {n: {"medianOutlier": d["medianOutlier"], "medianVph": d["medianVph"], "count10x": d["count10x"]}
                        for n, d in out["niches"].items()}})
out["history"] = hist[-120:]
json.dump(out, open(sys.argv[3], "w"), separators=(",", ":"))
print({n: (len(d["videos"]), d["medianOutlier"], d["count10x"]) for n, d in out["niches"].items()})
