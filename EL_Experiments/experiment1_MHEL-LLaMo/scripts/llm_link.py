"""Step 2 - NIL prediction + candidate selection by prompt chaining (MHEL-LLaMo).

The two prompts, the parsing of the answers and the output format are copied from
MHEL-LLaMo's filter_and_prompt_chain.py. Changes, all documented:
  * two interchangeable back-ends: a local Hugging Face model (--backend hf) or any
    OpenAI-compatible API (--backend api); the prompts are identical for both;
  * greedy decoding (local) / temperature 0 (API) so that runs are reproducible;
  * 'la' -> Latin added to the language table;
  * the context sentence describes a manuscript catalogue record instead of a
    newspaper "published in <date>" (our notices are not dated publications);
  * every answer (stage 1 and stage 2) is cached in a .jsonl file so that an
    interrupted run (Colab disconnection, API rate limit) resumes where it stopped.

Usage:
  python llm_link.py --backend hf  --model_id mistralai/Ministral-8B-Instruct-2410 --load_4bit 1 ...
  python llm_link.py --backend api --model_id <provider model name> --base_url <url> ...
  (API key read from the environment variable named by --api_key_env)
"""
import argparse, csv, json, os, re, time
from tqdm import tqdm

ISO = {"en": "English", "it": "Italian", "fr": "French", "sv": "Swedish", "de": "German",
       "fi": "Finnish", "nl": "Dutch", "la": "Latin"}

SYSTEM1 = """
    You are a highly precise multilingual information extraction system specialized in disambiguating entities within noisy historical texts.
    Your task is to analyse the text provided by the user and determine if the reference marked by [ENT] tags can be associated or not to one of the candidate Wikidata entities provided in the JSON list.
    Always respond by saying either "yes" or "no". Do not generate Python code.
    """
SYSTEM2 = """
    You are an effective multilingual information extraction system specialized in disambiguating entities within noisy
    historical texts.
    Your task is to analyse the text provided by the user and disambiguate the reference marked by [ENT] tags by
    selecting a Wikidata entity from a given list of candidates.
    Always respond by returning a JSON-formatted answer; do not generate Python code.
    """


def context(p):
    return (f"Read the input text extracted from a {ISO[p['lang']]} {p['genre']} "
            f"describing a manuscript dated to the {p['publication_date']}.")


def prompt1(ctx, text, cands):
    return """
            """ + ctx + """
            Answer if the entity mentioned between the [ENT] tags in the input text corresponds to one of the candidate Wikidata entity provided in the json.
            Give a simple binary answer.
            ---------------------
            Input Text:
            """ + text + """
            ---------------------
            JSON List of Candidates:
            ```json
            """ + str(cands) + """
            ``` ."""


def prompt2(ctx, text, cands):
    return """
                """ + ctx + """
                Disambiguate the entity mentioned between the [ENT] tags by selecting the most appropriate Wikidata entity from a given list of candidates.
                Return the corresponding Wikipedia page title and Wikidata ID of the selected entity in a JSON object formatted as follows:

                ```json
                {"wikipedia_page":"", "wikidata_id":""}
                ```

                Make sure to select both the Wikidata ID and the Wikipedia page title from the provided list of candidates.
                Pay attention that the list of candidates may not include the entity mentioned. If none of the candidates match with high confidence the entity tagged with [ENT], return an empty json.

                ---------------------
                Input Text:
                """ + text + """
                ---------------------
                JSON List of Candidates:
                ```json
                """ + str(cands) + """
                ``` ."""


def process_candidates(candidates, n):
    return [{"wikipedia_page": c["label"], "wikidata_id": c["wb_id"], "type": c["type"],
             "descr": c["descr"], "date": c["min_date"]} for c in candidates[:n]]


class HFBackend:
    def __init__(self, model_id, load_4bit, hf_token):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
        self.torch = torch
        kw = {"device_map": "auto", "token": hf_token or None}
        if load_4bit:
            kw["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=torch.float16, bnb_4bit_use_double_quant=True)
        else:
            kw["torch_dtype"] = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        self.tok = AutoTokenizer.from_pretrained(model_id, token=hf_token or None)
        self.model = AutoModelForCausalLM.from_pretrained(model_id, **kw).eval()

    def chat(self, messages, max_new_tokens):
        enc = self.tok.apply_chat_template(messages, add_generation_prompt=True, return_tensors="pt",
                                           return_dict=True)  # dict in transformers 4.x and 5.x
        ids = enc["input_ids"].to(self.model.device)
        mask = enc["attention_mask"].to(self.model.device)
        with self.torch.no_grad():
            out = self.model.generate(input_ids=ids, attention_mask=mask, max_new_tokens=max_new_tokens,
                                      do_sample=False, pad_token_id=self.tok.eos_token_id)
        return self.tok.decode(out[0, ids.shape[1]:], skip_special_tokens=True), {
            "prompt_tokens": int(ids.shape[1]), "completion_tokens": int(out.shape[1] - ids.shape[1])}


class APIBackend:
    def __init__(self, model_id, base_url, extra_tokens, key_env="LLM_API_KEY", extra_body=None):
        from openai import OpenAI
        self.client = OpenAI(base_url=base_url, api_key=os.environ[key_env].strip())
        self.model_id, self.extra, self.extra_body = model_id, extra_tokens, extra_body or None

    def chat(self, messages, max_new_tokens):
        for attempt in range(8):
            try:
                r = self.client.chat.completions.create(
                    model=self.model_id, messages=messages, temperature=0,
                    max_tokens=max_new_tokens + self.extra, extra_body=self.extra_body)
                u = r.usage
                return (r.choices[0].message.content or ""), {
                    "prompt_tokens": getattr(u, "prompt_tokens", None),
                    "completion_tokens": getattr(u, "completion_tokens", None)}
            except Exception as e:  # rate limit / transient error -> back off
                wait = min(60, 5 * 2 ** attempt)
                print(f"\n[api] {type(e).__name__}: {str(e)[:150]} -> retry in {wait}s")
                time.sleep(wait)
        raise RuntimeError("API failed 8 times in a row")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json_f", required=True)
    ap.add_argument("--dataset_path", required=True)
    ap.add_argument("--output_dir", required=True)
    ap.add_argument("--backend", choices=["hf", "api"], required=True)
    ap.add_argument("--model_id", required=True)
    ap.add_argument("--base_url", default="")
    ap.add_argument("--hf_token", default=os.environ.get("HF_TOKEN", "").strip())
    ap.add_argument("--load_4bit", type=int, default=0)
    ap.add_argument("--api_key_env", default="LLM_API_KEY", help="name of the environment variable holding the API key")
    ap.add_argument("--extra_body", default="", help='provider-specific JSON, e.g. {"enable_thinking": false}')
    ap.add_argument("--extra_tokens", type=int, default=0,
                    help="extra generation budget for API models that reason before answering")
    ap.add_argument("--threshold", type=float, default=0)
    ap.add_argument("--n_candidates", type=int, default=20)
    args = ap.parse_args()

    items = json.load(open(args.json_f, encoding="utf-8"))
    pars = {p["doc_id"]: p for p in csv.DictReader(open(os.path.join(args.dataset_path, "paragraphs_test.csv"), encoding="utf-8"))}
    os.makedirs(args.output_dir, exist_ok=True)
    cache_f = os.path.join(args.output_dir, "llm_calls.jsonl")
    cache = {}
    if os.path.exists(cache_f):
        for line in open(cache_f, encoding="utf-8"):
            r = json.loads(line); cache[r["key"]] = r

    llm = HFBackend(args.model_id, args.load_4bit, args.hf_token) if args.backend == "hf" \
        else APIBackend(args.model_id, args.base_url, args.extra_tokens, args.api_key_env,
                        json.loads(args.extra_body) if args.extra_body else None)

    def ask(key, messages, max_new):
        if key in cache:
            return cache[key]["response"]
        t0 = time.time()
        resp, usage = llm.chat(messages, max_new)
        rec = {"key": key, "response": resp, "seconds": round(time.time() - t0, 2), **usage}
        with open(cache_f, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        cache[key] = rec
        return resp

    out = []
    for it in tqdm(items):
        doc, s, e = it["doc_id"], int(it["start_pos"]), int(it["end_pos"])
        base = {"doc_id": doc, "start_pos": s, "end_pos": e, "surface": it["surface"],
                "gt_id": it["identifier"], "type": it["type"]}
        top = it["candidates"][0]
        if args.threshold > 0 and top["score"] >= args.threshold:
            out.append({**base, "identifier": top["wb_id"], "title": top["label"], "answer": "", "score": top["score"], "stage": "threshold"})
            continue
        p = pars[doc]; text = p["text"]; ctx = context(p)
        ptext = text[max(0, s - 500):s] + "[ENT] " + text[s:e] + " [ENT] " + text[e:min(len(text), e + 500)]
        cands = process_candidates(it["candidates"], args.n_candidates)
        allowed = {c["wikidata_id"].upper() for c in cands}
        key = f"{doc}:{s}"
        r1 = ask(key + ":1", [{"role": "system", "content": SYSTEM1}, {"role": "user", "content": prompt1(ctx, ptext, cands)}], 128)
        nil = {**base, "identifier": "NIL", "title": it["surface"], "score": 0}
        if "yes" not in r1.lower():
            out.append({**nil, "answer": re.sub(r"\s+", " ", r1), "stage": "nil_stage1"}); continue
        r2 = ask(key + ":2", [{"role": "system", "content": SYSTEM2}, {"role": "user", "content": prompt2(ctx, ptext, cands)}], 256)
        m = re.search(r'"wikidata_id"\s*:\s*"(Q\d+)"', r2)
        if m and m.group(1).upper() in allowed:
            q = m.group(1).upper(); sel = [c for c in it["candidates"] if c["wb_id"] == q][0]
            out.append({**base, "identifier": q, "title": sel["label"], "answer": re.sub(r"\s+", " ", r2), "score": sel["score"], "stage": "linked"})
        else:
            out.append({**nil, "answer": re.sub(r"\s+", " ", r2), "stage": "nil_stage2"})

    with open(os.path.join(args.output_dir, "output.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(out[0].keys())); w.writeheader(); w.writerows(out)
    json.dump(vars(args) | {"hf_token": "***"}, open(os.path.join(args.output_dir, "config.json"), "w"), indent=2)
    print(len(items), "mentions ->", len(out), "predictions written to", args.output_dir)


if __name__ == "__main__":
    main()
