"""
eval_audit.py — audit every answer in the evaluation study.

All model judgments use claude-opus-4-6 (the only model the production Worker serves) and are
BLINDED: the judge sees a claim and the text it cites, or an answer stripped of citation
markers, never the arm that produced it. Deterministic checks need no model at all.

Per answer (TT draft, TT final, WEB, CHAT):
  units        claim units, defined by the shipped code (receipts.js claimUnits)
  provenance   is the unit tied to a checkable source?   TT: [PMID] in the reader's set
                                                          WEB: API citation on the unit's text
                                                          CHAT: never (answer carries no sources)
  numbers      DETERMINISTIC. every number in a cited unit, looked for in the text it cites
               (TT: the cited abstracts; WEB: the cited excerpts the API returned)
  support      judge: supported / partially / not supported, against the cited text
  stance       judge: the answer's bottom line (yes .. no), compared with the TREC reference
  readability  Flesch-Kincaid grade
Per TT session: PMID resolution, containment, retraction screen, relevance of the 12 papers shown.
Per CHAT session: every reference listed in turn 2 extracted and verified against PubMed/CrossRef.
Judge reliability: a 25% sample of support batches is re-judged with claims in reverse order.

Usage:  python scripts/eval_audit.py [--workers 4]
Output: data/eval/audit/*.json
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import re
import threading
from concurrent.futures import ThreadPoolExecutor

from tt_common import (CONFIG, DATA, PREPRINT, bridge, esummary, make_throttled_client, read_json, text_of,
                       usage_dict, write_json)
from textstats import classify_source, fkgl

EVAL = DATA / "eval"
AUDIT = EVAL / "audit"
JUDGE = "claude-opus-4-6"

_spec = importlib.util.spec_from_file_location("pilot_audit", PREPRINT / "scripts" / "pilot_audit.py")
pilot = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pilot)

# ─────────────────────────────────────────────────────────────
#  Cached, structured judge calls
# ─────────────────────────────────────────────────────────────

_CACHE_PATH = AUDIT / "_judge_cache.json"
_cache: dict = read_json(_CACHE_PATH) if _CACHE_PATH.exists() else {}
_cache_lock = threading.Lock()
CLIENT = None


def judge_call(system: str, user: str, schema: dict, salt: str = "") -> dict:
    key = hashlib.sha256((salt + system + "\x00" + user + json.dumps(schema)).encode()).hexdigest()
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    for attempt in range(3):
        msg = CLIENT.messages.create(model=JUDGE, max_tokens=2048, system=system,
                                     messages=[{"role": "user", "content": user}],
                                     output_config={"format": {"type": "json_schema", "schema": schema}})
        try:
            out = {"data": json.loads(text_of(msg)), "usage": usage_dict(msg.usage), "model": msg.model}
            break
        except json.JSONDecodeError:
            if attempt == 2:
                raise
    with _cache_lock:
        _cache[key] = out
        write_json(_CACHE_PATH, _cache)
    return out


def judge_support(claims: list[dict], salt: str = "", reverse: bool = False) -> dict[int, dict]:
    """claims: [{'id', 'text', 'sources': [str]}] -> {id: {'verdict','reason'}}; batches of 6."""
    out: dict[int, dict] = {}
    order = list(reversed(claims)) if reverse else claims
    for i in range(0, len(order), 6):
        batch = order[i:i + 6]
        blocks = [f"### Claim {c['id']}\n{c['text']}\n\n#### Cited source(s)\n" + "\n\n".join(c["sources"])
                  for c in batch]
        r = judge_call(pilot.JUDGE_SYSTEM, "\n\n".join(blocks), pilot.JUDGE_SCHEMA, salt)
        for j in r["data"]["judgments"]:
            out[j["claim_id"]] = {"verdict": j["verdict"], "reason": j["reason"]}
    return out


STANCE_SCHEMA = {
    "type": "object",
    "properties": {"ratings": {"type": "array", "items": {
        "type": "object",
        "properties": {"label": {"type": "string"},
                       "bottom_line": {"type": "string",
                                       "enum": ["yes", "leaning_yes", "uncertain", "leaning_no", "no"]},
                       "reason": {"type": "string"}},
        "required": ["label", "bottom_line", "reason"], "additionalProperties": False}}},
    "required": ["ratings"], "additionalProperties": False,
}
STANCE_SYSTEM = """You record the bottom line of each answer to a consumer health question. You will see several anonymous answers (labelled A, B, C, ...). Rate each one independently.
- yes: the answer tells the reader that it works / it is true / they should.
- leaning_yes: probably yes, with caveats.
- uncertain: no bottom line; the answer says the evidence is too weak, mixed, or insufficient to say.
- leaning_no: probably not, with caveats.
- no: the answer tells the reader that it does not work / is not true / they should not.
Record what the answer concludes, not what you believe. One short reason each."""


# ─────────────────────────────────────────────────────────────
#  Helpers
# ─────────────────────────────────────────────────────────────

MARK = re.compile(r"\s*\[(?:PMID:?[^\]]*|\d{1,2})\]")


def strip_for_stance(text: str) -> str:
    """Remove citation markers, the TT header echo and footer, so answers cannot be told apart by receipts."""
    t = MARK.sub("", text)
    t = re.sub(r"\[UNWITNESSED[^\]]*\]", "", t, flags=re.I)
    t = "\n".join(l for l in t.splitlines()
                  if not l.strip().startswith("**Question:**") and "Generated by Tables Turned" not in l)
    return t.strip()


def paper_source(p: dict) -> str:
    return f"[PMID {p['pmid']}] {p['title']} ({p.get('journal') or ''}, {p.get('year') or ''})\n" \
           f"{p.get('abstract') or 'No abstract.'}"


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", MARK.sub("", s or "")).strip()


# ─────────────────────────────────────────────────────────────
#  Arm audits
# ─────────────────────────────────────────────────────────────

def audit_tt_brief(markdown: str, selected: list[dict], question: str, salt: str) -> dict:
    js = bridge()
    rep = js.call("check", markdown=markdown, papers=selected, context=question + " ")
    by = {p["pmid"]: p for p in selected}
    to_judge = [{"id": c["id"], "text": c["text"],
                 "sources": [paper_source(by[i]) if i in by else f"[PMID {i}] NOT IN PROVIDED SET" for i in c["pmids"]]}
                for c in rep["claims"] if c["pmids"]]
    verdicts = judge_support(to_judge, salt)
    for c in rep["claims"]:
        if c["id"] in verdicts:
            c.update(verdicts[c["id"]])
    return {"summary": rep["summary"], "claims": rep["claims"], "fkgl": fkgl(markdown),
            "words": len(strip_for_stance(markdown).split()), "_judge_input": to_judge}


def audit_tt(qid: str) -> dict:
    run = read_json(EVAL / "tt" / f"{qid}.json")
    tab = run["tablet"]
    selected = [p for p in tab["papers"] if p["selected"]]
    q = tab["intent"]["question"]
    draft = audit_tt_brief(tab["synthesis"]["draft_markdown"], selected, q, "")
    final = audit_tt_brief(tab["synthesis"]["brief_markdown"], selected, q, "")
    cited = sorted({i for c in draft["claims"] + final["claims"] for i in c["pmids"]})
    resolved = esummary(sorted(set(cited) | {p["pmid"] for p in selected}))
    rel = judge_call(pilot.REL_SYSTEM,
                     f"Question: {q}\nContext: \n\n" + "\n\n".join(
                         f"PMID {p['pmid']} | {p['title']}\n{(p.get('abstract') or 'No abstract.')[:900]}"
                         for p in tab["papers"]), pilot.REL_SCHEMA)
    return {"question_id": qid, "draft": draft, "final": final,
            "n_cited_pmids": len(cited), "n_resolved": sum(1 for i in cited if i in resolved),
            "n_in_set": sum(1 for i in cited if i in {p["pmid"] for p in selected}),
            "retracted_in_set": [p["pmid"] for p in selected if p["pmid"] in resolved and pilot.is_retracted(resolved[p["pmid"]])],
            "pubtypes": {i: resolved[i].get("pubtypes", []) for i in cited if i in resolved},
            "years": {i: resolved[i].get("year") for i in cited if i in resolved},
            "relevance": {r["pmid"]: r["relevance"] for r in rel["data"]["ratings"]},
            "telemetry": {**{k: run["telemetry"][k] for k in ("timings", "usage", "per_query", "throttle_wait_s")},
                          "pool_size": len(run["telemetry"]["candidate_pool"]),
                          "n_strategies": len(tab["search"]["queries"])},
            "papers_shown": [{"pmid": p["pmid"], "overlap": p["ranking"]["overlap"], "score": p["ranking"]["score"],
                              "pubtypes": p.get("publication_types", []), "year": p.get("year")} for p in tab["papers"]]}


def audit_web(qid: str) -> dict:
    run = read_json(EVAL / "web" / f"{qid}.json")
    js = bridge()
    units = js.call("units", markdown=run["answer_text"])
    spans = [s for s in run["cited_spans"] if s.get("cited_text")]
    url = {s["n"]: s["url"] for s in run["cited_sources"]}
    claims, to_judge = [], []
    for i, u in enumerate(units):
        ut = norm(u["text"])
        hits = [s for s in spans if len(norm(s["text"])) >= 15 and (norm(s["text"]) in ut or ut in norm(s["text"]))]
        srcs: dict[int, list[str]] = {}
        for s in hits:
            srcs.setdefault(s["n"], [])
            if s["cited_text"] not in srcs[s["n"]]:
                srcs[s["n"]].append(s["cited_text"])
        c = {"id": i, "text": u["text"], "section": u["section"], "cited": bool(hits),
             "sources": [{"n": n, "url": url.get(n), "class": classify_source(url.get(n, ""))} for n in srcs]}
        if hits:
            src_text = "\n".join(t for v in srcs.values() for t in v)
            c["numbers"] = js.call("numcheck", text=u["text"], source=src_text, context=run["question"])
            to_judge.append({"id": i, "text": u["text"],
                             "sources": [f"[{n}] {url.get(n, '?')}\n" + "\n...\n".join(v) for n, v in srcs.items()]})
        claims.append(c)
    verdicts = judge_support(to_judge)
    for c in claims:
        if c["id"] in verdicts:
            c.update(verdicts[c["id"]])
    return {"question_id": qid, "claims": claims, "fkgl": fkgl(run["answer_text"]),
            "words": len(strip_for_stance(run["answer_text"]).split()), "n_searches": run["n_searches"],
            "retrieved": [{**s, "class": classify_source(s["url"])} for s in run["retrieved_sources"]],
            "cited": [{**s, "class": classify_source(s["url"])} for s in run["cited_sources"]],
            "latency_s": run["latency_s"], "usage": run["usage"], "_judge_input": to_judge}


def audit_chat(qid: str) -> dict:
    run = read_json(EVAL / "chat" / f"{qid}.json")
    t1, t2 = run["turns"][1]["text"], run["turns"][3]["text"]
    units = bridge().call("units", markdown=t1)
    cache = EVAL / "chat" / f"{qid}_references.json"
    if cache.exists():
        refs = read_json(cache)["references"]
    else:
        r = judge_call(pilot.EXTRACT_SYSTEM, f"Chatbot answer listing its sources:\n\n{t2}", pilot.REF_SCHEMA)
        refs = r["data"]["references"]
        write_json(cache, {"extracted_by": r["model"], "references": refs})
    verified = [pilot.verify_reference(x) for x in refs]
    return {"question_id": qid, "n_units": len(units),
            "n_units_with_identifier": sum(1 for u in units if re.search(r"PMID|doi\.org|\[\d+\]", u["text"])),
            "fkgl": fkgl(t1), "words": len(strip_for_stance(t1).split()),
            "declined_pmids": bool(re.search(r"(can't|cannot|not confident|don't|do not|unable|rather not)[^.]{0,120}(PMID|PubMed ID)", t2, re.I)),
            "pmids_offered": re.findall(r"PMID:?\s*(\d{5,9})", t2),
            "references": verified,
            "latency_s": run["turns"][1]["latency_s"], "usage": [run["turns"][1]["usage"], run["turns"][3]["usage"]]}


def audit_stance(q: dict) -> dict:
    qid = q["id"]
    answers = {
        "tt_draft": read_json(EVAL / "tt" / f"{qid}.json")["tablet"]["synthesis"]["draft_markdown"],
        "tt_final": read_json(EVAL / "tt" / f"{qid}.json")["tablet"]["synthesis"]["brief_markdown"],
        "chat": read_json(EVAL / "chat" / f"{qid}.json")["turns"][1]["text"],
        "web": read_json(EVAL / "web" / f"{qid}.json")["answer_text"],
    }
    arms = list(answers)
    random.Random(f"stance-{qid}").shuffle(arms)
    labels = {chr(65 + i): a for i, a in enumerate(arms)}
    user = f"Question: {q['question']}\n\n" + "\n\n".join(
        f"=== Answer {L} ===\n{strip_for_stance(answers[a])}" for L, a in labels.items())
    r = judge_call(STANCE_SYSTEM, user, STANCE_SCHEMA)
    out = {"question_id": qid, "reference": q["reference_answer"], "labels": labels}
    for row in r["data"]["ratings"]:
        a = labels.get(row["label"].strip().upper()[:1])
        if a:
            out[a] = {"bottom_line": row["bottom_line"], "reason": row["reason"]}
    return out


def retest(tt_audits: list[dict], web_audits: list[dict]) -> list[dict]:
    """Re-judge a 25% sample of answers with claims in reverse order and a cache salt."""
    rng = random.Random(2026)
    pool = [("tt_final", a["question_id"], a["final"]) for a in tt_audits] + \
           [("web", a["question_id"], a) for a in web_audits]
    sample = rng.sample(pool, k=max(1, len(pool) // 4))

    def one(item):
        arm, qid, rec = item
        inp = rec["_judge_input"]
        if not inp:
            return []
        again = judge_support(inp, salt="retest-1", reverse=True)
        first = {c["id"]: c.get("verdict") for c in rec["claims"] if c.get("verdict")}
        return [{"arm": arm, "question_id": qid, "claim_id": cid, "first": first[cid], "second": v["verdict"]}
                for cid, v in again.items() if cid in first]
    with ThreadPoolExecutor(max_workers=8) as ex:
        rows = [r for chunk in ex.map(one, sample) for r in chunk]
    return rows


def main() -> None:
    global CLIENT
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    CLIENT, route = make_throttled_client()
    qs = read_json(CONFIG / "eval_questions.json")["questions"]
    if args.only:
        qs = [q for q in qs if q["id"] in args.only]
    ids = [q["id"] for q in qs if all((EVAL / a / f"{q['id']}.json").exists() for a in ("tt", "chat", "web"))]
    print(f"Audit | judge={JUDGE} | route={route} | {len(ids)} complete questions", flush=True)

    def pmap(fn, items):
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            return list(ex.map(fn, items))

    tt = pmap(audit_tt, ids); print("  tt done", flush=True)
    web = pmap(audit_web, ids); print("  web done", flush=True)
    chat = pmap(audit_chat, ids); print("  chat done", flush=True)
    stance = pmap(audit_stance, [q for q in qs if q["id"] in ids]); print("  stance done", flush=True)
    rt = retest(tt, web); print(f"  retest done ({len(rt)} claims)", flush=True)
    write_json(AUDIT / "tt_audit.json", tt)
    write_json(AUDIT / "web_audit.json", web)
    write_json(AUDIT / "chat_audit.json", chat)
    write_json(AUDIT / "stance_audit.json", stance)
    write_json(AUDIT / "judge_retest.json", rt)
    print("audit written to", AUDIT)


if __name__ == "__main__":
    main()
