#!/usr/bin/env python3
"""
Länder ohne amtliche Einzelpreise (Griechenland, Bulgarien, Westbalkan, Türkei, Moldau): Landesdurchschnitt in Euro
(cenoskop.si, wöchentlich) plus die Tankstellen aus OpenStreetMap. In Griechenland und der Türkei statt des
Landeswerts der Preis der Region (fuel_regional.py).

  avg-fuel.json        {"updated","source","prices":{"MK":{"e5":1.36,"diesel":1.43,"date":"2026-12-12"}, ...}}
  fuel-<ISO>.json.gz   dasselbe Format wie fuel_packs.py; jede Tankstelle trägt den Landesdurchschnitt, Zeitstempel leer

Aufruf: python tools/fuel_average.py <ausgabeordner>
"""
import datetime, gzip, html, json, os, re, sys, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fuel_regional, guard

sys.stdout.reconfigure(encoding="utf-8")

UA = "RoutenBegleiter-Daten (github.com/Kostasnik1/RoutenBegleiter-Daten)"
PRICES_URL = "https://cenoskop.si/fuel-prices-in-europe/"
SOURCE = "Landesdurchschnitt laut cenoskop.si; Tankstellen © OpenStreetMap-Mitwirkende"
COUNTRIES = {"Albania": "AL", "Bosnia and Herzegovina": "BA", "Kosovo": "XK", "Moldova": "MD", "Montenegro": "ME",
             "North Macedonia": "MK", "Serbia": "RS", "Turkey": "TR", "Greece": "GR", "Bulgaria": "BG"}
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]


def get(url, data=None, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=300) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            print("  Fehler", url, e, flush=True)
            time.sleep(20 * (i + 1))
    raise RuntimeError("nicht erreichbar: " + url)


def euro(cell):
    """'84,000 MKD (1,36 EUR)' oder '1,580 EUR' → Euro je Liter."""
    m = re.findall(r"(\d+,\d+)\s*EUR", cell)
    if not m:
        return None
    v = round(float(m[-1].replace(",", ".")), 3)
    return v if 0.8 < v < 3.5 else None


def parse_prices(page, today):
    out = {}
    for row in re.findall(r"<tr.*?</tr>", page, flags=re.S):
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                 for c in re.findall(r"<t[dh].*?</t[dh]>", row, flags=re.S)]
        if len(cells) < 5 or cells[0] not in COUNTRIES:
            continue
        m = re.match(r"(\d{1,2})\. (\d{1,2})\. (\d{4})", cells[4])
        if not m:
            continue
        date = datetime.date(int(m[3]), int(m[2]), int(m[1]))
        if (today - date).days > 21:      # veraltet: lieber keinen Preis als einen alten
            continue
        e5, diesel = euro(cells[1]), euro(cells[3])
        if e5 and diesel:
            out[COUNTRIES[cells[0]]] = {"e5": e5, "diesel": diesel, "date": date.isoformat()}
    return out


def stations(iso):
    q = f'[out:json][timeout:240];area["ISO3166-1"="{iso}"]["admin_level"="2"]->.a;nwr(area.a)["amenity"="fuel"];out center tags;'
    body = urllib.parse.urlencode({"data": q}).encode()
    for url in OVERPASS:
        try:
            els = json.loads(get(url, body, tries=2))["elements"]
            if els:
                return els
        except Exception as e:
            print(f"  {iso}: {e}", flush=True)
    return []


def rows(iso, els, price):
    out = []
    for el in els:
        c = el.get("center") or el
        if "lat" not in c:
            continue
        t = el.get("tags", {})
        if t.get("access") in ("private", "no"):
            continue
        brand = t.get("brand") or t.get("operator") or ""
        out.append([f"{iso}-{el['type'][0]}{el['id']}", round(c["lat"], 6), round(c["lon"], 6),
                    t.get("name:de") or t.get("name") or brand or "Tankstelle", brand, price["e5"], price["diesel"], None, ""])
    return out


def main(dst):
    os.makedirs(dst, exist_ok=True)
    prices = parse_prices(get(PRICES_URL), datetime.date.today())
    print("Preise:", prices, flush=True)
    if len(prices) < 4:
        sys.exit(f"nur {len(prices)} Länder gelesen – Format geändert?")
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    json.dump({"updated": now, "source": SOURCE, "prices": prices},
              open(os.path.join(dst, "avg-fuel.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    regional, regions = {}, {}
    try:
        regions = fuel_regional.load_regions()
    except Exception as e:
        print(f"Regionsgrenzen fehlen – {e}", flush=True)
    for iso, load in (("GR", lambda: fuel_regional.greece(get, datetime.date.today())),
                      ("TR", lambda: fuel_regional.turkey(get, datetime.date.today(), regions))):
        try:
            regional[iso] = load()
        except Exception as e:            # Quelle weg: dieses Land behält den Landesdurchschnitt
            print(f"{iso}: keine Regionalpreise – {e}", flush=True)
    for iso, price in prices.items():
        r = rows(iso, stations(iso), price)
        source = SOURCE
        if iso in regional:
            try:
                n = fuel_regional.apply(iso, r, regional[iso], regions)
                print(f"{iso}: {n} von {len(r)} Tankstellen mit Regionalpreis", flush=True)
                if n:
                    source = fuel_regional.SOURCE[iso]
            except Exception as e:  # das Paket bleibt, nur ohne (alle) Regionalpreise
                print(f"{iso}: Regionalpreise nicht zugeordnet – {e}", flush=True)
        ok, msg = guard.plausible(f"fuel-{iso}.json.gz", len(r), lambda d: len(d.get("s", [])))
        if len(r) < 50 or not ok:
            print(f"{iso}: nur {len(r)} Tankstellen ({msg}) – Paket nicht ersetzt", flush=True)
            continue
        with gzip.open(os.path.join(dst, f"fuel-{iso}.json.gz"), "wt", encoding="utf-8") as g:
            json.dump({"country": iso, "updated": now, "source": source, "s": r}, g, ensure_ascii=False, separators=(",", ":"))
        print(f"{iso}: {len(r)} Tankstellen", flush=True)
        time.sleep(10)                    # Overpass schonen


if __name__ == "__main__":
    main(*sys.argv[1:])
