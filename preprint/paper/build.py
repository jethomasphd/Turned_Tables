"""
build.py — typeset the preprint: manuscript.md -> HTML -> PDF.

    python paper/build.py            -> Tables_Turned_preprint.pdf and README.md (in preprint/)

1. Numbers.   Every {{X.path|fmt}} placeholder is filled from the frozen study metrics, so no
              number in the paper is typed by hand.  X = E (evaluation: data/eval/metrics/summary.json)
              or P (pilot: data/pilot/metrics/summary.json).  Formats: pct, pct1, ci, pctci, n, f1, usd, frac.
2. Citations. [@key; @key2] become Vancouver numbers in order of first appearance; the reference
              list is drawn from paper/references.json (PubMed-indexed entries were pulled from NCBI).
3. Markdown.  Pandoc (fenced divs, pipe tables, figure attributes) renders the body to HTML.
4. Print.     Headless Chromium (Playwright) prints paper/style.css to US Letter PDF with the
              vendored fonts in paper/fonts (SIL Open Font License), so the build is offline.
"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import re
import subprocess
import sys

PAPER = pathlib.Path(__file__).resolve().parent
PREPRINT = PAPER.parent
OUT_PDF = PREPRINT / "Tables_Turned_preprint.pdf"
BUILD = PAPER / "build"
CHROMIUM = os.environ.get("TT_CHROMIUM", "/opt/pw-browsers/chromium")


def load(p: pathlib.Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


SOURCES = {"E": load(PREPRINT / "data" / "eval" / "metrics" / "summary.json"),
           "P": load(PREPRINT / "data" / "pilot" / "metrics" / "summary.json")}


def lookup(path: str):
    src, *keys = path.split(".")
    v = SOURCES[src]
    for k in keys:
        v = v[int(k)] if isinstance(v, list) else v[k]
    return v


def pct(x, d=0):
    return f"{100 * x:.{d}f}%"


def fmt(v, f: str) -> str:
    est = v["est"] if isinstance(v, dict) and "est" in v else v
    if f == "pct":
        return pct(est)
    if f == "pct1":
        return pct(est, 1)
    if f == "ci":
        lo, hi = v["ci"]
        return f"95% CI {100 * lo:.0f}–{100 * hi:.0f}%"
    if f == "pctci":
        lo, hi = v["ci"]
        return f"{pct(est)} (95% CI {100 * lo:.0f}–{100 * hi:.0f}%)"
    if f == "pcts":                                 # compact, for tables: 91% (88–94)
        lo, hi = v["ci"]
        return f"{pct(est)} <span class=\"ci\">({100 * lo:.0f}–{100 * hi:.0f})</span>"
    if f == "wil":                                  # count of 50 with Wilson CI, for tables
        return f"{v['k']}/{v['n']} <span class=\"ci\">({100 * v['ci'][0]:.0f}–{100 * v['ci'][1]:.0f}%)</span>"
    if f == "pp":                                   # signed difference, CI inline: +26 percentage points, 95% CI +20 to +32
        lo, hi = v["ci"]
        sg = lambda x: ("+" if x >= 0 else "−") + f"{abs(100 * x):.0f}"
        return f"{sg(v['diff'])} percentage points, 95% CI {sg(lo)} to {sg(hi)}"
    if f == "ppu":                                  # unsigned magnitude, for "rose by ..."
        lo, hi = v["ci"]
        return f"{abs(100 * v['diff']):.0f} percentage points (95% CI {100 * lo:.0f} to {100 * hi:.0f})"
    if f == "ppn":
        sign = "+" if v["diff"] >= 0 else "−"
        return f"{sign}{abs(100 * v['diff']):.0f}"
    if f == "n":
        return f"{int(est):,}"
    if f == "f1":
        return f"{float(est):.1f}"
    if f == "f2":
        return f"{float(est):.2f}"
    if f == "usd":
        return f"USD {float(est):.2f}"
    if f == "frac":
        return f"{v['num']:,}/{v['den']:,}"
    if f == "p":
        return "P < 0.001" if est < 0.001 else f"P = {est:.3f}".rstrip("0").rstrip(".") if est < 0.01 else f"P = {est:.2f}"
    return str(est)


def fill_numbers(md: str) -> str:
    missing = []

    def sub(m):
        path, f = m.group(1), (m.group(2) or "raw")
        try:
            return fmt(lookup(path), f)
        except (KeyError, IndexError, TypeError) as e:
            missing.append(path)
            return f"⟦{path}⟧"
    out = re.sub(r"\{\{([A-Z][\w.\-]*)(?:\|(\w+))?\}\}", sub, md)
    if missing:
        print("  ! unresolved placeholders:", ", ".join(sorted(set(missing))), file=sys.stderr)
    return out


def number_citations(md: str, refs: dict) -> tuple[str, list[str]]:
    order: list[str] = []

    def sub(m):
        keys = [k.strip().lstrip("@") for k in m.group(1).split(";")]
        nums = []
        for k in keys:
            if k not in refs:
                print(f"  ! unknown reference {k}", file=sys.stderr)
                continue
            if k not in order:
                order.append(k)
            nums.append(order.index(k) + 1)
        nums.sort()
        parts, i = [], 0
        while i < len(nums):                      # compress runs: 3,4,5 -> 3–5
            j = i
            while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
                j += 1
            parts.append(f"{nums[i]}–{nums[j]}" if j - i >= 2 else ",".join(str(n) for n in nums[i:j + 1]))
            i = j + 1
        return f'<span class="cite">[{",".join(parts)}]</span>'
    body = re.sub(r"\[(@[\w\-]+(?:\s*;\s*@[\w\-]+)*)\]", sub, md)
    return body, order


def references_html(order: list[str], refs: dict) -> str:
    items = []
    for k in order:
        r = refs[k]
        t = r["text"]
        t = re.sub(r"(https?://\S+)", r'<a href="\1">\1</a>', t)
        extra = f' <a class="doi" href="https://doi.org/{r["doi"]}">doi:{r["doi"]}</a>' if r.get("doi") and "doi" not in t.lower() else ""
        items.append(f"<li>{t}{extra}</li>")
    return '<ol class="references">' + "\n".join(items) + "</ol>"


def pandoc(md: str) -> str:
    r = subprocess.run(["pandoc", "-f", "markdown+fenced_divs+pipe_tables+implicit_figures+link_attributes+raw_html+smart",
                        "-t", "html5", "--wrap=none"], input=md, capture_output=True, text=True, check=True)
    return r.stdout


async def print_pdf(html_path: pathlib.Path, pdf_path: pathlib.Path) -> None:
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROMIUM)
        page = await b.new_page()
        await page.goto(html_path.as_uri(), wait_until="networkidle")
        await page.evaluate("document.fonts.ready")
        await page.pdf(path=str(pdf_path), prefer_css_page_size=True, print_background=True, outline=True, tagged=True)
        await b.close()


TITLE = ("Receipts, Not Answers: An Evidence-First Architecture That Keeps the Reader "
         "Sovereign over AI Health Answers")
AUTHOR = "Jacob E. Thomas"
KEYWORDS = ("evidence sovereignty; retrieval-augmented generation; citation integrity; PubMed; "
            "health misinformation; consumer health information; provenance; large language models")


def abstract_text(md: str) -> str:
    """The abstract paragraph as plain text (arXiv's abstract field takes no markup)."""
    block = md[md.index("::: abstract"):md.index("::: keywords")]
    paras = [p.strip() for p in block.split("\n\n") if p.strip() and not p.strip().startswith((":::", "<p"))]
    text = " ".join(paras)
    text = re.sub(r"\*\*?([^*]+)\*\*?", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def stamp_metadata(pdf: pathlib.Path, md: str) -> None:
    """Title, author, subject and keywords in the PDF's document information."""
    try:
        import pymupdf as fitz
    except ImportError:
        return
    doc = fitz.open(pdf)
    doc.set_metadata({**doc.metadata, "title": TITLE, "author": AUTHOR, "keywords": KEYWORDS,
                      "subject": abstract_text(md).split(". ")[0] + "."})
    doc.saveIncr()


def arxiv_package(md: str, refs: dict, order: list[str]) -> None:
    """preprint/arxiv/: plain-text abstract + every field of the arXiv submission form + pre-flight checks."""
    out = PREPRINT / "arxiv"
    out.mkdir(exist_ok=True)
    abstract = abstract_text(md)
    (out / "abstract.txt").write_text(abstract + "\n", encoding="utf-8")
    import pymupdf as fitz
    doc = fitz.open(OUT_PDF)
    n_pages = doc.page_count
    fonts = {(f[3], f[1]) for page in doc for f in page.get_fonts(full=True)}
    unembedded = [name for name, ext in fonts if ext == "n/a" and name]
    size_mb = OUT_PDF.stat().st_size / 1e6
    n_fig = len(re.findall(r"\*\*Figure \d+\.", md))
    n_tab = len(re.findall(r"<strong>Table \d+\.", md))
    checks = [
        ("Pages (incl. references)", f"{n_pages}", n_pages <= 10),
        ("File size", f"{size_mb:.1f} MB", size_mb < 50),
        ("All fonts embedded", "yes" if not unembedded else ", ".join(unembedded), not unembedded),
        ("Produced by TeX? (arXiv accepts PDF-only uploads only when not TeX-generated)",
         doc.metadata.get("producer", ""), "tex" not in doc.metadata.get("producer", "").lower()),
        ("Abstract length (arXiv limit 1,920 characters)", f"{len(abstract):,}", len(abstract) <= 1920),
        ("PDF title matches form title", doc.metadata.get("title") == TITLE and "yes" or "no",
         doc.metadata.get("title") == TITLE),
    ]
    rows = "\n".join(f"| {k} | {v} | {'✓' if ok else '✗'} |" for k, v, ok in checks)
    sheet = f"""<!-- Generated by paper/build.py. Copy each field into https://arxiv.org/submit -->

# arXiv submission sheet

Upload **`../Tables_Turned_preprint.pdf`** as a PDF-only submission. arXiv accepts a PDF without
source files when the PDF was not produced by TeX; this one is typeset by headless Chromium.

## Pre-flight

| Check | Value | |
|---|---|---|
{rows}

## Form fields

**Title**

{TITLE}

**Authors**

Jacob E. Thomas

**Abstract** ({len(abstract):,} characters; also in `abstract.txt`)

{abstract}

**Comments**

{n_pages} pages, {n_fig} figures, {n_tab} tables. Code, data and every model output: https://github.com/jethomasphd/Turned_Tables/tree/main/preprint. Live tool: https://tables-turned.com

**Primary category**

cs.CY (Computers and Society): "impact of computers on society, computer ethics, information technology and
public policy." The paper's claim is about who holds the evidence when AI answers health questions: a
sociotechnical argument, backed by a controlled study. arXiv has no sociology or computational social science
category; cs.CY is the closest home for that audience.

**Cross-lists** (keep to three; moderators frown on long lists)

cs.DL (Digital Libraries: access to and integrity of the scholarly record) · cs.HC (Human-Computer Interaction:
the reader-in-the-loop design) · cs.IR (Information Retrieval: retrieval, fusion and grounded generation)

**Endorsement**

All cs categories form one endorsement domain, so a single cs endorsement covers the primary category and every
cross-list. See `ENDORSEMENT_REQUEST.md`.

**ACM classes**

H.3.3; H.5.2; J.3

**Keywords** (not an arXiv field; for the PDF and indexing)

{KEYWORDS}

**License**

Your choice at submission. CC BY 4.0 is the most common for preprints and allows journal submission later.

## Notes

- Since January 2026, automatic endorsement needs an institutional email *and* a prior accepted arXiv paper in cs claimed to your account; otherwise an established cs author must endorse you (arXiv staff cannot).
- arXiv CS accepts review and position papers only after peer review. This paper is an empirical study with a new system and a controlled evaluation, so it is neither; keep it framed that way.
- Rate limit (since October 2026): two submissions per calendar month, three active at once.
- arXiv stamps its identifier vertically in the left margin of page 1; the 0.8-inch margin leaves room.
- Rebuild after any edit with `./run_all.sh`; this sheet and `abstract.txt` regenerate with the PDF.
"""
    (out / "SUBMISSION.md").write_text(sheet, encoding="utf-8")
    bad = [k for k, _, ok in checks if not ok]
    print(f"arXiv package -> {out.relative_to(PREPRINT.parent)} "
          + ("(all checks pass)" if not bad else f"(FAILED: {', '.join(bad)})"))


def main() -> None:
    refs = load(PAPER / "references.json")
    md = (PAPER / "manuscript.md").read_text(encoding="utf-8")
    md = fill_numbers(md)
    md_filled = md
    md, order = number_citations(md, refs)
    body = pandoc(md)
    body = re.sub(r'<div class="refs-slot">\s*</div>', lambda m: references_html(order, refs), body)
    body = body.replace('src="../figures/', f'src="{(PREPRINT / "figures").as_uri()}/')
    template = (PAPER / "template.html").read_text(encoding="utf-8")
    html = template.replace("{{BODY}}", body)
    BUILD.mkdir(exist_ok=True)
    out_html = BUILD / "Tables_Turned_preprint.html"
    out_html.write_text(html, encoding="utf-8")
    asyncio.run(print_pdf(out_html, OUT_PDF))
    stamp_metadata(OUT_PDF, md_filled)
    arxiv_package(md_filled, refs, order)
    readme = fill_numbers((PAPER / "README.template.md").read_text(encoding="utf-8"))
    (PREPRINT / "README.md").write_text(readme, encoding="utf-8")
    try:
        import fitz
        n = fitz.open(OUT_PDF).page_count
        print(f"wrote {OUT_PDF.relative_to(PREPRINT.parent)} ({n} pages, {len(order)} references)")
    except ImportError:
        print(f"wrote {OUT_PDF}")


if __name__ == "__main__":
    main()
