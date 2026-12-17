"""
Regionalpreise für Griechenland und die Türkei (besser als ein Landeswert; kein Preis je Tankstelle).
  GR  Tagesdurchschnitt je Präfektur aus den Berichten des Entwicklungsministeriums (github.com/despotak/greek-fuel-prices)
  TR  Preisliste von Petrol Ofisi je Provinz (Lira), Umrechnung mit dem EZB-Kurs
Die Tankstelle wird über die Regionsgrenze (tools/regions.json.gz) zugeordnet.
"""
import datetime, gzip, json, os, re

GR_URL = "https://despotak.github.io/greek-fuel-prices/data/agents/latest.json"
TR_URL = "https://www.petrolofisi.com.tr/akaryakit-fiyatlari"
ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
# steht im Paket und wird so in der App angezeigt – nur, wenn wirklich Regionalpreise drin sind
SOURCE = {"GR": "Durchschnitt je Präfektur (Entwicklungsministerium, über github.com/despotak), Tankstellen © OpenStreetMap",
          "TR": "Preis je Provinz (Petrol Ofisi), Tankstellen © OpenStreetMap"}

# NUTS-3 → Präfekturen der griechischen Statistik (bei zusammengefassten Gebieten der Mittelwert)
GR_AREAS = {
    "EL301": "attiki", "EL302": "attiki", "EL303": "attiki", "EL304": "attiki", "EL305": "attiki", "EL306": "attiki", "EL307": "attiki",
    "EL411": "lesvos", "EL412": "samos", "EL413": "chios", "EL421": "dodekanisa", "EL422": "kyklades",
    "EL431": "irakleio", "EL432": "lasithi", "EL433": "rethymno", "EL434": "chania",
    "EL511": "evros", "EL512": "xanthi", "EL513": "rodopi", "EL514": "drama", "EL515": "kavala",
    "EL521": "imathia", "EL522": "thessaloniki", "EL523": "kilkis", "EL524": "pella", "EL525": "pieria", "EL526": "serres", "EL527": "chalkidiki",
    "EL531": "grevena kozani", "EL532": "kastoria", "EL533": "florina",
    "EL541": "arta preveza", "EL542": "thesprotia", "EL543": "ioannina",
    "EL611": "karditsa trikala", "EL612": "larisa", "EL613": "magnisia",
    "EL621": "zakynthos", "EL622": "kerkyra", "EL623": "kefallinia", "EL624": "lefkada",
    "EL631": "aitoloakarnania", "EL632": "achaia", "EL633": "ileia",
    "EL641": "viotia", "EL642": "evvoia", "EL643": "evrytania", "EL644": "fthiotida", "EL645": "fokida",
    "EL651": "argolida arkadia", "EL652": "korinthia", "EL653": "lakonia messinia",
}


def plain(name):
    """Türkische Namen vergleichbar machen: „Tekirdağ“ → TEKIRDAG."""
    return name.translate(str.maketrans("İIıŞşĞğÇçÖöÜüÂâ", "IIiSsGgCcOoUuAa")).upper()


def ok(v):
    return 0.8 < v < 3.5


def greece(get, today):
    d = json.loads(get(GR_URL))
    if (today - datetime.date.fromisoformat(d["date"])).days > 6:
        raise RuntimeError("Griechenland: Daten veraltet (" + d["date"] + ")")
    out = {}
    for nuts, names in GR_AREAS.items():
        a = [d["areas"].get(n, {}) for n in names.split()]
        e5 = [x["unleaded95"] for x in a if x.get("unleaded95")]
        diesel = [x["diesel"] for x in a if x.get("diesel")]
        if e5 and diesel:
            p = (round(sum(e5) / len(e5), 3), round(sum(diesel) / len(diesel), 3))
            if ok(p[0]) and ok(p[1]):
                out[nuts] = p
    if missing := [n for n in GR_AREAS if n not in out]:
        print("GR ohne Regionalpreis:", " ".join(missing), flush=True)
    if len(out) < 45:
        raise RuntimeError(f"Griechenland: nur {len(out)} Gebiete gelesen")
    return out


def turkey(get, today, regions):
    fx = get(ECB_URL)
    day = datetime.date.fromisoformat(re.search(r"time=['\"]([\d-]+)", fx)[1])
    rate = float(re.search(r"currency=['\"]TRY['\"] rate=['\"]([\d.]+)", fx)[1])
    if (today - day).days > 6:
        raise RuntimeError("EZB-Kurs veraltet")
    rows = {}
    page = get(TR_URL)
    head = [plain(h.strip()) for h in re.findall(r"<th[^>]*>([^<]*)</th>", page)[:3]]
    if len(head) < 3 or "KURSUNSUZ 95" not in head[1] or "DIESEL" not in head[2]:
        raise RuntimeError(f"Türkei: Spalten der Preisliste geändert {head}")
    for name, body in re.findall(r'data-disctrict-name="([^"]+)">(.*?)</tr>', page, flags=re.S):
        v = re.findall(r'<span class="with-tax">\s*([\d.,]+)', body)
        if len(v) >= 2:
            e5, diesel = round(float(v[0].replace(",", ".")) / rate, 3), round(float(v[1].replace(",", ".")) / rate, 3)
            if ok(e5) and ok(diesel):
                rows[plain(name)] = (e5, diesel)
    rows.setdefault("AFYONKARAHISAR", rows.get("AFYON"))
    europe, asia = rows.get("ISTANBUL (AVRUPA)"), rows.get("ISTANBUL (ANADOLU)")
    if europe and asia:
        rows["ISTANBUL"] = europe      # die Route kommt von Europa; Unterschied nur wenige Cent
    out = {nuts: rows[plain(r["name"])] for nuts, r in regions.items() if nuts.startswith("TR") and rows.get(plain(r["name"]))}
    if len(out) < 75:
        raise RuntimeError(f"Türkei: nur {len(out)} Provinzen gelesen")
    return out


def inside(lon, lat, rings):
    hit = False
    for ring in rings:
        j = ring[-1]
        for i in ring:
            if (i[1] > lat) != (j[1] > lat) and lon < (j[0] - i[0]) * (lat - i[1]) / (j[1] - i[1]) + i[0]:
                hit = not hit
            j = i
    return hit


def load_regions():
    with gzip.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "regions.json.gz"), "rt", encoding="utf-8") as g:
        return json.load(g)["regions"]


def apply(iso, rows, prices, regions):
    """Setzt in den Zeilen [id, lat, lon, name, marke, e5, diesel, …] den Regionalpreis; ohne Treffer bleibt der Landeswert."""
    prefix = {"GR": "EL", "TR": "TR"}[iso]
    areas = []
    for nuts, r in regions.items():
        if nuts.startswith(prefix) and nuts in prices:
            xs = [p[0] for ring in r["rings"] for p in ring]
            ys = [p[1] for ring in r["rings"] for p in ring]
            areas.append((min(xs), max(xs), min(ys), max(ys), r["rings"], prices[nuts]))
    hits = 0
    for row in rows:
        lat, lon = row[1], row[2]
        for x0, x1, y0, y1, rings, p in areas:
            if x0 <= lon <= x1 and y0 <= lat <= y1 and inside(lon, lat, rings):
                row[5], row[6] = p
                hits += 1
                break
    return hits
