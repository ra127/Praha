"""Fetch listings from Sreality, Bezrealitky and iDNES Reality.

Each source returns plain dicts with the same keys (see `blank()`), so the scoring
step does not care where a listing came from. Only public listing pages are read,
slowly (one request at a time with a pause), like a person browsing.
"""
import html, json, re, time, urllib.request, urllib.error
from datetime import datetime, timezone

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
PAUSE = 0.7


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "cs,en;q=0.8"})
            with urllib.request.urlopen(req, timeout=30) as r:
                time.sleep(PAUSE)
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return None
            err = e
        except Exception as e:  # network hiccup: wait and retry
            err = e
        time.sleep(3 * (i + 1))
    print("  fetch failed:", url, err)
    return None


def get_bytes(url, limit=200_000):
    """Download a photo (small sizes only), for embedding in the locked report."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://www.sreality.cz/"})
        with urllib.request.urlopen(req, timeout=20) as r:
            ctype = r.headers.get("Content-Type", "").split(";")[0]
            data = r.read(limit + 1)
            time.sleep(0.2)
            return (ctype, data) if ctype.startswith("image/") and len(data) <= limit else None
    except Exception:
        return None


def next_data(page):
    m = page and re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    return json.loads(m.group(1)) if m else None


def blank(**kw):
    d = dict(source="", id="", url="", title="", kind="", offer="", price=None, price_note="",
             area=None, lat=None, lon=None, place="", published=None, description="",
             parking=None, metro_m=None, image="", images=None)
    d.update(kw)
    return d


def area_from(text):
    m = re.search(r"(\d[\d\s ]*)\s*m²", text or "")
    return int(re.sub(r"\D", "", m.group(1))) if m else None


# ---------------------------------------------------------------- Sreality
# category_main_cb 4 = commercial, 5 = other; sub 28 shop, 30 restaurant, 32 other commercial,
# 34 garage. category_type_cb 1 = sale, 2 = rent. Region 10 = Prague, 11 = Central Bohemia.
SREALITY_SEARCHES = [(4, 28), (4, 30), (4, 32), (5, 34)]
KIND = {28: "shop", 30: "restaurant", 32: "other", 34: "garage"}
SEO_SUB = {28: "obchodni-prostor", 30: "restaurace", 32: "ostatni-komercni-prostory", 34: "garaz"}  # detail URLs 404 without it


def sreality_search(regions=(10, 11)):
    out = []
    for main, sub in SREALITY_SEARCHES:
        for typ in (1, 2):
            for reg in regions:
                offset = 0
                while True:
                    url = (f"https://www.sreality.cz/api/v1/estates/search?category_main_cb={main}"
                           f"&category_type_cb={typ}&category_sub_cb={sub}&locality_region_id={reg}"
                           f"&limit=200&offset={offset}&sort=-date")
                    page = get(url)
                    if not page:
                        break
                    j = json.loads(page)
                    res = j.get("results") or []
                    for r in res:
                        out.append(sreality_row(r, sub, typ))
                    offset += len(res)
                    if not res or offset >= (j.get("pagination") or {}).get("total", 0) or offset >= 1000:
                        break
    print("sreality:", len(out))
    return out


def sreality_row(r, sub, typ):
    loc = r.get("locality") or {}
    price, unit = r.get("price_summary_czk") or r.get("price_czk"), (r.get("price_summary_unit_cb") or {}).get("name", "")
    if price and "rok" in unit:  # yearly rent → monthly
        price = price / 12
    place = ", ".join(x for x in [loc.get("street"), loc.get("citypart") or loc.get("ward"), loc.get("city") or loc.get("municipality")] if x)
    seo_type = "prodej" if typ == 1 else "pronajem"
    seo_main = "ostatni" if sub == 34 else "komercni"
    imgs = r.get("advert_images") or []
    return blank(source="Sreality", id=str(r["hash_id"]), kind=KIND[sub], offer="sale" if typ == 1 else "rent",
                 url=f"https://www.sreality.cz/detail/{seo_type}/{seo_main}/{SEO_SUB[sub]}/x/{r['hash_id']}",
                 title=re.sub(r"\s+", " ", r.get("advert_name", "")), price=price or None, price_note=unit,
                 area=area_from(r.get("advert_name")), lat=loc.get("gps_lat"), lon=loc.get("gps_lon"),
                 place=place, metro_m=r.get("poi_metro_distance"),
                 image=("https:" + imgs[0]) if imgs else "")


def sreality_detail(d):
    nd = next_data(get(d["url"]))
    if not nd:
        return
    for q in nd["props"]["pageProps"].get("dehydratedState", {}).get("queries", []):
        if q.get("queryKey", [None])[0] == "estate":
            e = q["state"].get("data") or {}
            p = e.get("params") or {}
            d["description"] = e.get("description") or ""
            d["images"] = ["https:" + i["url"] + "?fl=res,400,400,1|shr,,20|webp,60" for i in (e.get("images") or [])[:3] if i.get("url")]
            d["published"] = p.get("since") or p.get("edited")
            d["area"] = p.get("usableArea") or p.get("floorArea") or d["area"]
            if p.get("parkingLots") or p.get("parking") or p.get("garage"):
                d["parking"] = True
            d["floor"] = p.get("floorNumber")


# ---------------------------------------------------------------- Bezrealitky
BEZ_PATHS = [(o, e, r) for o in ("pronajem", "prodej") for e in ("nebytovy-prostor", "garaz")
             for r in ("praha", "stredocesky-kraj")]
BEZ_KIND = {"NEBYTOVY_PROSTOR": "shop", "GARAZ": "garage"}


def bezrealitky_search():
    out, seen = [], set()
    for offer, estate, region in BEZ_PATHS:
        for page_no in range(1, 15):
            nd = next_data(get(f"https://www.bezrealitky.cz/vypis/nabidka-{offer}/{estate}/{region}?page={page_no}"))
            if not nd:
                break
            cache = nd["props"]["pageProps"].get("apolloCache", {})
            ads = [v for k, v in cache.items() if k.startswith("Advert:")]
            fresh = [a for a in ads if a["id"] not in seen]
            if not fresh:
                break
            for a in fresh:
                seen.add(a["id"])
                g = a.get("gps") or {}
                title = next((v for k, v in a.items() if k.startswith("imageAltText")), "")
                place = next((v for k, v in a.items() if k.startswith("address")), "")
                price = a.get("price") or None
                if price and a.get("offerType") == "PRONAJEM":
                    price += a.get("charges") or 0
                refs = next((v for k, v in a.items() if k.startswith("publicImages")), []) or []
                imgs = [next((v for k, v in cache.get(r.get("__ref", ""), {}).items() if k.startswith("url")), None) for r in refs]
                out.append(blank(source="Bezrealitky", id=a["id"], images=[i for i in imgs if i][:3], kind=BEZ_KIND.get(a.get("estateType"), "other"),
                                 offer="rent" if a.get("offerType") == "PRONAJEM" else "sale",
                                 url=f"https://www.bezrealitky.cz/nemovitosti-byty-domy/{a['uri']}",
                                 title=title, price=price, price_note="za měsíc vč. poplatků" if offer == "pronajem" else "",
                                 area=a.get("surface"), lat=g.get("lat"), lon=g.get("lng"), place=place))
    print("bezrealitky:", len(out))
    return out


def bezrealitky_detail(d):
    nd = next_data(get(d["url"]))
    if not nd:
        return
    a = nd["props"]["pageProps"].get("apolloCache", {}).get(f"Advert:{d['id']}", {})
    d["description"] = a.get("description") or ""
    if not d.get("images"):
        refs = next((v for k, v in a.items() if k.startswith("publicImages")), []) or []
        cache = nd["props"]["pageProps"].get("apolloCache", {})
        d["images"] = [u for u in (next((v for k, v in cache.get(r.get("__ref", ""), {}).items() if k.startswith("url")), None) for r in refs) if u][:3]
    if a.get("datePosted"):
        d["published"] = datetime.fromtimestamp(a["datePosted"], timezone.utc).strftime("%Y-%m-%d")
    if a.get("parking") or a.get("garage"):
        d["parking"] = True
    d["floor"] = a.get("etage")


# ---------------------------------------------------------------- iDNES Reality
IDNES_PATHS = [(o, c, r) for o in ("pronajem", "prodej") for c in ("obchody", "restaurace")
               for r in ("praha", "praha-vychod")]


def idnes_search():
    out = []
    for offer, cat, region in IDNES_PATHS:
        for page_no in range(1, 8):
            page = get(f"https://reality.idnes.cz/s/{offer}/komercni-nemovitosti/{cat}/{region}/?page={page_no}")
            if not page:
                break
            items = re.findall(r'<div class="c-products__item[^"]*">(.*?)(?=<div class="c-products__item|<div class="paginat|$)', page, re.S)
            got = 0
            for it in items:
                m = re.search(r'href="(https://reality\.idnes\.cz/detail/[^"]+/([0-9a-f]{24})/)"', it)
                if not m:
                    continue
                got += 1
                txt = lambda cls, end: html.unescape(re.sub(r"<[^>]+>|\s+", " ", (re.search(rf'class="{cls}"[^>]*>(.*?)</{end}>', it, re.S) or [None, ""])[1])).strip()
                title, place = txt("c-products__title", "h2"), txt("c-products__info", "p")
                pm = re.search(r'c-products__price"[^>]*>\s*<strong>([^<]*)', it)
                ptxt = html.unescape(pm.group(1)) if pm else ""
                digits = re.sub(r"\D", "", ptxt.split("Kč")[0]) if "Kč" in ptxt else ""
                img = re.search(r'data-src="([^"]+)"', it)
                out.append(blank(source="iDNES Reality", id=m.group(2), url=m.group(1), title=re.sub(r"\s+", " ", title).capitalize(),
                                 kind="restaurant" if cat == "restaurace" else "shop",
                                 offer="rent" if offer == "pronajem" else "sale",
                                 price=int(digits) if digits else None, price_note=ptxt,
                                 area=area_from(title), place=place, image=img.group(1) if img else ""))
            if got < 10:
                break
    print("idnes:", len(out))
    return out


def idnes_detail(d):
    page = get(d["url"])
    if not page:
        return
    m = re.search(r'<div class="b-desc[^"]*"[^>]*>(.*?)</div>', page, re.S)
    if m:
        d["description"] = html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).strip()
    d["images"] = re.findall(r'href="(https://sta-reality[^"]+)"[^>]*data-fancybox="images"', page)[:3]
    # iDNES shows no map coordinates, so location is judged from the address text.
    facts = {re.sub(r"<[^>]+>|\s+", " ", k).strip(): html.unescape(re.sub(r"<[^>]+>|\s+", " ", v)).strip()
             for k, v in re.findall(r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", page, re.S)}
    a = re.sub(r"\D", "", facts.get("Užitná plocha", "").split("m")[0])
    if a:
        d["area"] = int(a)
    if "Parkování" in facts and not re.search(r"\bne\b", facts["Parkování"]):
        d["parking"] = True
    if "přízemí" in facts.get("Podlaží umístění", ""):
        d["floor"] = 1


DETAIL = {"Sreality": sreality_detail, "Bezrealitky": bezrealitky_detail, "iDNES Reality": idnes_detail}
