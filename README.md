# Praha

A weekly list of places to rent or buy for a halal food business in and around Prague:

- a **halal burger / Tunisian fast-food** shop that lives on delivery (Prague, shopping centres best), or
- a **brunch and coffee** spot in the Říčany area, where guests drive in, so parking matters.

Shops, restaurants, empty units and garages (a blank shell to fit out and brand yourself) all count. No alcohol, no pork. Every Sunday the crawler reads the listing sites, scores each place, and publishes a top 10 with a **Consider / Ignore** call, a **Good buy / Not a good buy** judgment (Good deal for rentals), and a **New** label or the date it was listed.

Site: https://ra127.github.io/Praha/ (locked with the same passphrase as the [2027 investments dashboard](https://github.com/ra127/2027)).

Information only, not financial advice.

## How it runs

```
 Sunday 17:00 UTC (GitHub Actions, free)          .github/workflows/weekly.yml
        │
        ▼
 crawler/crawl.py ──reads──► Sreality      (public JSON search + listing pages)
        │         ──reads──► Bezrealitky   (public listing pages)
        │         ──reads──► iDNES Reality (public listing pages)
        │
        │  crawler/sources.py   one fetcher per site, all return the same fields
        │  crawler/score.py     zones, benchmarks, halal check, score → Consider / Ignore
        ▼
 out/report.json  (plain, never committed)
        │
        ▼
 tools/build.py ── encrypts with docs/keys.json (public key) ──► docs/data.enc.json
        │
        ▼
 bot commits docs/data.enc.json + state/seen.json to main
        │
        ▼
 GitHub Pages serves docs/ ──► docs/index.html asks for the passphrase,
                               unlocks the private key in keys.json, decrypts in the browser
```

| Part | Where | What it does |
|---|---|---|
| Schedule | `.github/workflows/weekly.yml` | Runs every Sunday at 17:00 UTC (18:00 Prague in winter), or on demand from the Actions tab ("Run workflow"). |
| Fetchers | `crawler/sources.py` | Sreality: shops (28), restaurants (30), other commercial (32), garages (34), rent and sale, Prague and Central Bohemia. Bezrealitky: commercial units and garages. iDNES: shops and restaurants in Prague and Praha-východ. Detail pages are read only for listings that pass a quick filter. |
| Scoring | `crawler/score.py` | Puts each place in a zone (shopping centre, central Prague, rest of Prague, Říčany area), matches it to the burger or brunch idea, compares the price with rough area averages, and flags bars, pubs, gambling and pork butchers. Benchmarks and the mall list are at the top of the file. |
| Memory | `state/seen.json` | Hashed listing ids with the date each was first seen, so "New" works week to week. No addresses or prices. |
| Lock | `tools/build.py`, `docs/crypto.js`, `docs/keys.json` | Same scheme as the 2027 dashboard: each week a fresh AES key encrypts the report and is wrapped with an RSA public key. Only the passphrase unlocks the private key, so the weekly run needs no secret. |
| Site | `docs/` | Plain HTML and JS on GitHub Pages (Settings → Pages → branch `main`, folder `/docs`). |

**What Claude does:** Claude wrote and maintains the crawler, the scoring rules and the site. The weekly run itself is plain GitHub Actions with no AI step; the judgments come from the rules in `crawler/score.py`. To change what counts as a good place (sizes, zones, prices), edit that file or ask Claude.

## Run it by hand

```
pip install cryptography
python3 crawler/crawl.py out state/seen.json   # prints the top 10
python3 tools/build.py out docs                # writes docs/data.enc.json
```
