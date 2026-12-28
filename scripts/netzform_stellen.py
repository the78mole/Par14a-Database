"""Zeigt aus .cache/netzform/<vnb_id>.json die Textstellen, die eine Netzform-Aussage des VNB sein können.

Allgemeine Stellen aus dem BDEW-Musterwortlaut der TAB oder der VDE-AR-N 4100 (Begriffsdefinitionen,
"Der Netzbetreiber erteilt Auskunft über das vorhandene Netzsystem", Umstellung TN-C auf TN-S in der
Kundenanlage usw.) werden ausgeblendet. Übrig bleiben Stellen mit Bezug auf das eigene Netz.

    python scripts/netzform_stellen.py [<vnb_id> ...] [--json datei]
"""
import argparse, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NF = re.compile(r"T[NT][- ]?(?:C[- ]?S|C|S)?[- ]?(?:System|Netz)|Netzform|Netzsystem|\bTT\b|\bTN(?:-C)?\b")
EIGEN = re.compile(r"Netzgebiet|Versorgungsgebiet|Netzbereich|unser|grundsätzlich|ausschließlich|ausschliesslich|"
                   r"überwiegend|vorwiegend|vorherrsch|wird (?:als|im|ein)|betrieben|betreibt|Netz der |"
                   r"Netzen der |gesamte|Ortsnetz|Ortsteil|Gemeinde|Gebiet|Freileitung|Neuanl|bestehend", re.I)
# Bausteine aus BDEW-Musterwortlaut, VDE-AR-N 4100, VBEW-Hinweisen u. Ä.
ALLGEMEIN = re.compile(
    r"charakteristische Beschreibung|elektrische Netzform nach DIN|erteilt Auskunft über das vorhandene Netz|"
    r"Umstellung der Netzform in der Kundenanlage|Umstellung von TN-C- auf TN-S|grün/gelb bei TT|"
    r"Im TN-System ist eine Auftrennung des PEN|Terre Neutre|Terre Terre|Anhang I der VDE-AR-N 4100|"
    r"Erdungssystem des VNB|Erdungssystems TrSt|globalem Erdungssystem|Verband der Netzbetreiber|VDN|Notstrom|"
    r"Anlagenteil|am häufigsten vorkommenden|SK ?[12]\b|"
    r"am Beispiel des T|TN-S-System (?:mit|betrieben)|Generator", re.I)

# Feste Sätze aus Musterwortlauten: vor der Suche entfernen, damit ein Satz direkt danach noch zählt
BAUSTEIN = re.compile(r"(?:erteilt|gibt) (?:\w+ )?Auskunft über das (?:vorhandene|bestehende) Netzsystem|"
                      r"(?:am Übergabepunkt )?bestehende Netzsystem|vorhandene Netzsystem|"
                      r"elektrische Netzform nach DIN VDE 0100-100", re.I)


def kandidaten(d):
    for quelle, stellen, titel in ([(u, s, "Webseite") for u, s in d.get("html", {}).items()]
                                   + [(u, p["stellen"], p.get("titel", "")) for u, p in d.get("pdfs", {}).items()]):
        if re.search(r"BDEW-Bundesmusterwortlaut|BDEW Bundesverband|^Berlin, \d", titel) and "Ergänz" not in titel:
            continue
        for s in stellen:
            s = BAUSTEIN.sub("…", s)
            # Fenster um jeden Netzform-Treffer: Bezug aufs eigene Netz in ±150 Zeichen, kein Musterbaustein in ±80
            for m in NF.finditer(s):
                nah = s[max(0, m.start() - 80):m.end() + 80]
                fenster = s[max(0, m.start() - 150):m.end() + 150]
                if EIGEN.search(fenster) and not ALLGEMEIN.search(nah):
                    yield quelle, titel, " ".join(s[max(0, m.start() - 250):m.end() + 250].split())
                    break


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--json")
    a = ap.parse_args()
    files = [ROOT / ".cache" / "netzform" / f"{i}.json" for i in a.ids] if a.ids else \
        sorted((ROOT / ".cache" / "netzform").glob("*.json"), key=lambda p: int(p.stem) if p.stem.isdigit() else 0)
    alle = {}
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        k = list(kandidaten(d))
        if not k:
            continue
        alle[d["vnb_id"]] = {"name": d["name"], "stellen": k}
        if not a.json:
            print(f"===== [{d['vnb_id']}] {d['name']}")
            gesehen = set()
            for q, t, s in k:
                if s in gesehen:
                    continue
                gesehen.add(s)
                print(f"  {q}\n    {t[:80]}\n    » {s}")
    if a.json:
        Path(a.json).write_text(json.dumps(alle, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(alle)} VNB mit Kandidaten", flush=True)
