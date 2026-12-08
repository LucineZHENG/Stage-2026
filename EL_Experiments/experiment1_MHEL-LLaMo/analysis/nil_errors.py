"""Error analysis of NIL->Q links (gold NIL, model links a QID) + sensitivity analyses.
Categories assigned manually from the Wikidata label/description returned by BELA:
  G = generic entity: genre, book type, discipline or concept (lectionary, missal, epistle, astrology...)
  P = specific work, link plausibly correct although the gold says NIL (e.g. Cicero, De senectute)
  W = another specific work (wrong work, similar title)
  T = wrong entity type (person, place, painting, unrelated concept)
Usage: python nil_errors.py RESULTS_DIR DATA_DIR OUT_DIR
"""
import csv, json, os, sys, collections
R, D, O = sys.argv[1:4]
os.makedirs(O, exist_ok=True)
CAT = {  # (doc_id, start, QID) -> category ; QID alone when context-independent
 'Q284465':'G','Q1349065':'G','Q3268145':'G','Q3508866':'G','Q7553':'G','Q686027':'G','Q956165':'G',
 'Q833590':'G','Q215495':'G','Q1402875':'G','Q3233636':'G','Q124761':'G','Q25402507':'G','Q43115':'G',
 'Q18342738':'G','Q225672':'G','Q2268531':'G','Q2217259':'G','Q34274':'G','Q2982736':'G','Q1788124':'G',
 'Q1385610':'G','Q131395':'G','Q43091':'G','Q384515':'G','Q5110342':'G','Q1249682':'G','Q34362':'G',
 'Q3228774':'W','Q3730668':'W','Q653871':'W','Q3730664':'P','Q2966770':'W','Q2155092':'W','Q87195456':'W',
 'Q19894488':'W','Q175630':'W','Q1108918':'W','Q19819518':'W','Q12714227':'W','Q620033':'W','Q3704091':'W',
 'Q111994009':'W','Q174361':'W','Q911124':'W','Q3896681':'W','Q3594159':'W','Q749054':'P','Q1180144':'W',
 'Q921273':'W','Q3047053':'W','Q30898323':'W','Q11954907':'W','Q651941':'W','Q644892':'W',
 'Q3942896':'T','Q1344':'T','Q19721374':'T','Q44269':'T','Q345610':'T','Q192374':'T','Q17624406':'T',
 'Q12772608':'T','Q2121946':'T','Q1067':'T','Q11610699':'T','Q360184':'T','Q102851':'T','Q3842685':'T',
 'Q1235854':'W','Q2990401':'W','Q41064':'P','Q392302':'P','Q36766':'P','Q42040':'P','Q865902':'P',
 'Q861986':'W','Q428132':'P','Q1051232':'P','Q1233156':'P','Q604091':'W','Q40185':'P','Q16438':'P',
}
CTX = {('417','25','Q42188867'):'W', ('369','24','Q42188867'):'P', ('1421','17','Q42188867'):'P',
       ('369','24','Q111994155'):'P'}
gold = {(r['doc_id'], r['start_pos']): r for r in csv.DictReader(open(f'{D}/annotations_test.csv', encoding='utf-8'))}
cand = {(c['doc_id'], str(c['start_pos'])): c for c in json.load(open(f'{R}/candidates/candidates_test_top50_it.json', encoding='utf-8'))}
runs = {'Ministral-8B (local)': 'ministral8b_local', 'gpt-oss-120b (API)': 'together_gptoss_api', 'DeepSeek-V4-Pro (API)': 'deepseek_api'}
rows, summary = [], {}
for name, d in runs.items():
    pred = {(r['doc_id'], r['start_pos']): r for r in csv.DictReader(open(f'{R}/{d}/output.csv', encoding='utf-8'))}
    c = collections.Counter()
    for k, g in gold.items():
        q = pred[k]['identifier']
        if g['identifier'] == 'NIL' and q != 'NIL':
            cat = CTX.get((k[0], k[1], q)) or CAT.get(q, '?')
            lab = next((x['label'] + ' — ' + x['descr'] for x in cand[k]['candidates'] if x['wb_id'] == q), '')
            c[cat] += 1
            rows.append([name, k[0], k[1], g['surface'], g['identifier_orig'], q, lab, cat])
    summary[name] = c
with open(f'{O}/nil_to_q_errors.csv', 'w', encoding='utf-8', newline='') as f:
    w = csv.writer(f); w.writerow(['model', 'doc_id', 'start_pos', 'surface', 'gold', 'pred', 'pred_label', 'category']); w.writerows(rows)

# sensitivity: (a) VIAF span excluded; (b) P links counted as correct (upper bound, not a gold correction)
def scores(pairs):
    tp = sum(g == p != 'NIL' for g, p in pairs); npred = sum(p != 'NIL' for _, p in pairs); ng = sum(g != 'NIL' for g, _ in pairs)
    P = tp / npred if npred else 0; Rr = tp / ng if ng else 0; F = 2*P*Rr/(P+Rr) if P+Rr else 0
    return dict(acc=sum(g == p for g, p in pairs)/len(pairs), P=P, R=Rr, F1=F, n=len(pairs), n_gold_Q=ng)
out = {}
# one extended reference for ALL models: gold + every link judged plausible (P) for any model
ext = {}
for r in rows:
    if r[7] == 'P':
        ext.setdefault((r[1], r[2]), set()).add(r[5])   # Wikidata may hold duplicate items (e.g. Gregory's Dialogi)
json.dump({f'{k[0]}:{k[1]}': sorted(v) for k, v in ext.items()}, open(f'{O}/extended_gold_P_links.json', 'w'), indent=1)
for name, d in runs.items():
    pred = {(r['doc_id'], r['start_pos']): r['identifier'] for r in csv.DictReader(open(f'{R}/{d}/output.csv', encoding='utf-8'))}
    keys = [k for k in gold if gold[k]['identifier_orig'].startswith(('Q', 'NIL'))]   # drop VIAF-only span
    base = [(gold[k]['identifier'], pred[k]) for k in keys]
    up = [((pred[k] if pred[k] in ext[k] else sorted(ext[k])[0]) if k in ext else gold[k]['identifier'], pred[k]) for k in keys]
    out[name] = {'sans_viaf': scores(base), 'gold_etendu_P': scores(up), 'categories_NIL_to_Q': dict(summary[name])}
json.dump(out, open(f'{O}/sensitivity.json', 'w'), indent=2, ensure_ascii=False)
for n, v in out.items():
    print(n, v['categories_NIL_to_Q'])
    for kk in ('sans_viaf', 'gold_etendu_P'):
        s = v[kk]; print(f"   {kk:17s} n={s['n']} accQ={s['acc']:.3f} P={s['P']:.3f} R={s['R']:.3f} F1={s['F1']:.3f} goldQ={s['n_gold_Q']}")
