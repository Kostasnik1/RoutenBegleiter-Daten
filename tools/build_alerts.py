"""
MeteoAlarm-Warnungen vorfiltern → alerts-<land>.json.gz (je Land eine kleine Datei)

Die Original-Feeds von MeteoAlarm sind riesig (Deutschland ~13 MB, Schweiz ~15 MB, ohne Komprimierung). Die App braucht nur
Warnungen ab Stufe gelb, noch nicht abgelaufen. Dieses Skript lädt die Feeds, behält nur das, was die App liest, und schreibt je Land
eine Datei von meist wenigen KB.

Format: {"v":1,"updated":ISO,"c":"AT","w":[{"id","a":[Gebiete],"l":Stufe,"e":Ereignis,"h":Titel,"d":Text,"o":Beginn,"x":Ende}]}
Auswahl der Sprachversion wie in der App: Deutsch, sonst Englisch, sonst die erste. Abgesagte (Cancel) fallen weg.

Aufruf: python tools/build_alerts.py OUTDIR
"""
import datetime, gzip, json, os, sys, urllib.request

UA = "RoutenBegleiter-Daten (github.com/" + os.environ.get("GITHUB_REPOSITORY", "Kostasnik1/RoutenBegleiter-Daten") + ")"
BASE = "https://feeds.meteoalarm.org/api/v1/warnings/feeds-"
SLUG = {
    "AT": "austria", "BE": "belgium", "BA": "bosnia-herzegovina", "BG": "bulgaria", "HR": "croatia", "CY": "cyprus",
    "CZ": "czechia", "DK": "denmark", "EE": "estonia", "FI": "finland", "FR": "france", "DE": "germany", "GR": "greece",
    "HU": "hungary", "IS": "iceland", "IE": "ireland", "IT": "italy", "LV": "latvia", "LT": "lithuania", "LU": "luxembourg",
    "MT": "malta", "MD": "moldova", "ME": "montenegro", "NL": "netherlands", "MK": "republic-of-north-macedonia",
    "NO": "norway", "PL": "poland", "PT": "portugal", "RO": "romania", "RS": "serbia", "SK": "slovakia", "SI": "slovenia",
    "ES": "spain", "SE": "sweden", "CH": "switzerland", "GB": "united-kingdom", "UA": "ukraine",
}
MAXDESC = 700


def fix(s):
    """Doppelt kodierte Texte ("HÃ©rault") reparieren."""
    if "Ã" in s or "Â" in s:
        try:
            t = s.encode("latin-1").decode("utf-8")
            return t if "�" not in t else s
        except Exception:
            return s
    return s


def parse_time(v):
    if not v:
        return None
    try:
        return datetime.datetime.fromisoformat(v.replace("Z", "+00:00"))
    except Exception:
        return None


def iso(dt):
    return dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def fetch(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            return urllib.request.urlopen(req, timeout=120).read().decode("utf-8", "replace")
        except Exception as e:
            last = e
    raise last


def convert(body, now):
    out = []
    for item in json.loads(body).get("warnings", []):
        alert = item.get("alert") or {}
        if alert.get("msgType") == "Cancel":
            continue
        infos = alert.get("info") or []
        if not infos:
            continue
        info = next((i for i in infos if str(i.get("language", "")).startswith("de")), None) \
            or next((i for i in infos if str(i.get("language", "")).startswith("en")), None) or infos[0]
        area_src = info.get("area") or next((i.get("area") for i in infos if i.get("area")), None)
        if not area_src:
            continue
        areas = [fix(a.get("areaDesc", "")) for a in area_src]
        areas = [a for a in areas if a.strip()]
        level = 0
        for p in info.get("parameter") or []:
            if p.get("valueName") == "awareness_level":
                try:
                    level = int(str(p.get("value", "")).split(";")[0].strip())
                except ValueError:
                    level = 0
        if level < 2:
            continue
        expires = parse_time(info.get("expires"))
        if expires and expires <= now:
            continue
        onset = parse_time(info.get("onset")) or parse_time(info.get("effective"))
        out.append({
            "id": alert.get("identifier", ""), "a": areas, "l": level, "e": fix(info.get("event", "")),
            "h": fix(info.get("headline", "")), "d": fix(info.get("description", ""))[:MAXDESC],
            "o": iso(onset), "x": iso(expires),
        })
    return out


def main(outdir):
    os.makedirs(outdir, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc)
    ok = 0
    for cc, slug in SLUG.items():
        try:
            w = convert(fetch(BASE + slug), now)
        except Exception as e:
            print(f"{cc}: FEHLER {e}")
            continue
        doc = {"v": 1, "updated": iso(now), "c": cc, "w": w}
        with gzip.open(os.path.join(outdir, f"alerts-{slug}.json.gz"), "wt", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
        ok += 1
        print(f"{cc}: {len(w)} Warnungen")
    if ok == 0:
        sys.exit("kein Land erreichbar")


if __name__ == "__main__":
    main(sys.argv[1])
