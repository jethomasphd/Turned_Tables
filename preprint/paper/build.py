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


def main() -> None:
    refs = load(PAPER / "references.json")
    md = (PAPER / "manuscript.md").read_text(encoding="utf-8")
    md = fill_numbers(md)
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
