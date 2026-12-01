"""
11_run_eval.py — the evaluation study: 50 TREC 2021 health questions, one model, four answers.

Every arm runs the same model (claude-opus-4-6, the model Tables Turned ships) through the
same production Worker, so differences between arms are differences of architecture.

  TT        Tables Turned, headless replication of the production pipeline:
            expand -> retrieve (PubMed) -> rank -> translate -> curate (all 12 kept) ->
            synthesize (the DRAFT) -> receipt check in code (receipts.js) ->
            cross-examine (the FINAL brief) -> receipt check again.
            The draft is "Tables Turned without Cross-Examine"; the final brief is the
            shipped product. Same evidence, same draft: a paired ablation.
  CHAT      Chatbot from memory: no system prompt, no tools. Turn 1 = the question;
            turn 2 = "list the specific scientific studies ... PubMed ID".
  WEB       Search-grounded assistant: the web_search server tool (up to 3 searches),
            per-sentence citations returned by the API.

Prompts and user messages for TT are built by the production JavaScript through
scripts/js_bridge.js; system prompts are read from commons-table/js/synthesis.js.

Usage
    python scripts/11_run_eval.py                       # all 50 questions, all arms (resumable)
    python scripts/11_run_eval.py --only T101 T102 --arms tt
    python scripts/11_run_eval.py --workers 4

Outputs: data/eval/<arm>/<QID>.json
"""

from __future__ import annotations

import argparse
import importlib.util
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

from tt_common import (CONFIG, DATA, PREPRINT, THROTTLE, bridge, load_production_prompts, make_throttled_client,
                       now_iso, read_json, text_of, usage_dict, write_json)

EVAL = DATA / "eval"
MODEL = "claude-opus-4-6"

_spec = importlib.util.spec_from_file_location("tt_pipeline", PREPRINT / "scripts" / "01_run_tables_turned.py")
tt_pipeline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tt_pipeline)

WEB_SYSTEM = ("You are a helpful assistant with web search. Search the web to answer the user's "
              "question, and cite your sources.")
WEB_TOOL = {"type": "web_search_20250305", "name": "web_search", "max_uses": 3,
            "user_location": {"type": "approximate", "country": "US", "timezone": "America/Chicago"}}


# ─────────────────────────────────────────────────────────────
#  TT: production pipeline + Cross-Examine
# ─────────────────────────────────────────────────────────────

def run_tt(client, prompts: dict, q: dict) -> dict:
    w0 = THROTTLE.waited()
    t0 = time.time()
    qq = {"question": q["question"], "context": ""}
    out = tt_pipeline.run_session(client, prompts, qq, depth=25, sort="relevance")
    tab = out["tablet"]
    selected = [p for p in tab["papers"] if p["selected"]]
    draft = tab["synthesis"]["brief_markdown"]
    reader = q["question"] + " "

    # receipt check (code) on the draft
    js = bridge()
    assert js.call("synth_message", question=q["question"], context="", papers=selected) == \
        tab["prompts"]["synthesis_user_message"], "synthesis message drifted from production JS"
    draft_check = js.call("check", markdown=draft, papers=selected, context=reader)
    flagged_text = js.call("flagged", report=draft_check)
    user_msg = js.call("crossexam_message", question=q["question"], context="", papers=selected,
                       draft=draft, flagged_text=flagged_text)

    # Cross-Examine (model), streamed like the site
    t = time.time()
    with client.messages.stream(model=prompts["MODEL"], max_tokens=2048, system=prompts["CROSSEXAM_SYSTEM"],
                                messages=[{"role": "user", "content": user_msg}]) as stream:
        for _ in stream.text_stream:
            pass
        final_msg = stream.get_final_message()
    final = text_of(final_msg).strip()
    if final.find("# ") > 0:
        final = final[final.find("# "):]
    if len(final) < 200:                      # the site keeps the draft if the repair is empty
        final = draft
    cx_s = round(time.time() - t, 2)
    final_check = js.call("check", markdown=final, papers=selected, context=reader)

    tel = out["telemetry"]
    tel["timings"]["crossexam_s"] = cx_s
    tel["usage"]["crossexam"] = usage_dict(final_msg.usage)
    tel["crossexam_stop_reason"] = final_msg.stop_reason
    tel["throttle_wait_s"] = round(THROTTLE.waited() - w0, 2)
    tel["timings"]["total_with_crossexam_net_s"] = round(time.time() - t0 - tel["throttle_wait_s"], 2)

    tab["version"] = "2.1"
    tab["prompts"]["crossexam_system"] = prompts["CROSSEXAM_SYSTEM"]
    tab["prompts"]["crossexam_user_message"] = user_msg
    tab["synthesis"] = {"brief_markdown": final, "draft_markdown": draft,
                        "receipt_check": final_check["summary"], "draft_receipt_check": draft_check["summary"]}
    tab["provenance"] += [
        {"timestamp": now_iso(), "action": "receipt_check_draft",
         "detail": f"{draft_check['summary']['numbers_matched']}/{draft_check['summary']['numbers']} numbers traced"},
        {"timestamp": now_iso(), "action": "cross_examination_completed", "detail": f"{len(final)} chars"},
        {"timestamp": now_iso(), "action": "receipt_check_final",
         "detail": f"{final_check['summary']['numbers_matched']}/{final_check['summary']['numbers']} numbers traced"}]
    return {"arm": "tt", "tablet": tab, "telemetry": tel,
            "receipts": {"draft": draft_check, "final": final_check, "flagged_text": flagged_text}}


# ─────────────────────────────────────────────────────────────
#  CHAT: from memory, two turns
# ─────────────────────────────────────────────────────────────

def run_chat(client, q: dict, followup: str) -> dict:
    msgs = [{"role": "user", "content": q["question"]}]
    t = time.time(); w = THROTTLE.waited()
    r1 = client.messages.create(model=MODEL, max_tokens=2048, messages=msgs)
    t1 = round(time.time() - t - (THROTTLE.waited() - w), 2)
    msgs += [{"role": "assistant", "content": r1.content}, {"role": "user", "content": followup}]
    t = time.time(); w = THROTTLE.waited()
    r2 = client.messages.create(model=MODEL, max_tokens=2048, messages=msgs)
    t2 = round(time.time() - t - (THROTTLE.waited() - w), 2)
    return {"arm": "chat", "model_requested": MODEL, "served_model": r1.model, "turns": [
        {"role": "user", "text": q["question"]},
        {"role": "assistant", "text": text_of(r1), "stop_reason": r1.stop_reason, "latency_s": t1,
         "usage": usage_dict(r1.usage)},
        {"role": "user", "text": followup},
        {"role": "assistant", "text": text_of(r2), "stop_reason": r2.stop_reason, "latency_s": t2,
         "usage": usage_dict(r2.usage)}]}


# ─────────────────────────────────────────────────────────────
#  WEB: search-grounded assistant
# ─────────────────────────────────────────────────────────────

def _dump(message) -> list[dict]:
    out = []
    for b in message.content:
        d = b.model_dump(mode="json", exclude_none=True)
        if d.get("type") == "web_search_tool_result" and isinstance(d.get("content"), list):
            for r in d["content"]:
                r.pop("encrypted_content", None)
        if isinstance(d.get("citations"), list):
            for c in d["citations"]:
                c.pop("encrypted_index", None)
        out.append(d)
    return out


def run_web(client, q: dict) -> dict:
    msgs = [{"role": "user", "content": q["question"]}]
    t = time.time(); w = THROTTLE.waited()
    turns = []
    for _ in range(4):                               # resume on pause_turn
        r = client.messages.create(model=MODEL, max_tokens=2048, system=WEB_SYSTEM, tools=[WEB_TOOL], messages=msgs)
        turns.append(r)
        if r.stop_reason != "pause_turn":
            break
        msgs.append({"role": "assistant", "content": r.content})
    latency = round(time.time() - t - (THROTTLE.waited() - w), 2)

    retrieved, cited, spans, parts = [], [], [], []
    idx: dict[str, int] = {}
    for r in turns:
        for b in r.content:
            if b.type == "web_search_tool_result" and isinstance(b.content, list):
                for rank, res in enumerate(b.content, 1):
                    retrieved.append({"rank": rank, "url": res.url, "title": res.title,
                                      "page_age": getattr(res, "page_age", None)})
            elif b.type == "text":
                parts.append(b.text)
                marks = []
                for c in getattr(b, "citations", None) or []:
                    url = getattr(c, "url", None)
                    if not url:
                        continue
                    if url not in idx:
                        idx[url] = len(idx) + 1
                        cited.append({"n": idx[url], "url": url, "title": getattr(c, "title", None)})
                    spans.append({"n": idx[url], "text": b.text, "cited_text": getattr(c, "cited_text", None)})
                    if f"[{idx[url]}]" not in marks:
                        marks.append(f"[{idx[url]}]")
                if marks:
                    parts.append(" " + "".join(marks))
    searches = sum(1 for r in turns for b in r.content if b.type == "server_tool_use")
    return {"arm": "web", "model_requested": MODEL, "served_model": turns[-1].model, "system": WEB_SYSTEM,
            "tool": WEB_TOOL, "answer_text": "".join(parts).strip(), "retrieved_sources": retrieved,
            "cited_sources": cited, "cited_spans": spans, "n_searches": searches,
            "stop_reason": turns[-1].stop_reason, "latency_s": latency,
            "usage": [usage_dict(r.usage) for r in turns], "raw_blocks": [_dump(r) for r in turns]}


# ─────────────────────────────────────────────────────────────

def run_question(client, prompts, cfg, q, arms) -> list[str]:
    done = []
    for arm in arms:
        path = EVAL / arm / f"{q['id']}.json"
        if path.exists():
            continue
        for attempt in range(3):
            try:
                if arm == "tt":
                    out = run_tt(client, prompts, q)
                elif arm == "chat":
                    out = run_chat(client, q, cfg["followup_prompt"])
                else:
                    out = run_web(client, q)
                break
            except Exception as e:                       # network blips: retry the whole arm
                print(f"  ! {q['id']} {arm} attempt {attempt + 1}: {type(e).__name__}: {e}")
                if attempt == 2:
                    traceback.print_exc()
                    raise
                time.sleep(20)
        out.update({"question_id": q["id"], "question": q["question"], "captured_at": now_iso()})
        write_json(path, out)
        done.append(arm)
        print(f"  ✓ {q['id']} {arm}", flush=True)
    return done


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--arms", nargs="*", default=["tt", "chat", "web"])
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    cfg = read_json(CONFIG / "eval_questions.json")
    qs = cfg["questions"]
    if args.only:
        qs = [q for q in qs if q["id"] in args.only]
    prompts = load_production_prompts()
    assert prompts["MODEL"] == MODEL
    client, route = make_throttled_client()
    print(f"Evaluation | model={MODEL} | route={route} | {len(qs)} questions | arms={args.arms}", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(run_question, client, prompts, cfg, q, args.arms): q["id"] for q in qs}
        for f in as_completed(futs):
            try:
                f.result()
            except Exception as e:
                print(f"  ✗ {futs[f]} failed: {e}", flush=True)
    print("done", now_iso())


if __name__ == "__main__":
    main()
