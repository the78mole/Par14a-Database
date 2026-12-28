"""Sucht auf der Webseite eines VNB nach Angaben zur Netzform (TN/TT) im Niederspannungsnetz.

Die Netzform steht meist in den Technischen Anschlussbedingungen (TAB) bzw. deren Ergänzung durch den
Netzbetreiber, manchmal in Installateur-Hinweisen oder auf der Netzanschluss-Seite selbst. Das Skript
crawlt ab der Startseite Links mit Stichworten wie Netzanschluss, TAB, Installateur, Downloads, lädt
passende PDFs und schreibt alle Textstellen mit TN/TT-Bezug samt Quelle nach
.cache/netzform/<vnb_id>.json. Die Einordnung erfolgt danach von Hand (data/netzform.csv).

    python scripts/find_netzform.py <vnb_id> [<vnb_id> ...] [--pages 60] [--start URL] [--jobs 8]
"""
import argparse, csv, hashlib, json, re, subprocess, tempfile
import urllib.parse as up
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Par14a-Database"}
STRONG = re.compile(r"netzanschluss|anschlussbeding|\bTAB\b|tab[-_ ]|installateur|elektroinstall|elektrofach|"
                    r"hausanschluss|technische[-_ ]?(?:mindest|richtlin|anford|beding)|mindestanforder|"
                    r"anschlussnutzung|netzform|erdungs", re.I)
NAV = re.compile(r"netz|strom|download|service|bauen|anschluss|marktpartner|formular|richtlin|"
                 r"veröffentlich|veroeffentlich|technik|dokument", re.I)
PDFKEY = re.compile(r"\bTAB\b|tab[-_ ]|_tab|anschlussbeding|mindestanforder|ergänzende|ergaenzende|ergänzung|"
                    r"ergaenzung|installateur|hausanschluss|netzanschluss|technische|richtlinie|"
                    r"netzform|hinweis|merkblatt|anschluss", re.I)
NEG = re.compile(r"\bgas\b|erdgas|gasnetz|wasser|fernwärme|fernwaerme|wärme|karriere|presse|jobs?\b|"
                 r"biogas|abwasser|datenschutz|impressum|agb\b|preisbl|ladesäule", re.I)
# Textstellen mit Netzform-Bezug. Allgemeine Erwähnungen (z. B. "im TT-System gilt ...") filtert erst die Sichtung.
TREFFER = re.compile(r"T[NT][- ]?(?:C[- ]?S|C|S)?[- ]?(?:System|Netz|Netzform|Netzsystem|Erdungs)|"
                     r"Netzform|Netzsystem|Erdungssystem|Erdungsart|Netzart|\bTT\b|\bTN-C\b|\bTN\b|Nullung", re.I)


def is_doc_link(h):
    return bool(re.search(r"\.pdfx?($|\?)", h, re.I)) or "download" in h.lower() or "/file" in h.lower()


def stellen(text, maxn=40):
    """Textstellen (±250 Zeichen) um Netzform-Treffer, überlappende zusammengefasst."""
    flach = " ".join(text.split())
    out, ende = [], -1
    for m in TREFFER.finditer(flach):
        if m.start() < ende:
            continue
        a, b = max(0, m.start() - 250), min(len(flach), m.end() + 250)
        out.append(flach[a:b])
        ende = b
        if len(out) >= maxn:
            break
    return out


def pdftext(content):
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(content)
        f.flush()
        return subprocess.run(["pdftotext", f.name, "-"], capture_output=True, text=True, timeout=120).stdout


def crawl(start, maxpages):
    host = up.urlparse(start).netloc.removeprefix("www.")
    s = requests.Session()
    s.headers.update(UA)
    seen, docs, html_hits, pages = set(), {}, {}, 0
    queue = [(10, 0, start, None)]
    while queue and pages < maxpages:
        queue.sort(key=lambda x: -x[0])
        _, depth, url, parent = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        try:
            r = s.get(url, timeout=20)
        except (requests.RequestException, ValueError):
            continue
        pages += 1
        ct = r.headers.get("content-type", "")
        if "pdf" in ct:
            docs.setdefault(r.url, {"linktext": "", "quelle_seite_url": parent})
            continue
        if "html" not in ct:
            continue
        soup = BeautifulSoup(r.content, "lxml")
        for t in soup(["script", "style", "nav", "footer"]):
            t.decompose()
        st = [x for x in stellen(soup.get_text(" ")) if re.search(r"T[NT]", x)]
        if st:
            html_hits[r.url] = st
        soup = BeautifulSoup(r.content, "lxml")
        base = soup.find("base", href=True)
        base = up.urljoin(r.url, base["href"]) if base else r.url
        for a in soup.find_all("a", href=True):
            h = up.urljoin(base, a["href"].strip()).split("#")[0]
            if not h.startswith("http"):
                continue
            text = " ".join((a.get_text(" ", strip=True) + " " + (a.get("title") or "")).split())[:200]
            blob = text + " " + up.unquote(h)
            if is_doc_link(h):
                if PDFKEY.search(blob) and not NEG.search(text + " " + up.unquote(h).rsplit("/", 1)[-1]):
                    docs.setdefault(h, {"linktext": text, "quelle_seite_url": r.url})
                continue
            if host not in up.urlparse(h).netloc or h in seen or depth >= 4 or NEG.search(blob):
                continue
            score = (5 if STRONG.search(blob) else 0) + (1 if NAV.search(blob) else 0)
            if score:
                queue.append((score - depth, depth + 1, h, r.url))
    return docs, html_hits, pages


def analyse(url):
    try:
        r = requests.get(url, headers=UA, timeout=60)
    except (requests.RequestException, ValueError) as e:
        return {"fehler": str(e)[:200]}
    if not r.content.startswith(b"%PDF"):
        return {"fehler": "kein PDF"}
    sha = hashlib.sha256(r.content).hexdigest()
    try:
        text = pdftext(r.content)
    except subprocess.TimeoutExpired:
        return {"fehler": "pdftotext Zeitüberschreitung", "pdf_sha256": sha}
    (CACHE / "text").mkdir(parents=True, exist_ok=True)
    (CACHE / "text" / f"{sha}.txt").write_text(text, encoding="utf-8")
    return {"pdf_sha256": sha, "titel": " ".join(text[:300].split())[:150], "stellen": stellen(text)}


def run(vnb, maxpages, start=None):
    start = start or vnb["website"]
    if not start:
        return None
    docs, html_hits, pages = crawl(start, maxpages)
    docs = dict(list(docs.items())[:40])
    with ThreadPoolExecutor(6) as ex:
        for u, info in zip(docs, ex.map(analyse, docs), strict=True):
            docs[u].update(info)
    out = {"vnb_id": vnb["vnb_id"], "name": vnb["name"], "start": start, "seiten_gecrawlt": pages,
           "html": html_hits, "pdfs": {u: d for u, d in docs.items() if d.get("stellen")},
           "pdfs_ohne_treffer": [u for u, d in docs.items() if not d.get("stellen")]}
    (CACHE / "netzform").mkdir(parents=True, exist_ok=True)
    (CACHE / "netzform" / f"{vnb['vnb_id']}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"[{vnb['vnb_id']}] {vnb['name']}: {pages} Seiten, {len(docs)} Dokumente, "
          f"{len(out['pdfs'])} PDFs und {len(html_hits)} Seiten mit Treffern", flush=True)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="+")
    ap.add_argument("--pages", type=int, default=60)
    ap.add_argument("--start")
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args()
    with (ROOT / "data" / "vnb.csv").open(encoding="utf-8") as f:
        vnbs = {r["vnb_id"]: r for r in csv.DictReader(f)}
    with ThreadPoolExecutor(a.jobs) as ex:
        list(ex.map(lambda i: run(vnbs[i], a.pages, a.start), a.ids))
