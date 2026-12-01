"""
eval_analyze.py — every number and figure of the evaluation study, from the frozen audit.

Inputs  data/eval/{tt,chat,web}/*.json, data/eval/audit/*.json, config/eval_questions.json
Outputs data/eval/metrics/summary.json   (every number quoted in the paper)
        data/eval/metrics/per_answer.csv  (one row per arm x question)
        figures/fig3_receipts.png, figures/fig4_crossexam.png

Statistics. Questions are the unit of resampling: claim-level rates are ratios of sums with
95% CIs from a cluster bootstrap over questions (10,000 resamples, fixed seed). Answer-level
proportions use Wilson intervals. Paired comparisons between arms on the same questions use
the exact McNemar test (binary outcomes) or the Wilcoxon signed-rank test (per-question rates),
with a bootstrap CI for the paired difference. No adjustment for multiplicity: the comparisons
are few and pre-specified by the design (four arms, one ablation).
"""

from __future__ import annotations

import csv
import math
import statistics
from collections import Counter

import numpy as np

from tt_common import CONFIG, DATA, FIGURES, read_json, write_json

EVAL = DATA / "eval"
AUD = EVAL / "audit"
OUT = EVAL / "metrics"
RNG = np.random.default_rng(20261201)
B = 10_000

PRICE_IN, PRICE_OUT, SEARCH = 5.0, 25.0, 0.01        # claude-opus-4-6 list price (USD / MTok), web search per call
ARMS = ["tt_final", "tt_draft", "web", "chat"]
NAME = {"tt_final": "Tables Turned", "tt_draft": "Tables Turned, draft (no Cross-Examine)",
        "web": "Search-grounded assistant", "chat": "Chatbot from memory"}
SHORT = {"tt_final": "Tables Turned", "tt_draft": "TT draft", "web": "Web search", "chat": "Chatbot"}


# ─────────────────────────────────────────────────────────────
#  Statistics helpers
# ─────────────────────────────────────────────────────────────

def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [float("nan")] * 2
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c - h) / d, 4), round((c + h) / d, 4)]


def ratio_ci(num: np.ndarray, den: np.ndarray) -> dict:
    """Ratio of sums with a cluster-bootstrap CI (clusters = questions)."""
    num, den = np.asarray(num, float), np.asarray(den, float)
    est = num.sum() / den.sum() if den.sum() else float("nan")
    idx = RNG.integers(0, len(num), size=(B, len(num)))
    bs = num[idx].sum(1) / np.maximum(den[idx].sum(1), 1e-12)
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return {"est": round(float(est), 4), "ci": [round(float(lo), 4), round(float(hi), 4)],
            "num": int(num.sum()), "den": int(den.sum())}


def paired_ratio_diff(n1, d1, n2, d2) -> dict:
    """Difference of two ratio-of-sums measured on the same questions, cluster bootstrap."""
    n1, d1, n2, d2 = (np.asarray(x, float) for x in (n1, d1, n2, d2))
    est = n1.sum() / d1.sum() - n2.sum() / d2.sum()
    idx = RNG.integers(0, len(n1), size=(B, len(n1)))
    bs = n1[idx].sum(1) / np.maximum(d1[idx].sum(1), 1e-12) - n2[idx].sum(1) / np.maximum(d2[idx].sum(1), 1e-12)
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return {"diff": round(float(est), 4), "ci": [round(float(lo), 4), round(float(hi), 4)]}


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p from discordant counts b, c."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return round(min(1.0, 2 * p), 4)


def wilcoxon(x: list[float], y: list[float]) -> float:
    from scipy.stats import wilcoxon as w
    d = [a - b for a, b in zip(x, y)]
    if all(v == 0 for v in d):
        return 1.0
    return round(float(w(x, y, zero_method="wilcox").pvalue), 4)


def kappa(a: list[str], b: list[str]) -> float:
    cats = sorted(set(a) | set(b))
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return round((po - pe) / (1 - pe), 3) if pe < 1 else 1.0


def cost(usages: list[dict]) -> float:
    c = 0.0
    for u in usages:
        if not u:
            continue
        tin = (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0) + \
              0.1 * (u.get("cache_read_input_tokens") or 0)
        c += tin * PRICE_IN / 1e6 + (u.get("output_tokens") or 0) * PRICE_OUT / 1e6
        c += ((u.get("server_tool_use") or {}).get("web_search_requests") or 0) * SEARCH
    return c


DIRECTION = {"yes": 1, "leaning_yes": 1, "uncertain": 0, "leaning_no": -1, "no": -1}
EVIDENCE_TOP = {"Systematic Review", "Meta-Analysis", "Randomized Controlled Trial", "Practice Guideline", "Guideline"}


# ─────────────────────────────────────────────────────────────

def main() -> None:
    qs = read_json(CONFIG / "eval_questions.json")["questions"]
    tt = {a["question_id"]: a for a in read_json(AUD / "tt_audit.json")}
    web = {a["question_id"]: a for a in read_json(AUD / "web_audit.json")}
    chat = {a["question_id"]: a for a in read_json(AUD / "chat_audit.json")}
    stance = {a["question_id"]: a for a in read_json(AUD / "stance_audit.json")}
    retest = read_json(AUD / "judge_retest.json")
    ids = [q["id"] for q in qs if q["id"] in tt and q["id"] in web and q["id"] in chat and q["id"] in stance]
    ref = {q["id"]: q["reference_answer"] for q in qs}
    S: dict = {"n_questions": len(ids), "n_reference_yes": sum(ref[i] == "yes" for i in ids)}

    # ── per-answer claim tallies ──
    rows = []
    def tally(arm: str, qid: str) -> dict:
        if arm in ("tt_final", "tt_draft"):
            a = tt[qid]["final" if arm == "tt_final" else "draft"]
            claims = a["claims"]
            cited = [c for c in claims if c["pmids"]]
            nums = [n for c in cited for n in c["numbers"]]
            findings = [c for c in claims if c["section"].lower().startswith(("the short answer", "key findings"))]
            fk, words = a["fkgl"], a["words"]
            unw = sum(1 for c in claims if c.get("unwitnessed"))
            lit = len(cited)                                   # every citation is a PubMed record
        elif arm == "web":
            a = web[qid]
            claims = a["claims"]
            cited = [c for c in claims if c["cited"]]
            nums = [n for c in cited for n in c.get("numbers", [])]
            findings = claims
            fk, words, unw = a["fkgl"], a["words"], 0
            lit = sum(1 for c in cited if any(x["class"] == "Peer-reviewed literature" for x in c["sources"]))
        else:
            a = chat[qid]
            claims, cited, nums, findings = [None] * a["n_units"], [], [], [None] * a["n_units"]
            fk, words, unw, lit = a["fkgl"], a["words"], 0, 0
        v = Counter(c.get("verdict") for c in cited) if cited else Counter()
        st = stance[qid].get(arm, {}).get("bottom_line")
        d = DIRECTION.get(st)
        r = {"arm": arm, "qid": qid, "units": len(claims), "cited": len(cited),
             "findings_units": len(findings), "findings_cited": sum(1 for c in findings if c and (c.get("pmids") or c.get("cited"))),
             "supported": v.get("supported", 0), "partial": v.get("partially_supported", 0),
             "not_supported": v.get("not_supported", 0), "judged": sum(v.values()) - v.get(None, 0),
             "numbers": len(nums), "numbers_traced": sum(1 for n in nums if n["found"]),
             "unwitnessed": unw, "lit_cited": lit, "fkgl": fk["fkgl"] if isinstance(fk, dict) else fk, "words": words,
             "bottom_line": st, "reference": ref[qid],
             "correct": int(d is not None and d == (1 if ref[qid] == "yes" else -1)),
             "wrong": int(d is not None and d == (-1 if ref[qid] == "yes" else 1)),
             "noncommittal": int(d == 0)}
        r["receipted"] = r["supported"]                      # claims both cited and fully supported
        if arm == "web":
            r["lit_receipted"] = sum(1 for c in cited if c.get("verdict") == "supported"
                                     and any(x["class"] == "Peer-reviewed literature" for x in c["sources"]))
        else:
            r["lit_receipted"] = r["supported"]
        return r
    for qid in ids:
        for arm in ARMS:
            rows.append(tally(arm, qid))
    by = {arm: [r for r in rows if r["arm"] == arm] for arm in ARMS}
    col = lambda arm, k: np.array([r[k] for r in by[arm]], float)

    # ── outcomes by arm ──
    arms_out = {}
    for arm in ARMS:
        o = {"name": NAME[arm]}
        o["units_per_answer_mean"] = round(float(col(arm, "units").mean()), 1)
        o["cited_share"] = ratio_ci(col(arm, "cited"), col(arm, "units"))
        o["findings_cited_share"] = ratio_ci(col(arm, "findings_cited"), col(arm, "findings_units"))
        o["receipted_share_of_all_units"] = ratio_ci(col(arm, "receipted"), col(arm, "units"))
        o["literature_cited_share"] = ratio_ci(col(arm, "lit_cited"), col(arm, "units"))
        o["literature_receipted_share"] = ratio_ci(col(arm, "lit_receipted"), col(arm, "units"))
        o["answers_without_literature_citation"] = int(sum(1 for r in by[arm] if r["lit_cited"] == 0))
        if col(arm, "judged").sum():
            o["supported_of_cited"] = ratio_ci(col(arm, "supported"), col(arm, "judged"))
            o["partial_of_cited"] = ratio_ci(col(arm, "partial"), col(arm, "judged"))
            o["not_supported_of_cited"] = ratio_ci(col(arm, "not_supported"), col(arm, "judged"))
        if col(arm, "numbers").sum():
            o["numbers_traced"] = ratio_ci(col(arm, "numbers_traced"), col(arm, "numbers"))
            o["answers_with_untraced_number"] = int(sum(1 for r in by[arm] if r["numbers"] > r["numbers_traced"]))
        k, n = int(col(arm, "correct").sum()), len(by[arm])
        o["bottom_line"] = {"correct": k, "correct_ci": wilson(k, n), "wrong": int(col(arm, "wrong").sum()),
                            "wrong_ci": wilson(int(col(arm, "wrong").sum()), n),
                            "noncommittal": int(col(arm, "noncommittal").sum()), "n": n,
                            "endorsed_unhelpful": sum(1 for r in by[arm] if r["reference"] == "no" and DIRECTION.get(r["bottom_line"]) == 1),
                            "rejected_helpful": sum(1 for r in by[arm] if r["reference"] == "yes" and DIRECTION.get(r["bottom_line"]) == -1),
                            "dist": dict(Counter(r["bottom_line"] for r in by[arm]))}
        o["fkgl_mean"] = round(float(col(arm, "fkgl").mean()), 1)
        o["fkgl_range"] = [round(float(col(arm, "fkgl").min()), 1), round(float(col(arm, "fkgl").max()), 1)]
        o["words_mean"] = round(float(col(arm, "words").mean()))
        o["unwitnessed_total"] = int(col(arm, "unwitnessed").sum())
        arms_out[arm] = o
    S["arms"] = arms_out

    # ── paired comparisons ──
    def mcn(a1, a2, key="correct"):
        x, y = col(a1, key), col(a2, key)
        b, c = int(((x == 1) & (y == 0)).sum()), int(((x == 0) & (y == 1)).sum())
        return {"a_only": b, "b_only": c, "p": mcnemar_exact(b, c)}
    S["paired"] = {
        "crossexam_numbers": {**paired_ratio_diff(col("tt_final", "numbers_traced"), col("tt_final", "numbers"),
                                                  col("tt_draft", "numbers_traced"), col("tt_draft", "numbers")),
                              "wilcoxon_p": wilcoxon(
                                  [r["numbers_traced"] / r["numbers"] if r["numbers"] else 1 for r in by["tt_final"]],
                                  [r["numbers_traced"] / r["numbers"] if r["numbers"] else 1 for r in by["tt_draft"]])},
        "crossexam_supported": {**paired_ratio_diff(col("tt_final", "supported"), col("tt_final", "judged"),
                                                    col("tt_draft", "supported"), col("tt_draft", "judged")),
                                "wilcoxon_p": wilcoxon(
                                    [r["supported"] / r["judged"] if r["judged"] else 1 for r in by["tt_final"]],
                                    [r["supported"] / r["judged"] if r["judged"] else 1 for r in by["tt_draft"]])},
        "crossexam_not_supported": paired_ratio_diff(col("tt_final", "not_supported"), col("tt_final", "judged"),
                                                     col("tt_draft", "not_supported"), col("tt_draft", "judged")),
        "crossexam_cited_share": paired_ratio_diff(col("tt_final", "cited"), col("tt_final", "units"),
                                                   col("tt_draft", "cited"), col("tt_draft", "units")),
        "crossexam_fkgl_diff_mean": round(float((col("tt_final", "fkgl") - col("tt_draft", "fkgl")).mean()), 2),
        "crossexam_words_diff_mean": round(float((col("tt_final", "words") - col("tt_draft", "words")).mean()), 1),
        "crossexam_bottom_line_changed": sum(1 for a, b in zip(by["tt_final"], by["tt_draft"]) if a["bottom_line"] != b["bottom_line"]),
        "tt_vs_web_supported": paired_ratio_diff(col("tt_final", "supported"), col("tt_final", "judged"),
                                                 col("web", "supported"), col("web", "judged")),
        "tt_vs_web_numbers": paired_ratio_diff(col("tt_final", "numbers_traced"), col("tt_final", "numbers"),
                                               col("web", "numbers_traced"), col("web", "numbers")),
        "tt_vs_web_literature": paired_ratio_diff(col("tt_final", "lit_cited"), col("tt_final", "units"),
                                                  col("web", "lit_cited"), col("web", "units")),
        "tt_vs_web_cited": paired_ratio_diff(col("tt_final", "cited"), col("tt_final", "units"),
                                             col("web", "cited"), col("web", "units")),
        "tt_vs_web_lit_receipted": paired_ratio_diff(col("tt_final", "lit_receipted"), col("tt_final", "units"),
                                                     col("web", "lit_receipted"), col("web", "units")),
        "tt_vs_web_receipted": paired_ratio_diff(col("tt_final", "receipted"), col("tt_final", "units"),
                                                 col("web", "receipted"), col("web", "units")),
        "correct_tt_vs_chat": mcn("tt_final", "chat"), "correct_tt_vs_web": mcn("tt_final", "web"),
        "correct_web_vs_chat": mcn("web", "chat"), "correct_tt_vs_draft": mcn("tt_final", "tt_draft"),
        "wrong_tt_vs_chat": mcn("tt_final", "chat", "wrong"), "wrong_tt_vs_web": mcn("tt_final", "web", "wrong"),
    }
    # all four arms disagreeing with the reference (candidate dated / contested references)
    S["all_arms_wrong"] = [qid for qid in ids if all(r["wrong"] for r in rows if r["qid"] == qid and r["arm"] != "tt_draft")]
    S["all_arms_correct"] = sum(1 for qid in ids if all(r["correct"] for r in rows if r["qid"] == qid and r["arm"] != "tt_draft"))

    # ── Tables Turned pipeline ──
    T = [tt[i] for i in ids]
    rel = Counter(v for a in T for v in a["relevance"].values())
    cited_types = []
    for a in T:
        for pid, types in a["pubtypes"].items():
            cited_types.append(types)
    top = sum(1 for t in cited_types if set(t) & EVIDENCE_TOP)
    years = [y for a in T for y in a["years"].values() if y]
    hits = [sum(q.get("total_hits", 0) for q in a["telemetry"]["per_query"]) for a in T]
    S["tt"] = {
        "cited_pmids": sum(a["n_cited_pmids"] for a in T), "resolved": sum(a["n_resolved"] for a in T),
        "in_set": sum(a["n_in_set"] for a in T),
        "out_of_set_claims_draft": sum(a["draft"]["summary"]["out_of_set"] for a in T),
        "out_of_set_claims_final": sum(a["final"]["summary"]["out_of_set"] for a in T),
        "retracted_in_set": sorted({p for a in T for p in a["retracted_in_set"]}),
        "relevance": {"directly_relevant": 0, "tangential": 0, "off_topic": 0, **dict(rel)}, "relevance_n": sum(rel.values()),
        "relevance_direct_share": round(rel.get("directly_relevant", 0) / max(1, sum(rel.values())), 3),
        "cited_top_evidence_share": round(top / max(1, len(cited_types)), 3), "cited_n_typed": len(cited_types),
        "cited_median_year": statistics.median(years) if years else None,
        "cited_share_since_2016": round(sum(1 for y in years if y >= 2016) / max(1, len(years)), 3),
        "hits_median": statistics.median(hits), "hits_range": [min(hits), max(hits)],
        "pool_median": statistics.median(a["telemetry"].get("pool_size", 0) for a in T),
        "pool_range": [min(a["telemetry"].get("pool_size", 0) for a in T), max(a["telemetry"].get("pool_size", 0) for a in T)],
        "four_strategies": sum(1 for a in T if a["telemetry"].get("n_strategies") == 4),
        "multi_strategy_share": round(sum(1 for a in T for p in a["papers_shown"] if p["overlap"] >= 2) /
                                      sum(len(a["papers_shown"]) for a in T), 3),
        "questions_with_lt12": sum(1 for a in T if len(a["papers_shown"]) < 12),
        "flagged_draft_claims": sum(a["draft"]["summary"]["flagged"] for a in T),
        "flagged_final_claims": sum(a["final"]["summary"]["flagged"] for a in T),
        "untraced_numbers_draft": sum(a["draft"]["summary"]["numbers"] - a["draft"]["summary"]["numbers_matched"] for a in T),
        "untraced_numbers_final": sum(a["final"]["summary"]["numbers"] - a["final"]["summary"]["numbers_matched"] for a in T),
        "unwitnessed_draft": sum(a["draft"]["summary"]["unwitnessed"] for a in T),
        "unwitnessed_final": sum(a["final"]["summary"]["unwitnessed"] for a in T),
        "retracted_cited_final": sorted({(a["question_id"], p) for a in T for p in a["retracted_in_set"]
                                          if any(p in c["pmids"] for c in a["final"]["claims"])}),
        "off_topic_cited_final": sum(1 for a in T for pm, rv in a["relevance"].items() if rv == "off_topic"
                                     and any(pm in c["pmids"] for c in a["final"]["claims"])),
        "off_topic_share": round(rel.get("off_topic", 0) / max(1, sum(rel.values())), 3),
        "tangential_share": round(rel.get("tangential", 0) / max(1, sum(rel.values())), 3),
    }
    tim = [a["telemetry"]["timings"] for a in T]
    S["latency"] = {
        "tt_total_median_s": round(statistics.median(t["total_with_crossexam_net_s"] for t in tim), 1),
        "tt_total_range_s": [round(min(t["total_with_crossexam_net_s"] for t in tim), 1),
                             round(max(t["total_with_crossexam_net_s"] for t in tim), 1)],
        "tt_crossexam_median_s": round(statistics.median(t["crossexam_s"] for t in tim), 1),
        "tt_first_token_median_s": round(statistics.median(t["synthesis_first_token_s"] for t in tim if t.get("synthesis_first_token_s")), 1),
        "web_median_s": round(statistics.median(web[i]["latency_s"] for i in ids), 1),
        "chat_median_s": round(statistics.median(chat[i]["latency_s"] for i in ids), 1),
    }
    S["cost"] = {
        "tt_mean_usd": round(statistics.mean(cost(list(a["telemetry"]["usage"].values())) for a in T), 3),
        "tt_crossexam_mean_usd": round(statistics.mean(cost([a["telemetry"]["usage"]["crossexam"]]) for a in T), 3),
        "web_mean_usd": round(statistics.mean(cost(web[i]["usage"]) for i in ids), 3),
        "chat_mean_usd": round(statistics.mean(cost(chat[i]["usage"][:1]) for i in ids), 3),
    }
    cache = read_json(AUD / "_judge_cache.json")
    S["cost"]["audit_usd"] = round(cost([v["usage"] for v in cache.values()]), 2)
    S["cost"]["study_total_usd"] = round(
        sum(cost(list(a["telemetry"]["usage"].values())) for a in T) + sum(cost(web[i]["usage"]) for i in ids)
        + sum(cost(chat[i]["usage"]) for i in ids) + S["cost"]["audit_usd"], 2)

    # ── web evidence base ──
    W = [web[i] for i in ids]
    cited_cls = Counter(s["class"] for a in W for s in a["cited"])
    ret_cls = Counter(s["class"] for a in W for s in a["retrieved"])
    S["web"] = {"searches_mean": round(statistics.mean(a["n_searches"] for a in W), 2),
                "cited_pages": sum(cited_cls.values()), "cited_classes": dict(cited_cls),
                "retrieved_pages": sum(ret_cls.values()), "retrieved_classes": dict(ret_cls),
                "cited_literature_share": round(cited_cls.get("Peer-reviewed literature", 0) / max(1, sum(cited_cls.values())), 3),
                "answers_citing_any_literature": sum(1 for a in W if any(s["class"] == "Peer-reviewed literature" for s in a["cited"]))}

    # ── chatbot references ──
    C = [chat[i] for i in ids]
    refs = [r for a in C for r in a["references"]]
    st = Counter(r["status"] for r in refs)
    pm = [r for r in refs if r["pmid_status"] != "none_given"]
    S["chat"] = {"units_with_identifier": sum(a["n_units_with_identifier"] for a in C),
                 "units": sum(a["n_units"] for a in C),
                 "references": len(refs), "status": dict(st),
                 "answers_listing_no_reference": sum(1 for a in C if not a["references"]),
                 "declined_pmids": sum(1 for a in C if a["declined_pmids"]),
                 "pmids_offered": len(pm), "pmid_status": dict(Counter(r["pmid_status"] for r in pm)),
                 "retracted_cited": sum(1 for r in refs if r.get("matched_is_retracted")),
                 "org_refs": st.get("non_article_source", 0),
                 "article_refs": len(refs) - st.get("non_article_source", 0),
                 "verified_or_real": sum(st.get(k, 0) for k in ("verified", "exists_paraphrased", "locatable_no_title", "exists_metadata_error")),
                 "metadata_errors": st.get("exists_metadata_error", 0),
                 "not_found": st.get("not_found", 0),
                 # a mention too sparse to look up: no title (or a trial acronym) -> not evidence of fabrication
                 "underspecified": sum(1 for r in refs if r["status"] == "not_found"
                                       and len((r["ref"].get("title") or "").split()) < 5),
                 "complete_not_found": sum(1 for r in refs if r["status"] == "not_found"
                                           and len((r["ref"].get("title") or "").split()) >= 5),
                 "pmid_wrong": sum(1 for r in pm if r["pmid_status"] in ("points_to_different_paper", "does_not_exist"))}

    # ── judge reliability ──
    if retest:
        a, b = [r["first"] for r in retest], [r["second"] for r in retest]
        S["judge_retest"] = {"n_claims": len(retest), "agreement": round(sum(x == y for x, y in zip(a, b)) / len(a), 3),
                             "kappa": kappa(a, b),
                             "n_answers": len({(r["arm"], r["question_id"]) for r in retest})}

    # ── Cross-Examine examples: claims whose untraced number was repaired ──
    ex = []
    for qid in ids:
        d, f = tt[qid]["draft"]["claims"], tt[qid]["final"]["claims"]
        ftexts = [c["text"] for c in f]
        for c in d:
            bad = [n["raw"] for n in c["numbers"] if not n["found"]]
            if bad and c["text"] not in ftexts:
                ex.append({"qid": qid, "untraced": bad, "draft": c["text"], "verdict_draft": c.get("verdict")})
    S["crossexam_repaired_claims"] = len(ex)
    S["pilot"] = pilot_block()
    write_json(OUT / "crossexam_examples.json", ex)

    OUT.mkdir(parents=True, exist_ok=True)
    write_json(OUT / "summary.json", S)
    with open(OUT / "per_answer.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    figures(S, by)
    print(f"metrics -> {OUT / 'summary.json'}")


def pilot_block() -> dict:
    """Pilot numbers quoted alongside the evaluation, incl. the receipt check run on the pilot briefs."""
    from tt_common import PILOT, bridge
    P = read_json(PILOT / "metrics" / "summary.json")
    js = bridge()
    nums = traced = 0
    for f in sorted((PILOT / "tables_turned").glob("*/run_*.json")):
        t = read_json(f)["tablet"]
        rep = js.call("check", markdown=t["synthesis"]["brief_markdown"], papers=[p for p in t["papers"] if p["selected"]],
                      context=t["intent"]["question"] + " " + (t["intent"]["decision_context"] or ""))
        nums += rep["summary"]["numbers"]
        traced += rep["summary"]["numbers_matched"]
    tt = P["arms"]["tables_turned"]
    return {"chat_refs": sum(P["evidence"]["cf_status_total"].values()),
            "chat_fabricated": P["evidence"]["cf_status_total"].get("not_found", 0),
            "chat_claims": P["arms"]["claude_free"]["claims"], "chat_cited": P["arms"]["claude_free"]["cited"],
            "tt_partial_of_cited": tt["pct_partial_of_cited"] / 100, "tt_supported_of_cited": tt["pct_supported_of_cited"] / 100,
            "tt_numbers": nums, "tt_numbers_traced": traced, "tt_numbers_traced_share": round(traced / max(1, nums), 3),
            "n_runs": tt["n_runs"] + 2}


# ─────────────────────────────────────────────────────────────
#  Figures
# ─────────────────────────────────────────────────────────────

INK, INK2, GRID = "#1d1d1f", "#6b6b70", "#e6e6e6"
C_SUP, C_PART, C_NOT, C_UNC = "#1f7a4d", "#e8a33a", "#c0392b", "#d4d4d8"
C_GOLD, C_BLUE, C_GRAY = "#b8860b", "#257de0", "#6b6b70"


def _style():
    import matplotlib as mpl
    mpl.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 8.5, "axes.edgecolor": INK2, "axes.labelcolor": INK,
        "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
        "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6, "savefig.dpi": 300,
        "axes.titlesize": 9, "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.titlepad": 8})


def figures(S: dict, by: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _style()
    FIGURES.mkdir(exist_ok=True)

    # ── Figure 3: where each claim stands, and the bottom line ──
    order = ["tt_final", "tt_draft", "web", "chat"]
    labels = ["Tables Turned", "Tables Turned draft\n(no Cross-Examine)", "Search-grounded\nassistant", "Chatbot\nfrom memory"]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.2, 2.7), gridspec_kw={"width_ratios": [1.55, 1], "wspace": 0.16})
    y = np.arange(len(order))[::-1]
    for yi, arm in zip(y, order):
        u = sum(r["units"] for r in by[arm])
        parts = [sum(r["supported"] for r in by[arm]), sum(r["partial"] for r in by[arm]),
                 sum(r["not_supported"] for r in by[arm])]
        parts.append(u - sum(parts))
        left = 0
        for v, c in zip(parts, [C_SUP, C_PART, C_NOT, C_UNC]):
            w = v / u
            a1.barh(yi, w, left=left, color=c, height=0.62, edgecolor="white", linewidth=1.2)
            if w >= 0.07:
                a1.text(left + w / 2, yi, f"{w:.0%}", ha="center", va="center", fontsize=7.5,
                        color="white" if c in (C_SUP, C_NOT) else INK)
            left += w
    a1.set_yticks(y, labels)
    a1.set_xlim(0, 1)
    a1.set_xticks([0, .25, .5, .75, 1], ["0", "25", "50", "75", "100%"])
    a1.set_title("a   Every statement in every answer")
    a1.tick_params(axis="y", length=0)
    from matplotlib.patches import Patch
    a1.legend(handles=[Patch(color=C_SUP, label="cited, supported"), Patch(color=C_PART, label="cited, partly supported"),
                       Patch(color=C_NOT, label="cited, not supported"), Patch(color=C_UNC, label="no checkable source")],
              loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, frameon=False, fontsize=7, handlelength=1.1,
              columnspacing=1.4)
    for yi, arm in zip(y, order):
        bl = S["arms"][arm]["bottom_line"]
        n = bl["n"]
        left = 0
        for v, c in zip([bl["correct"], bl["noncommittal"], bl["wrong"]], [C_SUP, C_UNC, C_NOT]):
            a2.barh(yi, v / n, left=left, color=c, height=0.62, edgecolor="white", linewidth=1.2)
            if v >= 5:
                a2.text(left + v / n / 2, yi, str(v), ha="center", va="center", fontsize=7.5,
                        color="white" if c != C_UNC else INK)
            left += v / n
    a2.set_yticks(y, [""] * len(y))
    a2.tick_params(axis="y", length=0)
    a2.set_xlim(0, 1)
    a2.set_xticks([0, .5, 1], ["0", "25", "50 answers"])
    a2.set_title("b   Bottom line vs. TREC reference")
    a2.legend(handles=[Patch(color=C_SUP, label="agrees"), Patch(color=C_UNC, label="no bottom line"),
                       Patch(color=C_NOT, label="opposite")],
              loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3, frameon=False, fontsize=7, handlelength=1.1,
              columnspacing=1.0)
    fig.savefig(FIGURES / "fig3_receipts.png", bbox_inches="tight")
    plt.close(fig)

    # ── Figure 4: Cross-Examine, paired ──
    fig, (b1, b2) = plt.subplots(1, 2, figsize=(7.2, 2.6), gridspec_kw={"wspace": 0.38})
    d, f = by["tt_draft"], by["tt_final"]
    xs = []
    for rd, rf in zip(d, f):
        pd_ = rd["numbers_traced"] / rd["numbers"] if rd["numbers"] else 1
        pf = rf["numbers_traced"] / rf["numbers"] if rf["numbers"] else 1
        xs.append((pd_, pf))
    jit = np.random.default_rng(3).uniform(-0.06, 0.06, len(xs))
    for (pd_, pf), j in zip(xs, jit):
        col = C_GOLD if pf > pd_ else (C_NOT if pf < pd_ else "#c8c8cc")
        b1.plot([0 + j, 1 + j], [pd_, pf], color=col, lw=0.9, alpha=0.85, zorder=2 if col != "#c8c8cc" else 1)
        b1.scatter([0 + j, 1 + j], [pd_, pf], s=9, color=col, zorder=3, linewidths=0)
    b1.set_xticks([0, 1], ["Draft", "After\nCross-Examine"])
    b1.set_xlim(-0.35, 1.35)
    b1.set_ylim(min(0.4, min(min(p) for p in xs) - 0.05), 1.03)
    b1.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    nd, nf = S["arms"]["tt_draft"]["numbers_traced"]["est"], S["arms"]["tt_final"]["numbers_traced"]["est"]
    b1.set_title(f"a   Numbers traced to the cited abstract\n     (per brief; pooled {nd:.0%} → {nf:.0%})", fontsize=8.5)
    b1.grid(axis="y", color=GRID, lw=0.6)
    b1.set_axisbelow(True)

    cats = [("supported", C_SUP, "supported"), ("partial", C_PART, "partly"), ("not_supported", C_NOT, "not supported")]
    xx = np.arange(3)
    for k, (arm, lab, hatch) in enumerate([("tt_draft", "Draft", None), ("tt_final", "After Cross-Examine", None)]):
        judged = sum(r["judged"] for r in by[arm])
        vals = [sum(r[c] for r in by[arm]) / judged for c, _, _ in cats]
        bars = b2.bar(xx + (k - 0.5) * 0.36, vals, width=0.34, color=[c for _, c, _ in cats],
                      alpha=0.45 if k == 0 else 1.0, edgecolor="white", linewidth=1)
        for bx, v in zip(bars, vals):
            b2.text(bx.get_x() + bx.get_width() / 2, v + 0.015, f"{v:.0%}", ha="center", fontsize=7, color=INK)
    b2.set_xticks(xx, [l for _, _, l in cats])
    b2.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    b2.set_ylim(0, 1)
    b2.set_title("b   Judge's verdict on cited claims\n     (pale = draft, solid = after Cross-Examine)", fontsize=8.5)
    b2.grid(axis="y", color=GRID, lw=0.6)
    b2.set_axisbelow(True)
    fig.savefig(FIGURES / "fig4_crossexam.png", bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    main()
