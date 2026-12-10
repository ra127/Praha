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
uniq = [d for d in quick if score.zone(d)[0] == "ricany"] + [d for d in quick if score.zone(d)[0] != "ricany"][:220]
print("reading detail pages:", len(uniq))

rows = []
for i, d in enumerate(uniq):
    try:
        sources.DETAIL[d["source"]](d)
    except Exception as e:
        print("  detail failed:", d["url"], e)
    if score.zone(d)[0] == "other":
        continue
    k = key(d)
    first = state[k]
    j = score.judge(d, "" if baseline else first, today)
    d.update(j, first_seen=first, description=d["description"][:400])
    rows.append(d)

rows.sort(key=lambda r: -r["score"])
active = {key(d) for d in listings}
state = {k: v for k, v in state.items() if k in active}  # forget listings that are gone
state_file.write_text(json.dumps(state, indent=0, sort_keys=True))

# Top 10 mixes both ideas: the best 6 for burger / delivery and the best 4 for brunch in
# the Říčany area, topped up from the other list when one idea has too few good places.
burger = [r for r in rows if r["concept"] == "burger"]
brunch = [r for r in rows if r["concept"] == "brunch"]
nb = min(4, len(brunch))
top = sorted(burger[:10 - nb] + brunch[:nb], key=lambda r: -r["score"])
top_ids = {id(r) for r in top}
others = [r for r in rows if id(r) not in top_ids][:60]
summary = {
    "updated": today, "found": found, "checked": len(rows),
    "consider": sum(r["rec"] == "Consider" for r in rows), "new": sum(r["new"] for r in rows),
    "errors": errors, "sources": ["Sreality", "Bezrealitky", "iDNES Reality"],
}
(out_dir / "report.json").write_text(json.dumps({"meta": summary, "top": top, "others": others}, ensure_ascii=False, indent=1))
print(json.dumps(summary, ensure_ascii=False))
for r in top:
    print(r["score"], r["rec"], r["verdict"], r["concept"], r["zone"], r["title"], r["place"], r["price"], r["url"])
