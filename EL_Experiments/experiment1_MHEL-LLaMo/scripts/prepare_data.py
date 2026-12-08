"""Build the 'ouvrage + Wikidata' EL test subset (112 spans) in MHEL-LLaMo format.
Usage: python prepare_data.py paragraphs_test.csv annotations_test.csv el_validated.csv OUT_DIR
"""
import csv, re, sys, os
from collections import Counter

par_f, ann_f, val_f, out = sys.argv[1:5]
os.makedirs(out, exist_ok=True)

def lang(raw):  # same heuristic as analyse_exp3.py (NER analysis)
    lat = bool(re.search(r'\bS(a|e)ec\.|\bSaec\b|\bchart|\bchar\.', raw))
    it = bool(re.search(r'\bSec\.|\bSecolo|\bcart', raw))
    return "it" if (it and not lat) else "la"

def century(rng):
    try:
        a = int(rng.split("-")[0]); c = a // 100 + 1
        if a < 500:
            return "unknown date"
        suf = "th" if 10 <= c % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(c % 10, "th")
        return f"{c}{suf} century"
    except Exception:
        return "unknown date"

cent = {}
for r in csv.DictReader(open(val_f, encoding="utf-8")):
    if r.get("ms_century"):
        cent.setdefault(r["entry_id"], r["ms_century"])

pars = list(csv.DictReader(open(par_f, encoding="utf-8")))
ann = [r for r in csv.DictReader(open(ann_f, encoding="utf-8")) if r["type"] == "ouvrage"]
used = {r["doc_id"] for r in ann}
text = {p["doc_id"]: p["text"] for p in pars}

with open(os.path.join(out, "paragraphs_test.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, ["doc_id", "text", "lang", "publication_date", "genre"])
    w.writeheader()
    for p in pars:
        if p["doc_id"] in used:
            w.writerow({"doc_id": p["doc_id"], "text": p["text"], "lang": lang(p["text"]),
                        "publication_date": century(cent.get(p["doc_id"], "")),
                        "genre": "manuscript catalogue record"})

with open(os.path.join(out, "annotations_test.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, ["doc_id", "start_pos", "end_pos", "surface", "type", "identifier", "identifier_orig"])
    w.writeheader()
    for r in ann:
        assert text[r["doc_id"]][int(r["start_pos"]):int(r["end_pos"])] == r["surface"]
        gid = r["identifier"].strip()
        w.writerow({"doc_id": r["doc_id"], "start_pos": r["start_pos"], "end_pos": r["end_pos"],
                    "surface": r["surface"], "type": r["type"],
                    "identifier": gid if gid.startswith("Q") else "NIL",  # VIAF-only link -> NIL for a Wikidata-only KB
                    "identifier_orig": gid})
print("spans:", len(ann), Counter("Q" if r["identifier"].startswith("Q") else r["identifier"][:4] for r in ann))
