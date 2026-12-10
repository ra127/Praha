#!/usr/bin/env python3
"""Weekly crawl: fetch listings, score them, write the report data.

Usage: python3 crawler/crawl.py <out_dir> <state_file>
Writes <out_dir>/report.json (plain, never committed) and updates <state_file>
(hashed listing ids with the date each was first seen, so "new" works week to week).
"""
import hashlib, json, sys
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import sources, score

out_dir, state_file = Path(sys.argv[1]), Path(sys.argv[2])
out_dir.mkdir(parents=True, exist_ok=True)
today = date.today().isoformat()
state = json.loads(state_file.read_text()) if state_file.exists() else {}
baseline = not state  # first run: everything is "first seen" today, so only real listing dates count as new
key = lambda d: hashlib.sha256(f"praha:{d['source']}:{d['id']}".encode()).hexdigest()[:16]

listings, errors = [], []
for name, fn in [("Sreality", sources.sreality_search), ("Bezrealitky", sources.bezrealitky_search), ("iDNES Reality", sources.idnes_search)]:
    try:
        listings += fn()
    except Exception as e:  # one site failing must not stop the report
        errors.append(f"{name}: {e}")
        print("source failed:", name, e)

found = len(listings)
for d in listings:  # remember every listing, so next week only truly new ones are "new"
    state.setdefault(key(d), today)
cands = [d for d in listings if score.prefilter(d)]
# The same unit is often on Sreality and iDNES: keep one (Sreality has map coordinates).
seen_sig, uniq = set(), []
for d in sorted(cands, key=lambda d: d["source"] != "Sreality"):
    sig = (d["offer"], d["area"], round((d["price"] or 0) / 1000))
    if d["area"] and sig in seen_sig:
        continue
    seen_sig.add(sig)
    uniq.append(d)
print(f"found {found}, candidates {len(cands)}, unique {len(uniq)}")

# Detail pages are heavy (Sreality ~0.5 MB each), so read them only for the most promising
# listings: rank on the search data first, keep the best 220 Prague ones and every Říčany-area one.
quick = sorted(uniq, key=lambda d: -score.judge(d, "", today)["score"])
prague = [d for d in quick if score.zone(d)[0] != "ricany" and not score.near_herink(d)]
uniq = ([d for d in quick if score.zone(d)[0] == "ricany" or score.near_herink(d)]
        + [d for d in prague if d["offer"] == "rent"][:140] + [d for d in prague if d["offer"] == "sale"][:140])
print("reading detail pages:", len(uniq))

rows = []
for i, d in enumerate(uniq):
    try:
        sources.DETAIL[d["source"]](d)
    except Exception as e:
        print("  detail failed:", d["url"], e)
    if score.zone(d)[0] == "other" or score.is_home(d):
        continue
    k = key(d)
    first = state[k]
    j = score.judge(d, "" if baseline else first, today)
    d.update(j, first_seen=first, title_cz=d["title"], title=score.title_en(d))
    d["images"] = d.get("images") or ([d["image"]] if d["image"] else [])
    d.pop("description", None)  # Czech text stays out of the report; the English "why" explains it
    rows.append(d)

rows.sort(key=lambda r: -r["score"])
active = {key(d) for d in listings}
state = {k: v for k, v in state.items() if k in active}  # forget listings that are gone
state_file.write_text(json.dumps(state, indent=0, sort_keys=True))

def pick(rows):
    """Top 10 mixing both ideas: the best 6 for burger / delivery and the best 4 for brunch in
    the Říčany area, topped up from the other idea when one has too few places."""
    burger = [r for r in rows if r["concept"] == "burger"]
    brunch = [r for r in rows if r["concept"] == "brunch"]
    nb = min(4, len(brunch))
    nb = max(nb, 10 - len(burger))
    top = sorted(burger[:10 - nb] + brunch[:nb], key=lambda r: -r["score"])
    ids = {id(r) for r in top}
    return top, [r for r in rows if id(r) not in ids][:30]


rent_top, rent_more = pick([r for r in rows if r["offer"] == "rent"])
buy_top, buy_more = pick([r for r in rows if r["offer"] == "sale"])
# Rank number within rent and within buy (1 = best score), shown on every tile.
for offer in ("rent", "sale"):
    for i, r in enumerate([r for r in rows if r["offer"] == offer], 1):
        r["rank"] = i
# Near Herink: everything within ~8 km. The page sorts these by distance from home
# (home coordinates are only in docs/home.enc.json, encrypted, never in this public code).
near = [r for r in rows if score.near_herink(r)]
herink_rent = [r for r in near if r["offer"] == "rent"][:40]
herink_buy = [r for r in near if r["offer"] == "sale"][:40]
herink = herink_rent + herink_buy

# Photos: embed the first photo of every tile shown (top 10s and Near Herink) in the report
# itself, so it shows even if a listing site blocks outside images. Extra photos stay links.
import base64
cache = {}
for r in {id(r): r for r in rent_top + buy_top + herink}.values():
    urls = list(r.get("images") or [])
    if r["source"] == "iDNES Reality" and r.get("image"):
        urls.insert(0, r["image"])  # small card thumbnail; iDNES gallery photos are huge
    for u in urls[:2]:
        got = cache.get(u) or sources.get_bytes(u)
        if got:
            cache[u] = got
            r["photo"] = f"data:{got[0]};base64," + base64.b64encode(got[1]).decode()
            break
print("embedded photos:", sum(1 for r in rent_top + buy_top + herink if r.get("photo")))

summary = {
    "updated": today, "found": found, "checked": len(rows),
    "consider": sum(r["rec"] == "Consider" for r in rows), "new": sum(r["new"] for r in rows),
    "errors": errors, "sources": ["Sreality", "Bezrealitky", "iDNES Reality"],
}
(out_dir / "report.json").write_text(json.dumps({"meta": summary, "rent": {"top": rent_top, "more": rent_more}, "buy": {"top": buy_top, "more": buy_more}, "herink": {"rent": herink_rent, "buy": herink_buy}}, ensure_ascii=False, indent=1))
print(json.dumps(summary, ensure_ascii=False))
for r in rent_top + buy_top:
    print(r["score"], r["rec"], r["verdict"], r["concept"], r["zone"], r["title"], r["place"], r["price"], r["url"])
