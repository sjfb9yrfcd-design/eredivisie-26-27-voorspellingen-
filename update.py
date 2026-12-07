#!/usr/bin/env python3
"""Haalt de actuele Eredivisie-stand op van NOS Teletekst (pagina 819)
en werkt het data-blok in index.html bij (punten en aantal gespeelde wedstrijden)."""
import datetime, html, json, os, re, sys, urllib.request
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, "index.html")
URLS = [os.environ["TELETEKST_URL"]] if os.environ.get("TELETEKST_URL") else [
    "https://nos.nl/teletekst/819",
    "https://teletekst-data.nos.nl/json/819",
    "https://teletekst.nos.nl/819",
]
ROW = re.compile(r"^\s*(\d{1,2})\.\s+(.+?)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*-\s*(\d+)\s*$")
BLOCK = re.compile(r'(<script id="data" type="application/json">)(.*?)(</script>)', re.S)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (kampioen-site updater)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def to_text(raw):
    try:
        j = json.loads(raw)
        raw = j.get("content", raw) if isinstance(j, dict) else raw
    except ValueError:
        pass
    text = re.sub(r"<[^>]+>", "", raw)
    return html.unescape(text).replace("\xa0", " ")


def parse(text):
    table = {}
    for line in text.splitlines():
        m = ROW.match(line)
        if not m:
            continue
        pos, name, played, w, d, l, pts = (m.group(1), m.group(2).strip(), *map(int, m.groups()[2:7]))
        if w + d + l != played or 3 * w + d != pts:
            raise ValueError(f"Rij klopt niet intern: {line!r}")
        table[name] = {"played": played, "points": pts}
    if len(table) != 18:
        raise ValueError(f"Verwacht 18 clubs, gevonden {len(table)}")
    return table


# Naam in de data -> woorden waaraan we de club op teletekst herkennen
ALIASES = {"Twente": ["twente"]}


def norm(name):
    """Kleine letters, zonder leestekens en zonder 'fc'/'sc' enzovoort, zodat 'FC Twente' en 'Twente' gelijk zijn."""
    n = re.sub(r"[^a-z0-9 ]", " ", name.lower())
    return " ".join(w for w in n.split() if w not in {"fc", "sc", "sv", "nec."})


def lookup(table, club):
    wanted = {norm(club), *ALIASES.get(club, [])}
    for name, row in table.items():
        n = norm(name)
        if n in wanted or any(w in n.split() for w in wanted):
            return row
    return None


def get_table():
    errors = []
    for url in URLS:
        try:
            return parse(to_text(fetch(url)))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{url}: {e}")
    sys.exit("Stand ophalen mislukt:\n" + "\n".join(errors))


def main():
    table = get_table()
    src = open(INDEX, encoding="utf-8").read()
    m = BLOCK.search(src)
    data = json.loads(m.group(2))
    hist = data.setdefault("hist", {})  # puntenverloop: {club: {gespeeld: punten}}
    hist_before = json.dumps(hist, sort_keys=True)
    stand_changed = False
    for club, c in data["clubs"].items():
        new = lookup(table, club)
        if new is None:
            sys.exit(f"{club} staat niet in de teletekststand. Gevonden namen: {sorted(table)}")
        if new["played"] < c["played"]:
            sys.exit(f"{club}: minder wedstrijden dan eerder ({new['played']} < {c['played']}); niets aangepast")
        h = hist.setdefault(club, {})
        h.setdefault(str(c["played"]), c["points"])  # bewaar de beginstand
        if new != {"played": c["played"], "points": c["points"]}:
            c["played"], c["points"] = new["played"], new["points"]
            stand_changed = True
        h[str(c["played"])] = c["points"]
    hist_changed = json.dumps(hist, sort_keys=True) != hist_before
    if not (stand_changed or hist_changed):
        print("Geen wijzigingen")
        return
    if stand_changed:
        data["updated"] = datetime.datetime.now(ZoneInfo("Europe/Amsterdam")).date().isoformat()
    block = m.group(1) + "\n" + json.dumps(data, ensure_ascii=False, indent=1) + "\n" + m.group(3)
    open(INDEX, "w", encoding="utf-8").write(src[:m.start()] + block + src[m.end():])
    print("Bijgewerkt:", {k: lookup(table, k) for k in data["clubs"]})


if __name__ == "__main__":
    main()
