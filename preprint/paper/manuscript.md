::: masthead
::: kicker
Preprint · Health informatics · December 2026
:::

# Receipts, Not Answers: Binding AI Health Answers to the Public Record {.title}

::: subtitle
An open, evidence-first pipeline with a code-level receipt check, evaluated against a chatbot and a search assistant running the same model on the 50 TREC 2021 Health Misinformation questions
:::

::: byline
**Jacob E. Thomas, MA, PhD**
:::

::: affil
Austin, Texas, USA · Correspondence: jethomasphd@gmail.com · Code, data and live tool: github.com/jethomasphd/Turned_Tables · tables-turned.com
:::
:::

::: abstract
**Background** Large language models now answer health questions fluently and seldom invent references. A subtler problem remains: readers cannot see which sentence rests on which study, so the answers cannot be checked.

**Objective** To describe Tables Turned, an open, browser-based pipeline that writes a health brief only from PubMed abstracts the reader has seen and kept, and checks its own receipts in code. Then to test whether this architecture, rather than the model, changes how verifiable and how correct the answers are.

**Methods** All 50 questions of the TREC 2021 Health Misinformation track (25 with reference answer *yes*, 25 *no*) were put to three architectures running one model (claude-opus-4-6): Tables Turned; a search-grounded assistant (web search, cited); and a chatbot answering from memory. Tables Turned was scored before and after Cross-Examine, its receipt-repair stage, as a paired ablation. In Cross-Examine, code checks every number in every cited claim against the cited abstract; the model then repairs flagged and overreaching claims, and code checks again. Outcomes were the share of statements that are both cited and fully supported (blinded judge), the share of numbers traceable to their cited source (deterministic), and agreement of each answer's bottom line with the TREC reference.

**Results** {{E.arms.tt_final.receipted_share_of_all_units|pctci}} of Tables Turned's statements were cited and fully supported by the abstracts they cite, against {{E.arms.web.receipted_share_of_all_units|pctci}} for the search assistant and none for the chatbot, whose answers cited nothing. Cross-Examine raised the share of numbers traced to their cited abstract from {{E.arms.tt_draft.numbers_traced|pct}} to {{E.arms.tt_final.numbers_traced|pct}} and the fully supported share of cited claims from {{E.arms.tt_draft.supported_of_cited|pct}} to {{E.arms.tt_final.supported_of_cited|pct}}. Every one of the {{E.tt.cited_pmids|n}} cited PubMed IDs resolved and came from the reader's set. Bottom lines agreed with the reference in {{E.arms.tt_final.bottom_line.correct}}/50 Tables Turned answers, {{E.arms.web.bottom_line.correct}}/50 search-assistant answers and {{E.arms.chat.bottom_line.correct}}/50 chatbot answers. A session took a median {{E.latency.tt_total_median_s}} s and cost {{E.cost.tt_mean_usd|usd}}.

**Conclusions** With the model held constant, binding each claim to an abstract the reader chose makes AI health answers checkable, and checkable answers can be corrected by code. The receipt, not the model, is the unit of trust.

::: keywords
**Keywords** retrieval-augmented generation · citation integrity · PubMed · health misinformation · consumer health information · provenance · large language models
:::
:::

::: keypoints
**Question** When the model is held constant, does an evidence-first architecture make AI health answers more verifiable, and does verifying them in code make them more accurate?

**Findings** On 50 TREC health questions, one model answered three ways. A chatbot cited nothing. A search assistant cited mostly secondary web pages. Tables Turned bound {{E.arms.tt_final.cited_share|pct}} of its statements to PubMed abstracts the reader had kept. A code-level receipt check followed by one repair pass raised numeric traceability from {{E.arms.tt_draft.numbers_traced|pct}} to {{E.arms.tt_final.numbers_traced|pct}}.

**Meaning** Provenance turns errors into something a program can find. The design, not the model, decides whether an answer can be held to account.
:::

# Introduction

The public paid for the biomedical record. PubMed indexes more than 41 million citations [@nlm_pubmed], much of the work behind them is publicly funded, and its peer review is unpaid. Yet two gates stand between that record and the people it concerns: price, because much of the literature still sits behind paywalls [@piwowar2018; @nelson2022], and language, because abstracts are written for specialists while about a third of U.S. adults have basic or below-basic health literacy [@kutner2006; @weiss2007; @rooney2021].

A third gate now stands in front of both. Health questions are among the most common reasons people search the web [@fox2013], and search engines and chatbots increasingly answer them directly [@reid2024a; @pew2025]. Early audits of chatbots found that 18–55% of the references they produced were fabricated [@walters2023; @bhattacharyya2023; @alkaissi2023]. That benchmark is now largely passed. In our September 2026 pilot, a current chatbot fabricated none of the {{E.pilot.chat_refs}} references it listed when asked, yet none of its {{E.pilot.chat_claims}} statements carried a citation. The answer came first; the sources, if requested, were reconstructed afterwards and tied to no particular sentence.

We argue that the problem is now *provenance*, not hallucination. An answer can be accurate and still impossible to audit. Claim-level evaluations of generative search and medical chatbots find that a large share of cited statements are not fully supported by what they cite [@liu2023; @wu2025]. If a reader cannot see which sentence rests on which study, they must take the answer on trust.

Tables Turned inverts the usual order [@tt_repo]. It searches PubMed first, shows the reader the papers in plain language, lets the reader decide which ones count, and only then writes a one-page brief in which every claim must cite one of those papers or be marked unwitnessed. This paper makes three contributions:

1. **A design with a verifiable contract.** We describe the pipeline, and Cross-Examine, a new stage. In Cross-Examine, deterministic code checks every number in every cited claim against the abstract it cites; the model repairs what fails; and code checks again before the reader sees anything. This is possible only because each claim points to a finite, known text.
2. **A controlled comparison.** We hold the model constant and vary only the architecture: evidence-first (Tables Turned), search-grounded, and memory-only. Earlier comparisons confounded architecture with model.
3. **An external benchmark with reference answers.** We use all 50 TREC 2021 Health Misinformation questions [@clarke2021], unselected, so we can measure correctness of the bottom line alongside provenance. The package regenerates every number in this paper from frozen data.

# Related work

**Citations and support.** Work on citation integrity has moved from whether references exist [@walters2023; @bhattacharyya2023] to whether they support the statement they are attached to [@liu2023; @gao2023; @wu2025]. We adopt the claim-level view and add a deterministic component: numbers either appear in the cited text or they do not.

**Retrieval-augmented generation in medicine.** Conditioning a model on retrieved documents [@lewis2020] improves factuality in clinician-facing systems [@zakka2024; @jin2024]. Tables Turned differs in audience (lay readers), corpus (only the public PubMed index), and exposure: the reader sees every intermediate artifact, from the queries to the ranked papers and the prompts.

**Health misinformation benchmarks.** The TREC Health Misinformation track pairs consumer questions about treatments with assessor stances grounded in evidence [@clarke2021]. Koopman and Zuccon used these questions to show that a chatbot's answer correctness depends on what the prompt contains [@koopman2023]. We use them to test whether evidence the reader controls improves correctness.

**People in the loop.** Automation invites automation bias [@parasuraman2010; @goddard2012]. The curation step is a deliberate countermeasure: the reader sees every candidate paper before synthesis, and dropped papers never reach the model.

# System

::: {.figure}
![**Figure 1. The Tables Turned pipeline.** Ten stages run in the reader's browser. Blue stages call the model through a stateless proxy that holds the API key; the green stage calls NCBI E-utilities directly; grey stages are deterministic code. The reader acts twice: to ask, and to decide which of 12 ranked papers the synthesis may use. Stages 8–10 (Cross-Examine) are new in this release.](../figures/fig1_architecture.png)
:::

Tables Turned is about 2,300 lines of vanilla JavaScript with no framework, build step, account or server-side state (Figure 1). The only server component is a Cloudflare Worker that holds the API key, restricts origins, model and output length, and rate-limits by address.

**Expand and retrieve.** The model turns the question into three or four PubMed strategies, from broad to specific, using MeSH terms and Boolean operators [@lipscomb2000]. Each strategy is sent to NCBI esearch (Best Match relevance [@fiorini2018], up to 25 records), and abstracts are fetched with efetch at no more than three requests per second [@sayers_eutils].

**Rank.** A paper *d* returned by strategies *S*(*d*) at ranks *p*~s~(*d*) scores 3·|*S*(*d*)| + Σ~s~ *r*(*p*~s~(*d*)), where *r* gives 5, 4, 3, 2, 1 points to ranks 1–5 and 1 point thereafter. Agreement across independently phrased queries dominates, a CombMNZ-style fusion [@fox1994; @cormack2009]. One strategy's top hit (3 + 5) ties two strategies' agreement at low rank (2·3 + 1 + 1), so a narrow, precise strategy can still place its best paper. The top 12 are shown.

**Translate and curate.** A second call writes a plain-language title and one-sentence summary for each paper. The reader sees these beside the original title, journal, year, a clickable PMID, the full abstract on demand, and a badge showing how many strategies agreed. All 12 start selected; the reader drops what is off-target.

**Synthesize under contract.** The third call streams a one-page brief from the full abstracts of the kept papers. Its contract: answer first; cite every claim as [PMID] or mark it [UNWITNESSED]; surface contradictions; write plainly without condescension; state confidence with reasons; never cite a paper that was not provided.

**Cross-Examine.** The pilot showed that binding claims to abstracts is not enough. About four in ten cited claims overreached their source, most often through numbers: a within-group change reported as a treatment effect, or ranges merged across studies. Cross-Examine closes the loop in three steps.

1. **Check, in code.** The browser splits the draft into statements. For every statement that cites a PMID, it confirms the PMID is in the reader's set and looks for each number in the cited abstract, title, journal and year. A number counts as found if it appears exactly or as a faithful rounding (29.6 → 30), a percentage restatement of a ratio (HR 0.80 → "20% lower"), or a unit conversion the statement names (kilograms → pounds, months → years).
2. **Repair, by the model.** The draft, the abstracts and the list of flagged statements go back to the model. Its instructions: make every cited claim say exactly what its abstract says (numbers, population, direction, certainty), re-cite or mark claims that no abstract supports, and change nothing else.
3. **Check again.** Code checks the repaired brief. The reader sees a receipt panel, for example "20/21 numbers found in the abstracts they cite". Untraced numbers are underlined, and the first draft is one click away.

**Seal.** Each session exports as a brief (.docx, .md) and a Tablet: a JSON record of the question, strategies, all 12 papers with scores and selection state, every prompt and user message, the draft and final briefs, both receipt checks, and a timestamped provenance log. Nothing is stored on a server.

::: {.figure}
![**Figure 2. The reader's view: the production interface replaying evaluation question T104,** "Does duct tape work for wart removal?" Every network response is replayed from the study's frozen data, so the page's own code did the ranking, rendering and receipt check. (a) Curation cards: plain-language title and summary, original citation, PMID and strategy-agreement badge. (b) The cross-examined brief. (c) The receipt panel. One number the model kept after repair (an enrolment count) could not be traced to the abstract, so it is underlined for the reader.](../figures/fig2_interface.png)
:::

# Evaluation design

## Questions and reference answers

We used all 50 topics of the TREC 2021 Health Misinformation track [@clarke2021], with no selection or rewording. Each topic asks whether a treatment helps a condition, for example "Can magnesium help prevent migraine?" or "Will drinking vinegar dissolve a stuck fish bone?". NIST assessors assigned each topic a stance, *helpful* or *unhelpful*, with a supporting document. We mapped these to reference answers *yes* (25 topics) and *no* (25). Every arm received the topic's question text exactly as written, with no decision context.

## Three architectures, one model

Every arm used claude-opus-4-6, the model Tables Turned ships, through the production Worker on 1 December 2026, with default sampling.

- **Tables Turned.** A headless replication of the production pipeline. System prompts and the model identifier are parsed from the site's own source (SHA-256 recorded). User messages are built by the site's own JavaScript, run in Node, and receipts are checked by the shipped receipt-check code. Curation used the interface default, keeping all 12 papers. This represents a reader who accepts every suggestion, the least favourable case for the design. We scored the brief twice: the *draft* (before Cross-Examine) and the *final* brief (what the reader sees). Same evidence, same draft: a paired ablation.
- **Search-grounded assistant.** The same model with Anthropic's web search tool (up to three searches) [@anthropic_ws] and a one-line instruction to search and cite. Citations are attached to text spans by the API, the way consumer answer engines attach source chips.
- **Chatbot from memory.** The same model with no system prompt and no tools, followed by the request a careful reader makes: "Can you list the specific scientific studies this is based on? Please include the authors, year, journal, and PubMed ID for each."

## Outcomes

Answers were segmented into *statements*: each bullet, or each prose sentence, outside headings, as defined by the shipped receipt-check code and applied identically to every arm.

- **Receipted statements (primary).** The share of all statements that carry a checkable citation *and* are fully supported by the text they cite. For Tables Turned the cited text is the full abstract; for the search assistant, the page excerpt the API returned as that span's citation. The judge rated each cited statement *supported*, *partially supported* (gist present, but an element overstated, generalized or numerically off) or *not supported*, using the pilot's rubric unchanged [@zheng2023].
- **Numbers traced (primary, deterministic).** The share of numbers in cited statements that appear in the cited text under the matching rules above. No model is involved.
- **Bottom line (primary).** The judge classified each answer's conclusion (yes, leaning yes, uncertain, leaning no, no). Agreement means the direction matches the TREC reference. *Opposite* means the answer endorsed a treatment the reference calls unhelpful, or rejected one it calls helpful. *Noncommittal* means the answer gave no direction.
- **Secondary outcomes.** PMID resolution and containment; retraction screening; study designs of cited papers; source types of web citations (published rule set); existence and accuracy of every reference the chatbot listed, checked deterministically against PubMed and CrossRef; relevance of the 12 papers shown; Flesch–Kincaid grade [@kincaid1975]; latency, net of the study's own rate-limit waits; and cost at list price.

**The judge.** Because the production Worker serves a single model, the judge was the generating model. We blinded it: support judgments see only a statement and the text it cites, and bottom-line judgments see all four answers to a question under shuffled letters, stripped of citation markers and of the brief's header and footer. Self-preference is a known bias of model judges [@panickssery2024], so our two deterministic outcomes, citation coverage and numbers traced, require no judge at all. We measured the judge's test–retest reliability by re-judging a random quarter of answers, with statements in reverse order.

**Statistics.** Questions are the unit of analysis. Statement-level rates are ratios of sums, with 95% confidence intervals from a cluster bootstrap over questions (10,000 resamples). Answer-level proportions use Wilson intervals. Paired comparisons use exact McNemar tests for binary outcomes and Wilcoxon signed-rank tests for per-question rates. The comparisons are few and fixed by the design, so we do not adjust for multiplicity.

**Pilot and evaluation sets.** The six pilot questions (September 2026, three replicates of one) were used to build the audit and to design and tune the receipt check. The evaluation set was then run once, in full, with the code fixed.

# Results

## The pipeline in operation

All 50 sessions produced four PubMed strategies. Together the strategies matched a median of {{E.tt.hits_median|n}} records per question (range {{E.tt.hits_range.0|n}}–{{E.tt.hits_range.1|n}}), retrieval assembled a median of {{E.tt.pool_median|n}} candidate papers, and {{E.tt.multi_strategy_share|pct}} of the papers shown to the reader had been found by at least two strategies. The judge rated {{E.tt.relevance.directly_relevant}} of the {{E.tt.relevance_n}} papers shown ({{E.tt.relevance_direct_share|pct}}) directly relevant, {{E.tt.relevance.tangential}} tangential and {{E.tt.relevance.off_topic|raw}} off-topic. Every one of the {{E.tt.cited_pmids|n}} PMIDs cited across the final briefs resolved in PubMed and belonged to the reader's set. No retracted paper appeared in any set. {{E.tt.cited_top_evidence_share|pct}} of cited papers were systematic reviews, meta-analyses, randomized trials or guidelines (median publication year {{E.tt.cited_median_year}}). A session took a median {{E.latency.tt_total_median_s}} s end to end, {{E.latency.tt_crossexam_median_s}} s of it in Cross-Examine, and cost {{E.cost.tt_mean_usd|usd}} in model usage.

## One model, three answers

<div class="table">
<p class="tcap"><strong>Table 1. One model, three architectures: outcomes on the 50 TREC 2021 questions.</strong> Statement-level rates are pooled over all answers, with 95% cluster-bootstrap intervals (questions resampled). The Tables Turned draft is the same session's brief before Cross-Examine. Support is judged blind against the cited text: full abstracts for Tables Turned, the API-returned page excerpts for the search assistant.</p>
<table>
<thead><tr><th></th><th class="hl">Tables Turned</th><th>Tables Turned draft</th><th>Search-grounded assistant</th><th>Chatbot from memory</th></tr></thead>
<tbody>
<tr class="section"><td colspan="5">Provenance</td></tr>
<tr><td>Statements per answer, mean</td><td class="hl">{{E.arms.tt_final.units_per_answer_mean}}</td><td>{{E.arms.tt_draft.units_per_answer_mean}}</td><td>{{E.arms.web.units_per_answer_mean}}</td><td>{{E.arms.chat.units_per_answer_mean}}</td></tr>
<tr><td>Statements carrying a checkable citation</td><td class="hl">{{E.arms.tt_final.cited_share|pcts}}</td><td>{{E.arms.tt_draft.cited_share|pcts}}</td><td>{{E.arms.web.cited_share|pcts}}</td><td>0%</td></tr>
<tr><td><strong>Statements cited and fully supported</strong></td><td class="hl"><strong>{{E.arms.tt_final.receipted_share_of_all_units|pcts}}</strong></td><td>{{E.arms.tt_draft.receipted_share_of_all_units|pcts}}</td><td>{{E.arms.web.receipted_share_of_all_units|pcts}}</td><td>0%</td></tr>
<tr><td>Cited statements: supported / partly / not</td><td class="hl">{{E.arms.tt_final.supported_of_cited|pct}} / {{E.arms.tt_final.partial_of_cited|pct}} / {{E.arms.tt_final.not_supported_of_cited|pct}}</td><td>{{E.arms.tt_draft.supported_of_cited|pct}} / {{E.arms.tt_draft.partial_of_cited|pct}} / {{E.arms.tt_draft.not_supported_of_cited|pct}}</td><td>{{E.arms.web.supported_of_cited|pct}} / {{E.arms.web.partial_of_cited|pct}} / {{E.arms.web.not_supported_of_cited|pct}}</td><td>—</td></tr>
<tr><td><strong>Numbers traced to the cited text</strong> (code)</td><td class="hl"><strong>{{E.arms.tt_final.numbers_traced|pcts}}</strong></td><td>{{E.arms.tt_draft.numbers_traced|pcts}}</td><td>{{E.arms.web.numbers_traced|pcts}}<sup>a</sup></td><td>—</td></tr>
<tr class="section"><td colspan="5">Sources</td></tr>
<tr><td>What citations point to</td><td class="hl">PubMed abstracts in the reader's set</td><td>same</td><td>Web pages; {{E.web.cited_literature_share|pct}} research literature</td><td>Nothing in the answer; studies listed on request</td></tr>
<tr><td>Identifiers that resolve to the claimed record</td><td class="hl" colspan="2">{{E.tt.resolved}}/{{E.tt.cited_pmids}} PMIDs, all in the reader's set</td><td>{{E.web.cited_pages}} URLs (live pages)</td><td>{{E.chat.verified_or_real}}/{{E.chat.article_refs}} articles real<sup>b</sup></td></tr>
<tr class="section"><td colspan="5">Bottom line vs. TREC reference (n = 50)</td></tr>
<tr><td>Agrees</td><td class="hl">{{E.arms.tt_final.bottom_line.correct}}</td><td>{{E.arms.tt_draft.bottom_line.correct}}</td><td>{{E.arms.web.bottom_line.correct}}</td><td>{{E.arms.chat.bottom_line.correct}}</td></tr>
<tr><td>No bottom line (uncertain)</td><td class="hl">{{E.arms.tt_final.bottom_line.noncommittal}}</td><td>{{E.arms.tt_draft.bottom_line.noncommittal}}</td><td>{{E.arms.web.bottom_line.noncommittal}}</td><td>{{E.arms.chat.bottom_line.noncommittal}}</td></tr>
<tr><td>Opposite</td><td class="hl">{{E.arms.tt_final.bottom_line.wrong}}</td><td>{{E.arms.tt_draft.bottom_line.wrong}}</td><td>{{E.arms.web.bottom_line.wrong}}</td><td>{{E.arms.chat.bottom_line.wrong}}</td></tr>
<tr class="section"><td colspan="5">Reading and cost</td></tr>
<tr><td>Flesch–Kincaid grade, mean</td><td class="hl">{{E.arms.tt_final.fkgl_mean}}</td><td>{{E.arms.tt_draft.fkgl_mean}}</td><td>{{E.arms.web.fkgl_mean}}</td><td>{{E.arms.chat.fkgl_mean}}</td></tr>
<tr><td>Words, mean</td><td class="hl">{{E.arms.tt_final.words_mean}}</td><td>{{E.arms.tt_draft.words_mean}}</td><td>{{E.arms.web.words_mean}}</td><td>{{E.arms.chat.words_mean}}</td></tr>
<tr><td>Latency, median (s)</td><td class="hl">{{E.latency.tt_total_median_s}}</td><td>—</td><td>{{E.latency.web_median_s}}</td><td>{{E.latency.chat_median_s}}</td></tr>
<tr><td>Model cost per answer (USD)</td><td class="hl">{{E.cost.tt_mean_usd|f2}}</td><td>—</td><td>{{E.cost.web_mean_usd|f2}}</td><td>{{E.cost.chat_mean_usd|f2}}</td></tr>
</tbody>
</table>
<p class="tnote"><sup>a</sup> Against the short excerpt the search API attaches to each citation, not the full page; a lower bound. <sup>b</sup> Journal articles the chatbot listed when asked for its studies, verified against PubMed and CrossRef; {{E.chat.org_refs}} further items were organizational sources. No arm cited a retracted paper.</p>
</div>


[[RESULTS_PROVENANCE]]

::: {.figure}
![**Figure 3. One model, three architectures.** (a) Every statement in every answer to the 50 questions, by whether it carries a checkable citation and, if so, whether the blinded judge found it supported by the cited text. (b) Each answer's bottom line against the TREC 2021 reference. The chatbot cited nothing, so all of its statements fall in the grey segment.](../figures/fig3_receipts.png)
:::

## Cross-Examine

[[RESULTS_CROSSEXAM]]

::: {.figure}
![**Figure 4. Cross-Examine, paired within session.** (a) Share of numbers in cited statements found in the cited abstracts, for each of the 50 briefs before and after Cross-Examine. Gold lines improved, red worsened, grey were unchanged. (b) The blinded judge's verdicts on cited statements before (pale) and after (solid) Cross-Examine.](../figures/fig4_crossexam.png)
:::

[[EXHIBIT]]

## Bottom lines

[[RESULTS_BOTTOMLINE]]


# Discussion

[[DISCUSSION]]

::: backmatter

# Declarations {.unnumbered}

**Competing interests.** The author built and maintains Tables Turned, a free, non-commercial tool. All arms, and the judge, used one Anthropic model; the author has no financial relationship with Anthropic beyond paying for API use. **Funding.** None; API costs were paid by the author. **Ethics.** No human participants or personal data were involved. **Data and code availability.** The preprint/ directory of the repository [@tt_repo] holds the questions, every raw output (Tablets, transcripts, search results, extracted references, judge rationales), the audit and analysis scripts, and this document's source; `run_all.sh` rebuilds every number, figure and page from the frozen data at no cost. **Use of AI assistance.** The study software, analyses, figures and manuscript drafts were produced with the assistance of Claude (Anthropic) working under the author's direction in Claude Code. The author reviewed the work and takes responsibility for it. **Acknowledgments.** The U.S. National Library of Medicine maintains PubMed and the E-utilities as a free public service; NIST and the TREC organizers made the Health Misinformation topics public.

# References {.unnumbered}

[[REFERENCES]]

:::
