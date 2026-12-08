"""Step 3 - common evaluation of all runs against the expert-validated links.

Metrics (gold: Wikidata QID or NIL; spans linked only to VIAF are excluded by default, see --keep_non_wikidata)
  * accuracy  : share of mentions with the right answer, NIL included
                (= the "Accuracy" of MHEL-LLaMo's eval.py, i.e. the F1 reported in the paper)
  * linking P/R/F1 on non-NIL answers:
        P = correct QIDs / QIDs predicted,  R = correct QIDs / gold QIDs
  * NIL P/R/F1
  * 95 % bootstrap interval of linking F1 (mentions resampled, 2000 draws)
Baselines computed from the BELA candidate file: always NIL, BELA top-1 (no LLM).

Usage: python eval_el.py --data DATA_DIR --candidates CAND.json --runs NAME=DIR [NAME=DIR ...] --out OUT_DIR
"""
import argparse, csv, json, os, random


def score(pairs):
    """pairs: list of (gold, pred) with 'NIL' or a QID."""
    n = len(pairs)
    acc = sum(g == p for g, p in pairs) / n
    tp = sum(g == p and g != "NIL" for g, p in pairs)
    npred = sum(p != "NIL" for _, p in pairs)
    ngold = sum(g != "NIL" for g, _ in pairs)
    P = tp / npred if npred else 0.0
    R = tp / ngold if ngold else 0.0
    F = 2 * P * R / (P + R) if P + R else 0.0
    ntp = sum(g == p == "NIL" for g, p in pairs)
    npn = sum(p == "NIL" for _, p in pairs); ngn = sum(g == "NIL" for g, _ in pairs)
    nP = ntp / npn if npn else 0.0; nR = ntp / ngn if ngn else 0.0
    nF = 2 * nP * nR / (nP + nR) if nP + nR else 0.0
    errs = {
        "gold_Q_right_Q": tp,
        "gold_Q_wrong_Q": sum(g != "NIL" and p != "NIL" and g != p for g, p in pairs),
        "gold_Q_pred_NIL": sum(g != "NIL" and p == "NIL" for g, p in pairs),
        "gold_NIL_pred_Q": sum(g == "NIL" and p != "NIL" for g, p in pairs),
    }
    return {"n": n, "accuracy": acc, "link_P": P, "link_R": R, "link_F1": F, "n_pred_Q": npred,
            "n_gold_Q": ngold, "nil_P": nP, "nil_R": nR, "nil_F1": nF, **errs}


def boot_f1(pairs, draws=2000, seed=0):
    rnd = random.Random(seed); fs = []
    for _ in range(draws):
        fs.append(score([rnd.choice(pairs) for _ in pairs])["link_F1"])
    fs.sort()
    return fs[int(0.025 * draws)], fs[int(0.975 * draws) - 1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--runs", nargs="*", default=[])
    ap.add_argument("--out", required=True)
    ap.add_argument("--keep_non_wikidata", action="store_true",
                    help="keep gold links to other KBs (VIAF) as NIL, as MHEL-LLaMo's eval.py does; default: exclude them")
    a = ap.parse_args()

    gold = {}
    for r in csv.DictReader(open(os.path.join(a.data, "annotations_test.csv"), encoding="utf-8")):
        orig = r.get("identifier_orig", r["identifier"]).strip()
        if not a.keep_non_wikidata and not (orig.startswith("Q") or orig == "NIL"):
            continue  # linked to a KB that BELA does not index (VIAF): neither a Wikidata link nor a NIL
        gold[(r["doc_id"], int(r["start_pos"]))] = r["identifier"].strip() if r["identifier"].strip().startswith("Q") else "NIL"
    print(f"{len(gold)} mentions evaluated")
    cands = {(c["doc_id"], int(c["start_pos"])): c["candidates"] for c in json.load(open(a.candidates, encoding="utf-8"))}

    systems = {"Toujours NIL": {k: "NIL" for k in gold},
               "BELA top-1 (sans LLM)": {k: (cands[k][0]["wb_id"] if k in cands else "NIL") for k in gold}}
    for spec in a.runs:
        name, d = spec.split("=", 1)
        pred = {(r["doc_id"], int(r["start_pos"])): (r["identifier"].strip() if r["identifier"].strip().startswith("Q") else "NIL")
                for r in csv.DictReader(open(os.path.join(d, "output.csv"), encoding="utf-8"))}
        missing = [k for k in gold if k not in pred]
        if missing:
            print(f"WARNING {name}: {len(missing)} mentions without prediction, counted as NIL")
        systems[name] = {k: pred.get(k, "NIL") for k in gold}

    os.makedirs(a.out, exist_ok=True)
    res = {}
    for name, pred in systems.items():
        pairs = [(gold[k], pred[k]) for k in sorted(gold)]
        s = score(pairs); s["link_F1_CI95"] = boot_f1(pairs); res[name] = s

    gq = [k for k in gold if gold[k] != "NIL"]
    recall = {K: sum(gold[k] in [c["wb_id"] for c in cands.get(k, [])[:K]] for k in gq) for K in (1, 5, 10, 20, 50)}
    json.dump({"systems": res, "candidate_recall": recall, "n_gold_Q": len(gq)},
              open(os.path.join(a.out, "metrics.json"), "w"), indent=2, ensure_ascii=False)

    lines = ["| Système | Exactitude | P (liens) | R (liens) | F1 (liens) | IC 95 % F1 | F1 NIL | Q→Q juste | Q→autre Q | Q→NIL | NIL→Q |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, s in res.items():
        lo, hi = s["link_F1_CI95"]
        lines.append(f"| {name} | {s['accuracy']:.3f} | {s['link_P']:.3f} | {s['link_R']:.3f} | {s['link_F1']:.3f} | "
                     f"[{lo:.2f} ; {hi:.2f}] | {s['nil_F1']:.3f} | {s['gold_Q_right_Q']} | {s['gold_Q_wrong_Q']} | "
                     f"{s['gold_Q_pred_NIL']} | {s['gold_NIL_pred_Q']} |")
    lines += ["", f"Rappel des candidats BELA sur les {len(gq)} mentions liées à Wikidata : " +
              ", ".join(f"R@{K} = {v}/{len(gq)}" for K, v in recall.items())]
    open(os.path.join(a.out, "results.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))

    # per-mention table for error analysis
    with open(os.path.join(a.out, "per_mention.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow(["doc_id", "start_pos", "gold", "bela_top1", "bela_top1_label"] + [n for n in systems if n not in ("Toujours NIL", "BELA top-1 (sans LLM)")])
        for k in sorted(gold):
            c0 = cands.get(k, [{}])[0]
            w.writerow([k[0], k[1], gold[k], c0.get("wb_id", ""), c0.get("label", "")] +
                       [systems[n][k] for n in systems if n not in ("Toujours NIL", "BELA top-1 (sans LLM)")])


if __name__ == "__main__":
    main()
