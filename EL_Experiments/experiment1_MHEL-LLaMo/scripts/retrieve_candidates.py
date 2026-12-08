"""Step 1 - BELA candidate retrieval for the PRIMA 'ouvrage + Wikidata' subset.

Same model, index and output format as MHEL-LLaMo's get_candidates.py, with one
engineering change: the 19.8 GB flat FAISS index does not fit in the RAM of a free
Colab machine (12.7 GB) nor in a T4 (16 GB), so it is memory-mapped from disk and
searched exactly (brute force, same scores) in chunks on the GPU, in a single pass
for all mentions. Results are identical to faiss IndexFlat search up to float rounding.

Run from the root of the MHEL-LLAMO repository, in the BELA environment (Python 3.9):
  python retrieve_candidates.py --dataset_path DATA --output_dir OUT --top_k 50 --lang it
"""
import argparse, json, os, struct, sys, time
import numpy as np
import torch

sys.path.insert(0, os.getcwd())  # MHEL-LLAMO root (bela/, src/, get_candidates.py)
from src.retriever import EntityDisambiguator  # noqa: E402
from get_candidates import load_dataset  # noqa: E402


class MmapFlatDisambiguator(EntityDisambiguator):
    chunk = 1_000_000

    def _load_faiss_index(self):
        path = self.faiss_index_path
        with open(path, "rb") as f:
            head = f.read(64)
        fourcc = head[:4]
        d = struct.unpack("<i", head[4:8])[0]
        ntotal = struct.unpack("<q", head[8:16])[0]
        if fourcc not in (b"IxFI", b"IxF2"):
            raise RuntimeError(f"Unexpected FAISS index type {fourcc!r}; use get_candidates.py instead")
        self.metric_ip = fourcc == b"IxFI"
        size = os.path.getsize(path)
        offset = size - ntotal * d * 4
        if offset < 16:
            raise RuntimeError("index file smaller than ntotal*d*4: not a plain flat index")
        self.xb = np.memmap(path, dtype=np.float32, mode="r", offset=offset, shape=(ntotal, d))
        print(f"[index] {fourcc.decode()} d={d} ntotal={ntotal:,} offset={offset} "
              f"({'inner product' if self.metric_ip else 'L2'})", flush=True)

    def _search_all(self, q, k):
        torch.backends.cuda.matmul.allow_tf32 = False
        q = q.float().to(self.device)
        best_s = torch.full((q.shape[0], k), -float("inf"), device=self.device)
        best_i = torch.full((q.shape[0], k), -1, dtype=torch.long, device=self.device)
        n = self.xb.shape[0]
        t0 = time.time()
        for s in range(0, n, self.chunk):
            xb = torch.from_numpy(np.array(self.xb[s:s + self.chunk], copy=True)).to(self.device)
            if self.metric_ip:
                sc = q @ xb.T
            else:  # negative squared L2, so that larger is better
                sc = -(q.pow(2).sum(1, keepdim=True) - 2 * q @ xb.T + xb.pow(2).sum(1)[None])
            s_k, i_k = sc.topk(min(k, sc.shape[1]), dim=1)
            cat_s = torch.cat([best_s, s_k], 1)
            cat_i = torch.cat([best_i, i_k + s], 1)
            best_s, idx = cat_s.topk(k, dim=1)
            best_i = cat_i.gather(1, idx)
            print(f"\r[search] {min(s + self.chunk, n):,}/{n:,}  {time.time() - t0:.0f}s", end="", flush=True)
        print()
        if not self.metric_ip:
            best_s = -best_s
        return best_s.cpu(), best_i.cpu()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset_path", required=True)
    ap.add_argument("--output_dir", required=True)
    ap.add_argument("--lang", default="it", help="language of Wikidata labels/descriptions returned")
    ap.add_argument("--top_k", type=int, default=50)
    ap.add_argument("--batch_size", type=int, default=8)
    ap.add_argument("--device", default="cuda:0" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    dis = MmapFlatDisambiguator(hf_model_name="sntcristian/WikiBELA", device=args.device)
    anns, texts, offs, lens = load_dataset(args.dataset_path, "test")
    print(f"{len(anns)} mentions loaded", flush=True)

    reps = []
    for i in range(0, len(texts), args.batch_size):
        reps.append(dis._encode_text([t[0] for t in texts[i:i + args.batch_size]],
                                     offs[i:i + args.batch_size], lens[i:i + args.batch_size]).cpu())
    reps = torch.cat(reps)
    assert reps.shape[0] == len(anns), (reps.shape, len(anns))
    scores, idx = dis._search_all(reps, args.top_k)

    results = []
    for a, sc, ix in zip(anns, scores.tolist(), idx.tolist()):
        cands = []
        for s, j in zip(sc, ix):
            info = dis.get_entity_info(args.lang, j)
            cands.append({"wb_id": info[1], "type": info[2] or "", "min_date": info[3] or "",
                          "label": info[4].replace("_", " ") if info[4] else "",
                          "descr": info[5] or "", "score": s})
        results.append({"doc_id": a["doc_id"], "start_pos": a["start_pos"], "end_pos": a["end_pos"],
                        "surface": a["surface"], "identifier": a["identifier"], "type": a["type"],
                        "candidates": cands})
    os.makedirs(args.output_dir, exist_ok=True)
    out = os.path.join(args.output_dir, f"candidates_test_top{args.top_k}_{args.lang}.json")
    json.dump(results, open(out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    gold = [r for r in results if r["identifier"].startswith("Q")]
    for K in (1, 5, 10, 20, 50):
        hit = sum(r["identifier"] in [c["wb_id"] for c in r["candidates"][:K]] for r in gold)
        print(f"recall@{K} on {len(gold)} linked mentions: {hit}/{len(gold)}")
    print("written", out)


if __name__ == "__main__":
    main()
