"""Rules that turn a listing into a score, a Consider / Ignore call and a short judgment.

Two business ideas are scored, and each listing is matched to the one it fits best:
  burger   halal burger / Tunisian fast food that lives on delivery (Prague, malls best)
  brunch   brunch and coffee only, Gabi Coffee style, in Říčany and the villages around
           it, where guests drive, so parking matters
A bare garage or empty unit counts too: it is a blank shell you fit out and brand yourself.
Prices are compared with rough local benchmarks (CZK) that are easy to edit below.
"""
import math, re

MALLS = {  # name: (lat, lon)
    "Westfield Chodov": (50.0318, 14.4910), "Centrum Černý Most": (50.1077, 14.5789),
    "Galerie Harfa": (50.1047, 14.4960), "Palladium": (50.0893, 14.4291),
    "Nový Smíchov": (50.0727, 14.4026), "Arkády Pankrác": (50.0511, 14.4397),
    "OC Letňany": (50.1295, 14.5153), "Metropole Zličín": (50.0534, 14.2905),
    "Galerie Butovice": (50.0510, 14.3532), "OC Šestka": (50.1012, 14.2783),
    "Galerie Fénix": (50.1101, 14.4999), "Atrium Flora": (50.0781, 14.4614),
    "OC Eden": (50.0671, 14.4771), "Europark Štěrboholy": (50.0703, 14.5562),
    "Park Hostivař": (50.0486, 14.5262), "Centrum Chodov": (50.0318, 14.4910),
}
MALL_WORDS = r"(?i:obchodní(m|ho)? centr|nákupní(m|ho)? centr|food ?court|westfield|palladium|galerie harfa|arkády pankrác|centrum černý most)|\bOC [A-ZČŘŠŽ]"
RICANY = (49.9917, 14.6543)
RICANY_KM = 13
CENTRE = (50.0870, 14.4210)
HERINK = (49.9667, 14.5750)  # Rabah's own area; gets its own tab
HERINK_KM = 8
HERINK_TOWNS = ("Herink", "Říčany", "Kuří", "Pacov", "Nupaky", "Čestlice", "Průhonice", "Modletice", "Dobřejovice",
                "Popovičky", "Jesenice", "Osnice", "Kolovraty", "Uhříněves", "Benice", "Lipany", "Křeslice",
                "Petrovice", "Šeberov", "Újezd", "Kunice", "Strančice", "Světice", "Radošovice", "Voděrádky")

# Rough market benchmarks, CZK. Rent is per m² per month; sale is per m²; garages per unit.
BENCH = {
    ("rent", "centre"): 800, ("rent", "prague"): 420, ("rent", "mall"): 900, ("rent", "ricany"): 260,
    ("sale", "centre"): 120000, ("sale", "prague"): 80000, ("sale", "mall"): 90000, ("sale", "ricany"): 55000,
    ("garage_sale", "prague"): 750000, ("garage_sale", "ricany"): 450000,
    ("garage_rent", "prague"): 3500, ("garage_rent", "ricany"): 2200,
}

GASTRO = r"gastro|restaura|bistro|kavár|kavar|café|cafe|fast ?food|vzduchotechni|digesto|odsáv|odtah|kuchyň|kuchyn|lapol|výdejn|rychlé občerstv"
NOT_HALAL = r"\b(bar|pivnic\w*|hosp(oda|ůdk)\w*|herna|herny|kasino|casino|vinárn\w*|vinoték\w*|night ?club|noční klub|erotic\w*|nevěstin\w*|sázk\w*|tipsport|řeznictv\w*|uzenin\w*)\b"
PARKING = r"parkov|parking|stání|parkoviště|zpevněn"
RICANY_TOWNS = ("Říčany", "Mukařov", "Strančice", "Velké Popovice", "Kostelec u Křížků", "Svojetice",
                "Struhařov", "Mnichovice", "Sulice", "Nupaky", "Kamenice", "Jesenice", "Průhonice",
                "Čestlice", "Modletice", "Popovičky", "Světice", "Tehovec", "Louňovice", "Křenice",
                "Klokočná", "Kuří", "Pacov", "Radošovice", "Voděrádky", "Babice", "Doubek", "Úvaly")


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def zone(d):
    """Return (zone, mall name or '', km to Říčany or None). Zone is mall/centre/prague/ricany/other."""
    text = f"{d['title']} {d['place']} {d['description'][:600]}"
    if d["lat"] and d["lon"]:
        p = (d["lat"], d["lon"])
        mall = min(MALLS, key=lambda m: km(p, MALLS[m]))
        dr = km(p, RICANY)
        if km(p, MALLS[mall]) < 0.35:
            return "mall", mall, dr
        if dr <= RICANY_KM and d["lat"] < 50.03 and "Praha" not in d["place"]:
            return "ricany", "", dr
        if "Praha" in d["place"] or km(p, CENTRE) < 11:
            return ("centre" if km(p, CENTRE) < 1.8 else "prague"), "", dr
        return "other", "", dr
    if re.search(MALL_WORDS, text) and "Praha" in d["place"]:
        return "mall", "", None
    if any(t in d["place"] for t in RICANY_TOWNS):
        return "ricany", "", None
    if re.search(r"Praha [12]\b", d["place"]):
        return "centre", "", None
    if "Praha" in d["place"] and "okres" not in d["place"]:
        return "prague", "", None
    return "other", "", None


def prefilter(d):
    """Cheap checks before fetching the detail page."""
    z = zone(d)[0]
    if z == "other" or not d["price"]:
        return False
    a, p = d["area"], d["price"]
    if d["kind"] == "garage":
        return (a or 18) >= 12 and (p <= 2_500_000 if d["offer"] == "sale" else p <= 15000)
    if a and not (18 <= a <= 450):
        return False
    return p <= 250_000 if d["offer"] == "rent" else p <= 30_000_000


def judge(d, first_seen, today):
    z, mall, dr = zone(d)
    text = f"{d['title']} {d['description']}"
    gastro = bool(re.search(GASTRO, text, re.I))
    haram = re.search(NOT_HALAL, text, re.I)
    parking = d["parking"] or bool(re.search(PARKING, d["description"], re.I)) or d["kind"] == "garage"
    a, p, offer = d["area"], d["price"], d["offer"]
    ground = d.get("floor") in (0, 1) or bool(re.search(r"přízem|1\.\s*NP|parter|výloh", text, re.I))

    concept = "brunch" if z == "ricany" else "burger"
    fit, why = 0, []
    if d["kind"] == "garage":
        fit = 18 if concept == "brunch" else 14
        why.append("blank garage shell: you build and brand it yourself, but you need the building office to approve a change of use to food service"
                   if concept == "brunch" else "garage as a delivery-only dark kitchen; needs a change of use, ventilation and water")
    else:
        lo, hi = (35, 140) if concept == "burger" else (50, 200)
        if a and lo <= a <= hi:
            fit += 22
        elif a:
            fit += 10
            why.append(f"{a} m² is {'small' if a < lo else 'large'} for this idea")
        else:
            fit += 12
        if d["kind"] == "restaurant" or gastro:
            fit += 12
            why.append("already set up for food (kitchen or extraction mentioned)")
        if ground:
            fit += 6
    loc = {"mall": 25, "centre": 15, "prague": 14, "ricany": 20}.get(z, 0)
    if z == "prague" and d.get("metro_m") is not None and d["metro_m"] < 600:
        loc += 5
    if z == "ricany" and dr is not None and dr < 3:
        loc += 5
    if z == "mall":
        why.append(f"in or next to {mall or 'a shopping centre'}: steady footfall")

    # price against the benchmark
    if d["kind"] == "garage":
        bench = BENCH[(f"garage_{offer}", "ricany" if z == "ricany" else "prague")]
        ratio = p / bench
    elif a:
        bench = BENCH[(offer, z)]
        ratio = (p / a) / bench
    else:
        ratio = None
    if ratio is None:
        price_pts, price_txt = 8, "price per m² unknown"
    elif ratio <= 0.8:
        price_pts, price_txt = 20, "priced well below the area average"
    elif ratio <= 1.05:
        price_pts, price_txt = 14, "fair price for the area"
    elif ratio <= 1.35:
        price_pts, price_txt = 7, "a bit above the area average"
    else:
        price_pts, price_txt = 0, "expensive for the area"

    extra = 0
    if parking:
        extra += 6 if concept == "brunch" else 2
    elif concept == "brunch":
        why.append("no parking mentioned, check it on site")
        extra -= 6
    if re.search(r"odstupn", d["description"], re.I):
        why.append("key money (odstupné) asked on top of the price")
        extra -= 3
    if concept == "burger" and offer == "sale" and p > 15_000_000:
        extra -= 6
        why.append("large capital outlay for a delivery shop")
    new = (d.get("published") and d["published"] >= today_minus(today, 7)) or (first_seen and first_seen >= today_minus(today, 6))
    fresh = 5 if new else 0

    score = fit + loc + price_pts + extra + fresh
    if haram:
        score -= 30
        why.insert(0, f"listed as or near a \"{haram.group(0)}\" (alcohol, gambling or pork): only if you take the bare space and drop that use")
    score = max(0, min(100, score))
    consider = score >= 55 and not haram
    suspect = price_suspect(d)
    if suspect:
        why.append(suspect)
        score = max(0, score - 15)
    good = consider and ratio is not None and ratio <= 1.05 and not suspect
    verdict = ("Good buy" if good else "Not a good buy") if offer == "sale" else ("Good deal" if good else "Not a good deal")
    # One decision per tile: green = fits and fair price, amber = fits but check price or a caveat, grey = skip.
    decision = "Ignore" if not consider else (("Good buy" if offer == "sale" else "Good deal") if good else "Consider")
    why.insert(0, price_txt)
    return dict(concept=concept, zone=z, mall=mall, km_ricany=round(dr, 1) if dr is not None else None,
                score=score, rec="Consider" if consider else "Ignore", verdict=verdict, decision=decision,
                value_pct=round((ratio - 1) * 100) if ratio else None, food_ready=gastro or d["kind"] == "restaurant",
                parking=bool(parking), gastro=gastro, new=bool(new),
                price_ratio=round(ratio, 2) if ratio else None, why="; ".join(why[:4]) + ".")


def today_minus(today, days):
    from datetime import date, timedelta
    return (date.fromisoformat(today) - timedelta(days=days)).isoformat()


# ---------------------------------------------------------------- English titles
KIND_EN = {"shop": "Shop", "restaurant": "Restaurant", "garage": "Garage", "other": "Commercial unit"}


def title_en(d):
    """Build a short English title from the facts, e.g. 'Shop for rent, 86 m², Smíchov, Prague'."""
    t = d["title"].lower()
    kind = KIND_EN.get(d["kind"], "Commercial unit")
    if d["kind"] == "other" or "nebytov" in t:
        kind = "Commercial unit"
    if re.search(r"kavár|kavar|café|cafe|bistro", d["title"] + d["description"][:300], re.I) and d["kind"] != "garage":
        kind = "Café / bistro space" if d["kind"] != "restaurant" else "Restaurant / café"
    parts = [f"{kind} for {'rent' if d['offer'] == 'rent' else 'sale'}"]
    if d["area"]:
        parts.append(f"{d['area']} m²")
    parts.append(place_en(d["place"]))
    return ", ".join(p for p in parts if p)


def place_en(place):
    """'Karla Engliše, Smíchov, Praha' -> 'Smíchov, Prague'; 'Průhonická, Čestlice, okres Praha-východ' -> 'Čestlice'."""
    bits = [b.strip() for b in re.split(r",| - ", place or "") if b.strip()]
    bits = [b for b in bits if not b.startswith("okres")]
    if len(bits) >= 2:
        bits = bits[1:]  # drop the street
    seen, out = set(), []
    for b in bits:
        b = re.sub(r"^Praha\b", "Prague", b)
        if b not in seen:
            seen.add(b)
            out.append(b)
    out = [b for b in out if b != "Prague"][-1:] + (["Prague"] if "Prague" in out else [])
    return ", ".join(out)


HOME = r"\b(byt|bytu|byty|bytov\w*|apartmán\w*|rodinn\w* dům|rodinného domu|garsoni\w*|\d\+(kk|1))\b"


def is_home(d):
    """Flats and houses are out: Rabah wants shops, commercial units and garages only."""
    return bool(re.search(HOME, d["title"], re.I)) or (
        d["kind"] == "other" and bool(re.search(r"k bydlení|obytn", d["description"][:500], re.I)))


def price_suspect(d):
    """A sale below ~20,000 CZK/m² in Prague (12,000 elsewhere) is rarely the real price:
    usually key money for a lease, a share, or a mistyped rent. Never call that a good buy."""
    if d["offer"] != "sale" or d["kind"] == "garage" or not d["area"] or not d["price"]:
        return ""
    floor = 20000 if "Praha" in (d.get("title_cz", "") + d["place"]) else 12000
    if d["price"] / d["area"] < floor:
        return "price looks too low for a purchase: probably key money for a lease or a typo, check the ad"
    return ""


def near_herink(d):
    if d["lat"] and d["lon"]:
        return km((d["lat"], d["lon"]), HERINK) <= HERINK_KM
    return any(t in d["place"] for t in HERINK_TOWNS)
