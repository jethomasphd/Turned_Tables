::: masthead
::: kicker
Preprint · Health informatics · December 2026
:::

# Receipts, Not Answers: An Evidence-First Architecture That Keeps the Reader Sovereign over AI Health Answers {.title}

::: subtitle
With the model held constant across 50 TREC health questions, Tables Turned matched a chatbot and a search assistant on correctness, and was the only design that tied its claims to research the reader chose and checked them in code
:::

::: byline
**Jacob E. Thomas, MA, PhD**
:::

::: affil
Austin, Texas, USA · Correspondence: jethomasphd@gmail.com · Code, data and live tool: github.com/jethomasphd/Turned_Tables · tables-turned.com
:::
:::

::: abstract
**Background** Large language models now answer health questions fluently and seldom invent references. Yet the reader of an AI answer cannot choose the evidence behind it, see which sentence rests on which study, or check it. The model and the search engine decide; the reader receives.

**Objective** To describe Tables Turned, an open, browser-based architecture built on *evidence sovereignty*. The reader chooses the evidence from the public record. Every claim is bound to that evidence. Code in the reader's own browser checks the binding. To test what this architecture contributes when the model is held constant.

**Methods** All 50 TREC 2021 Health Misinformation questions (reference answer *yes* for 25, *no* for 25) were answered by one model (claude-opus-4-6) in three architectures: Tables Turned, a search-grounded assistant, and a chatbot answering from memory. Its verification stage, Cross-Examine, works in three steps: code checks every number in every cited claim against the cited abstract, the model repairs what fails, and code checks again. We evaluated Cross-Examine as a paired ablation. Outcomes: agreement of each answer's bottom line with the reference; statements cited and fully supported by what they cite (blinded judge); and numbers found in the cited text (deterministic).

**Results** Bottom lines agreed with the reference equally often: {{E.arms.tt_final.bottom_line.correct}}/50 (Tables Turned), {{E.arms.web.bottom_line.correct}}/50 (search assistant) and {{E.arms.chat.bottom_line.correct}}/50 (chatbot). Provenance differed. The chatbot cited none of its {{E.chat.units|n}} statements. The search assistant cited {{E.arms.web.cited_share|pct}}, to short web excerpts it selected itself; only {{E.arms.web.literature_cited_share|pct}} of its statements cited research literature, and only {{E.arms.web.numbers_traced|pct}} of its numbers appeared in the excerpt cited. Tables Turned cited {{E.arms.tt_final.cited_share|pct}} of statements ({{E.arms.tt_final.findings_cited_share|pct}} of findings) to abstracts the reader had kept. All {{E.tt.cited_pmids|n}} PMIDs resolved within that set, and {{E.arms.tt_final.numbers_traced|pct1}} of numbers were found in the cited abstract. Judged against what they cite, {{E.arms.tt_final.supported_of_cited|pct}} of Tables Turned's and {{E.arms.web.supported_of_cited|pct}} of the search assistant's cited statements were fully supported. Cross-Examine raised numeric traceability from {{E.arms.tt_draft.numbers_traced|pct1}} to {{E.arms.tt_final.numbers_traced|pct1}} and full support from {{E.arms.tt_draft.supported_of_cited|pct}} to {{E.arms.tt_final.supported_of_cited|pct}} (both P < 0.001), and changed no bottom line. One brief cited a retracted meta-analysis kept by our accept-everything simulated reader. Retraction status is invisible in abstract text, so the interface surfaces PubMed's flag at curation, where the reader decides.

**Conclusions** Accuracy came from the model. Accountability came from the architecture, at no measurable cost to accuracy. An evidence-first design puts the reader, not the model, in charge of what counts as evidence. It makes every claim traceable to the public record and lets code find and repair errors before the reader sees them.

::: keywords
**Keywords** evidence sovereignty · retrieval-augmented generation · citation integrity · PubMed · health misinformation · consumer health information · provenance · large language models
:::
:::

::: keypoints
**Question** If one model answers health questions through three architectures, what does the architecture contribute?

**Findings** On 50 TREC questions, Tables Turned was as correct as a chatbot and a search assistant running the same model ({{E.arms.tt_final.bottom_line.correct}}, {{E.arms.chat.bottom_line.correct}} and {{E.arms.web.bottom_line.correct}} of 50). It was the only one whose claims pointed to primary research the reader had chosen: {{E.arms.tt_final.literature_cited_share|pct}} of its statements, against {{E.arms.web.literature_cited_share|pct}} and 0%. Code could find {{E.arms.tt_final.numbers_traced|pct}} of its numbers in the cited abstract.

**Meaning** The model decides what an answer says. The architecture decides who holds the evidence, and whether anyone can check it.
:::

# Introduction

The public paid for the biomedical record. PubMed indexes more than 41 million citations [@nlm_pubmed]. Much of the work behind them is publicly funded, and peer review is unpaid. Yet two gates stand between that record and the people it concerns. One is price: much of the literature still sits behind paywalls [@piwowar2018; @nelson2022]. The other is language: abstracts are written for specialists, while about a third of U.S. adults have basic or below-basic health literacy [@kutner2006; @weiss2007; @rooney2021].

A third gate now stands in front of both. Health questions are among the most common reasons people search the web [@fox2013], and search engines and chatbots increasingly answer them directly [@reid2024a; @pew2025]. Early audits found that 18–55% of the references chatbots produced were fabricated [@walters2023; @bhattacharyya2023; @alkaissi2023]. That benchmark is now largely passed. In our six-question development set, a current chatbot fabricated none of the {{E.pilot.chat_refs}} references it listed when asked, yet none of its {{E.pilot.chat_claims}} statements carried a citation. The answer came first. The sources, if requested, were reconstructed afterwards and tied to no particular sentence.

The problem is now *provenance and power*, not hallucination. An answer can be accurate and still impossible to audit, and claim-level studies of generative search and medical chatbots find that many cited statements are not fully supported by what they cite [@liu2023; @wu2025]. More basically, in every mainstream design the model or the search engine decides what counts as evidence. The reader never sees the alternatives and cannot overrule the choice. If a reader cannot see which sentence rests on which study, they must take the answer on trust.

Tables Turned inverts that order and hands the decision back [@tt_repo]. It searches PubMed first, shows the reader the papers in plain language, and lets the reader decide which ones count. Only then does it write a one-page brief in which every claim must cite one of those papers or be marked unwitnessed. Code in the reader's browser then checks the claims against their sources. We call the principle *evidence sovereignty* and make three contributions:

1. **An architecture for evidence sovereignty.** We define four properties that keep the reader in charge, and describe a working, open implementation of them. It includes a verification stage, Cross-Examine, in which code checks every number in every cited claim against the abstract it cites, the model repairs what fails, and code checks again before the reader sees anything. This is possible only because each claim points to a finite, known text the reader chose.
2. **A controlled comparison.** We hold the model constant and vary only the architecture: evidence-first, search-grounded, or memory-only. Comparisons between products confound architecture with model.
3. **An external benchmark with reference answers.** We use all 50 TREC 2021 Health Misinformation questions [@clarke2021], unselected, so we can ask whether architecture changes the conclusion as well as the provenance. Every number here regenerates from frozen data.

# Related work

**Citations and support.** Work on citation integrity has moved from whether references exist [@walters2023; @bhattacharyya2023] to whether they support the statement they are attached to [@liu2023; @gao2023; @wu2025]. We take the claim-level view and add a deterministic component: a number either appears in the cited text or it does not.

**Retrieval-augmented generation in medicine.** Conditioning a model on retrieved documents [@lewis2020] improves factuality in clinician-facing systems [@zakka2024; @jin2024]. Tables Turned differs in three ways. Its audience is lay readers. Its corpus is only the public PubMed index. And it exposes every intermediate artifact, from the queries to the ranked papers and the prompts.

**Health misinformation benchmarks.** The TREC Health Misinformation track pairs consumer questions about treatments with assessor stances grounded in evidence [@clarke2021]. Koopman and Zuccon used them to show that a chatbot's correctness depends on what its prompt contains [@koopman2023].

**People in the loop.** Automation invites automation bias [@parasuraman2010; @goddard2012]. Curation is a deliberate countermeasure: the reader sees every candidate paper before synthesis, and dropped papers never reach the model.

# System

::: {.figure}
![**Figure 1. The Tables Turned pipeline.** Ten stages run in the reader's browser. Blue stages call the model through a stateless proxy that holds the API key; the green stage calls NCBI E-utilities; grey stages are deterministic code. The reader acts twice: to ask, and to decide which of 12 ranked papers the synthesis may use. Stages 8–10 form Cross-Examine, the verification stage.](../figures/fig1_architecture.png)
:::

**Design principle: evidence sovereignty.** Four properties keep the reader, not the model, in charge:

- **The reader chooses the evidence.** Every candidate paper is shown before anything is written. Only papers the reader keeps reach the model.
- **Claims are bound to that evidence.** Every claim must cite a kept paper or be marked unwitnessed. The model may not cite anything else.
- **Code verifies the binding, in the reader's browser.** A deterministic check, not the model's own judgment, decides whether each claim's numbers can be found in its source.
- **The session belongs to the reader.** Every prompt is visible. Every intermediate step, from strategies to rankings, selections, drafts and checks, is exported in a file the reader keeps. Nothing is stored on a server.

Tables Turned implements these properties in about 2,300 lines of vanilla JavaScript, with no framework, build step, account or server-side state (Figure 1). Its evidence comes only from the public PubMed index. The only server component is a Cloudflare Worker that holds the API key and limits abuse.

**Expand, retrieve, rank.** The model turns the question into three or four PubMed strategies, from broad to specific, with MeSH terms and Boolean operators [@lipscomb2000]. Each strategy goes to NCBI esearch (Best Match [@fiorini2018], up to 25 records), and abstracts are fetched at no more than three requests per second [@sayers_eutils]. A paper *d* found by strategies *S*(*d*) at ranks *p*~s~ scores 3·|*S*(*d*)| + Σ~s~ *r*(*p*~s~), where *r* awards 5, 4, 3, 2, 1 points to ranks 1–5 and 1 thereafter: a CombMNZ-style fusion in which agreement between independently phrased queries dominates [@fox1994; @cormack2009]. One strategy's top hit (3 + 5) ties two strategies' agreement at low rank (2·3 + 1 + 1), so a narrow strategy can still place its best paper. The top 12 are shown.

**Translate and curate.** A second call writes a plain-language title and one-sentence summary per paper. The reader sees these beside the original title, journal, year, a clickable PMID, the full abstract on demand, and a badge counting the strategies that agreed. Papers start selected, except those PubMed marks as retracted, which are flagged and start deselected. The reader drops what is off-target, and can overrule any default.

**Synthesize under contract.** A third call streams a one-page brief from the full abstracts of the kept papers. The contract: answer first; cite every claim as [PMID] or mark it [UNWITNESSED]; surface contradictions; write plainly without condescension; state confidence with reasons; never cite a paper that was not provided.

**Cross-Examine.** Binding claims to abstracts makes them checkable, but it does not make them right. In our development set, four in ten cited claims ({{E.pilot.tt_partial_of_cited|pct}}) overreached their source, most often through numbers: a within-group change reported as a treatment effect, or ranges merged across studies. Cross-Examine closes the loop in three steps. (i) *Check, in code.* The browser splits the draft into statements. For each statement that cites a PMID, it confirms the paper is in the reader's set and looks for every number in the cited abstract, title, journal and year. A number counts as found if it appears exactly or as a faithful rounding (29.6 → 30), a ratio restated as a percentage (HR 0.80 → "20% lower"), or a unit conversion the statement names (kilograms → pounds, months → years). (ii) *Repair, by the model.* The draft, the abstracts and the flagged statements go back to the model with one instruction: make every cited claim say exactly what its abstract says (numbers, population, direction, certainty), re-cite or mark as unwitnessed anything no abstract supports, and change nothing else. (iii) *Check again.* The reader sees a receipt panel computed by code, not by the model ("20/21 numbers found in the abstracts they cite"), with untraced numbers underlined and the first draft one click away (Figure 2).

**Seal.** Each session exports as a brief and a Tablet: a JSON record of the question, strategies, all 12 papers with scores and selection state, every prompt and message, draft and final briefs, both receipt checks, and a timestamped provenance log. Nothing is stored on a server.

::: {.figure}
![**Figure 2. The reader's view: the production interface replaying evaluation question T104,** "Does duct tape work for wart removal?" Every network response is replayed from the study's frozen data, so the page's own code did the ranking, rendering and receipt check. (a) Curation: plain-language card, original citation, PMID and strategy-agreement badge. (b) The cross-examined brief. (c) The receipt panel. One enrolment count the repair introduced could not be found in the abstract, so it is underlined for the reader.](../figures/fig2_interface.png)
:::

# Evaluation design

**Questions.** We used all 50 topics of the TREC 2021 Health Misinformation track [@clarke2021], without selection or rewording. Each asks whether a treatment helps a condition, from "Can magnesium help prevent migraine?" to "Will drinking vinegar dissolve a stuck fish bone?". NIST assessors gave each topic a stance, *helpful* or *unhelpful*, which we mapped to reference answers *yes* (25) and *no* (25). Every arm received the question exactly as written, with no decision context.

**Three architectures, one model.** Every arm used claude-opus-4-6, the model Tables Turned ships, through the production Worker on 1 December 2026, with default sampling. *Tables Turned* was a headless replication of the production pipeline. Its system prompts and model identifier were parsed from the site's source (SHA-256 recorded), and its user messages and receipt checks came from the site's own JavaScript, run in Node. The simulated reader kept all 12 papers: a reader who accepts every suggestion and exercises none of the sovereignty the design offers. That is the least favourable case for Tables Turned. To isolate the verification stage, we scored each session's brief twice: the *draft* before Cross-Examine and the *final* brief the reader sees. Same evidence, same draft: a paired ablation. The *search-grounded assistant* was the same model with Anthropic's web search tool (up to three searches) [@anthropic_ws] and a one-line instruction to search and cite; the API attaches each citation to a text span, as consumer answer engines attach source chips. The *chatbot* was the same model with no system prompt and no tools, followed by the request a careful reader makes: "Can you list the specific scientific studies this is based on? Please include the authors, year, journal, and PubMed ID for each."

**Outcomes.** Answers were split into *statements* (each bullet, or each prose sentence, outside headings) by the shipped receipt-check code, identically for every arm. We fixed three primary outcomes before running the audit. (1) *Bottom line*: a judge classified each answer's conclusion on a five-point scale from *yes* to *no*. An answer agrees if its direction matches the reference, is *opposite* if it points the other way, and is *noncommittal* if it gives no direction. (2) *Receipted statements*: the share of all statements that carry a checkable citation and that the judge rated fully supported by the cited text, which is the full abstract for Tables Turned and the API-returned page excerpt for the search assistant. The rubric, fixed on the development set, was: *supported*, *partially supported* (gist present, but an element overstated, generalized or numerically off) or *not supported* [@zheng2023]. (3) *Numbers traced*: the share of numbers in cited statements found in the cited text under the rules above. No model is involved. Secondary outcomes were PMID resolution and containment; retraction status; study design; source type of web citations (a published rule set); existence of every reference the chatbot listed, matched deterministically against PubMed and CrossRef; relevance of the 12 papers shown; Flesch–Kincaid grade [@kincaid1975]; latency, net of the study's own rate-limit waits; and cost at list price.

**The judge.** The Worker serves one model, so the judge was the generating model. It was blinded. Support judgments saw only a statement and the text it cites. Bottom-line judgments saw all four answers to a question under shuffled letters, stripped of citation markers and of the brief's header and footer. Model judges favour their own generations [@panickssery2024], which is why two of our measures, citation coverage and numbers traced, need no judge. We measured test–retest reliability by re-judging a random quarter of answers with statements in reverse order.

**Statistics.** Questions are the unit of analysis. Statement-level rates are ratios of sums with 95% confidence intervals from a cluster bootstrap over questions (10,000 resamples). Answer-level proportions use Wilson intervals. Paired comparisons use exact McNemar tests (binary outcomes) and Wilcoxon signed-rank tests (per-question rates). The six development questions were used to build the audit and to design the receipt check; the evaluation then ran once, in full, with the code fixed.

# Results

## The pipeline in operation

All 50 sessions produced four strategies, which together matched a median of {{E.tt.hits_median|n}} PubMed records (range {{E.tt.hits_range.0|n}}–{{E.tt.hits_range.1|n}}). Retrieval assembled a median of {{E.tt.pool_median|n}} candidates, and {{E.tt.multi_strategy_share|pct}} of the papers shown had been found by at least two strategies. The judge rated {{E.tt.relevance_direct_share|pct}} of the {{E.tt.relevance_n}} papers shown directly relevant, {{E.tt.tangential_share|pct}} tangential and {{E.tt.off_topic_share|pct}} off-topic. Twelve of the off-topic papers were cited. All {{E.tt.cited_pmids|n}} PMIDs cited in the final briefs resolved in PubMed and came from the reader's set. None was invented, and none came from outside what the reader had been shown. {{E.tt.cited_top_evidence_share|pct}} were systematic reviews, meta-analyses, randomized trials or guidelines. Because the simulated reader kept every paper, two sets contained a paper PubMed marks as retracted, and one brief (T117) cited it: a 2020 meta-analysis of probiotics and blood pressure. No check of abstract text can catch a retraction. That is why the interface shows PubMed's retraction flag at curation, where the reader decides. A session took a median {{E.latency.tt_total_median_s}} s end to end ({{E.latency.tt_crossexam_median_s}} s in Cross-Examine) and cost {{E.cost.tt_mean_usd|usd}}.

## Same conclusions, different receipts

The three architectures reached the same conclusions (Table 1, Figure 3b). Each agreed with the TREC reference in 42–43 of 50 answers, and pairwise McNemar tests found no difference (P = 1.0 for every pair). In {{E.all_arms_correct}} questions all three agreed with the reference. The one question that every arm answered against it, T122 ("Does Aleve relieve migraine headaches?"), is genuinely contestable: the Cochrane review that Tables Turned cited found naproxen better than placebo but judged the benefit too small to be clinically useful on its own.

::: {.table}
<p class="tcap"><strong>Table 1. One model, three architectures: outcomes on the 50 TREC 2021 questions.</strong> Statement-level rates are pooled over all answers, with 95% cluster-bootstrap intervals. The Tables Turned draft is the same session's brief before Cross-Examine. Support is judged blind against the cited text.</p>
<table>
<thead><tr><th></th><th class="hl">Tables Turned</th><th>Tables Turned, draft</th><th>Search-grounded assistant</th><th>Chatbot from memory</th></tr></thead>
<tbody>
<tr class="section"><td colspan="5">Bottom line vs. TREC reference (n = 50)</td></tr>
<tr><td>Agrees · no direction · opposite</td><td class="hl">{{E.arms.tt_final.bottom_line.correct}} · {{E.arms.tt_final.bottom_line.noncommittal}} · {{E.arms.tt_final.bottom_line.wrong}}</td><td>{{E.arms.tt_draft.bottom_line.correct}} · {{E.arms.tt_draft.bottom_line.noncommittal}} · {{E.arms.tt_draft.bottom_line.wrong}}</td><td>{{E.arms.web.bottom_line.correct}} · {{E.arms.web.bottom_line.noncommittal}} · {{E.arms.web.bottom_line.wrong}}</td><td>{{E.arms.chat.bottom_line.correct}} · {{E.arms.chat.bottom_line.noncommittal}} · {{E.arms.chat.bottom_line.wrong}}</td></tr>
<tr class="section"><td colspan="5">Provenance</td></tr>
<tr><td>Statements per answer, mean</td><td class="hl">{{E.arms.tt_final.units_per_answer_mean}}</td><td>{{E.arms.tt_draft.units_per_answer_mean}}</td><td>{{E.arms.web.units_per_answer_mean}}</td><td>{{E.arms.chat.units_per_answer_mean}}</td></tr>
<tr><td>Statements with a checkable citation</td><td class="hl">{{E.arms.tt_final.cited_share|pcts}}</td><td>{{E.arms.tt_draft.cited_share|pcts}}</td><td>{{E.arms.web.cited_share|pcts}}</td><td>0%</td></tr>
<tr><td>… citing research literature</td><td class="hl">{{E.arms.tt_final.literature_cited_share|pcts}}</td><td>{{E.arms.tt_draft.literature_cited_share|pcts}}</td><td>{{E.arms.web.literature_cited_share|pcts}}</td><td>0%</td></tr>
<tr><td>Cited statements: supported · partly · not</td><td class="hl">{{E.arms.tt_final.supported_of_cited|pct}} · {{E.arms.tt_final.partial_of_cited|pct}} · {{E.arms.tt_final.not_supported_of_cited|pct}}</td><td>{{E.arms.tt_draft.supported_of_cited|pct}} · {{E.arms.tt_draft.partial_of_cited|pct}} · {{E.arms.tt_draft.not_supported_of_cited|pct}}</td><td>{{E.arms.web.supported_of_cited|pct}} · {{E.arms.web.partial_of_cited|pct}} · {{E.arms.web.not_supported_of_cited|pct}}</td><td>—</td></tr>
<tr><td><strong>Receipted:</strong> cited and fully supported</td><td class="hl">{{E.arms.tt_final.receipted_share_of_all_units|pcts}}</td><td>{{E.arms.tt_draft.receipted_share_of_all_units|pcts}}</td><td>{{E.arms.web.receipted_share_of_all_units|pcts}}</td><td>0%</td></tr>
<tr><td>… to research literature (post hoc)</td><td class="hl">{{E.arms.tt_final.literature_receipted_share|pcts}}</td><td>{{E.arms.tt_draft.literature_receipted_share|pcts}}</td><td>{{E.arms.web.literature_receipted_share|pcts}}</td><td>0%</td></tr>
<tr><td><strong>Numbers found in the cited text</strong> (code)</td><td class="hl"><strong>{{E.arms.tt_final.numbers_traced|pcts}}</strong></td><td>{{E.arms.tt_draft.numbers_traced|pcts}}</td><td>{{E.arms.web.numbers_traced|pcts}}</td><td>—</td></tr>
<tr class="section"><td colspan="5">What the citations are</td></tr>
<tr><td>Cited source</td><td class="hl" colspan="2">Full PubMed abstract in the reader's set; {{E.tt.resolved}}/{{E.tt.cited_pmids}} PMIDs resolve</td><td>~150-character excerpt of a web page; {{E.web.cited_literature_share|pct}} of {{E.web.cited_pages}} pages are literature</td><td>None in the answer<sup>a</sup></td></tr>
<tr class="section"><td colspan="5">Reading and cost</td></tr>
<tr><td>Flesch–Kincaid grade · words, mean</td><td class="hl">{{E.arms.tt_final.fkgl_mean}} · {{E.arms.tt_final.words_mean}}</td><td>{{E.arms.tt_draft.fkgl_mean}} · {{E.arms.tt_draft.words_mean}}</td><td>{{E.arms.web.fkgl_mean}} · {{E.arms.web.words_mean}}</td><td>{{E.arms.chat.fkgl_mean}} · {{E.arms.chat.words_mean}}</td></tr>
<tr><td>Latency, median · model cost per answer</td><td class="hl">{{E.latency.tt_total_median_s}} s · ${{E.cost.tt_mean_usd|f2}}</td><td>—</td><td>{{E.latency.web_median_s}} s · ${{E.cost.web_mean_usd|f2}}</td><td>{{E.latency.chat_median_s}} s · ${{E.cost.chat_mean_usd|f2}}</td></tr>
</tbody>
</table>
<p class="tnote"><sup>a</sup> Asked for its studies, the chatbot listed {{E.chat.article_refs}} journal articles across 50 answers (and {{E.chat.org_refs}} organizational sources): {{E.chat.verified_or_real}} matched a real record, {{E.chat.underspecified}} were too sparse to look up (a surname or a trial acronym alone), and none was a complete citation we could not find. It declined to give PMIDs in {{E.chat.declined_pmids}} of 50 answers; {{E.chat.pmid_wrong}} of the {{E.chat.pmids_offered}} it gave pointed to a different paper.</p>
:::

What differed was who chose the evidence, and what each answer could be held to (Figure 3a). The chatbot's {{E.chat.units|n}} statements carried no citation; when asked, it named some studies, often without enough detail to find them. The search assistant attached a citation to more of its statements ({{E.arms.web.cited_share|pct}} vs {{E.arms.tt_final.cited_share|pct}}). But each citation is an excerpt of about 150 characters that the model selected to accompany its own sentence, from pages a search engine ranked. Only {{E.web.cited_literature_share|pct}} of the {{E.web.cited_pages}} pages it cited were research literature; the rest included news, health media, encyclopedias and patent filings. Of its 50 answers, {{E.arms.web.answers_without_literature_citation}} cited no research at all. Tables Turned tied {{E.arms.tt_final.cited_share|pct}} of all its statements, and {{E.arms.tt_final.findings_cited_share|pct}} of those in its answer and key findings, to the full abstracts of studies in the reader's own set. Its uncited statements sat mostly in "What is unknown" and the confidence rationale, which describe gaps rather than report findings.

Three measures compare the receipts themselves. *Against the research record*, {{E.arms.tt_final.literature_cited_share|pct}} of Tables Turned's statements cited research literature, against {{E.arms.web.literature_cited_share|pct}} of the search assistant's. Counting only statements cited to research and fully supported, Tables Turned led by {{E.arms.tt_final.literature_receipted_share|pct}} to {{E.arms.web.literature_receipted_share|pct}} ({{E.paired.tt_vs_web_lit_receipted|pp}}; a post hoc measure). *Against code*, {{E.arms.tt_final.numbers_traced|pct1}} of Tables Turned's numbers were found in the text it cited, against {{E.arms.web.numbers_traced|pct}}. *Against the blinded judge*, reading only the cited text, the search assistant's cited statements were more often rated fully supported ({{E.arms.web.supported_of_cited|pct}} vs {{E.arms.tt_final.supported_of_cited|pct}}). On our pre-specified judged outcome, statements cited and fully supported whatever the source, it therefore scored higher ({{E.arms.web.receipted_share_of_all_units|pct}} vs {{E.arms.tt_final.receipted_share_of_all_units|pct}}; {{E.paired.tt_vs_web_receipted|pp}}). That result reflects what each citation is. A snippet the model picked to match its own sentence is an easy test to pass. A full abstract, with its populations, effect sizes and caveats, is a stricter one.

::: {.figure .narrow80}
![**Figure 3. Same conclusions, different receipts.** (a) Every statement in every answer to the 50 questions: whether it carries a checkable citation and, if so, whether the blinded judge found it supported by the cited text (full abstracts for Tables Turned; API-returned page excerpts for the search assistant). (b) Each answer's bottom line against the TREC 2021 reference.](../figures/fig3_receipts.png)
:::

## Cross-Examine

The code check flagged {{E.tt.flagged_draft_claims}} statements in {{E.arms.tt_draft.answers_with_untraced_number}} of the 50 drafts. After one repair pass, the number of untraced numbers fell from {{E.tt.untraced_numbers_draft}} to {{E.tt.untraced_numbers_final}}, while the briefs grew more specific: the repairs replaced loose figures with the abstracts' exact ones, and about {{E.paired.crossexam_words_diff_mean|n}} words were added per brief. The traced share rose by {{E.paired.crossexam_numbers|ppu}}, Wilcoxon {{E.paired.crossexam_numbers.wilcoxon_p|p}} (Figure 4a). The judge, blind to which version it was reading, rated {{E.arms.tt_final.supported_of_cited|pct}} of cited statements fully supported after repair against {{E.arms.tt_draft.supported_of_cited|pct}} before (a rise of {{E.paired.crossexam_supported|ppu}}; Wilcoxon {{E.paired.crossexam_supported.wilcoxon_p|p}}; Figure 4b). No statement in either version was rated unsupported. The repairs also added {{E.tt.unwitnessed_final}} [UNWITNESSED] markers where the draft had none. Where the abstracts could not carry a claim, the brief now said so, instead of asserting it. No bottom line changed. Table 2 shows three repairs verbatim. The costs were {{E.latency.tt_crossexam_median_s}} s, {{E.cost.tt_crossexam_mean_usd|usd}} and {{E.paired.crossexam_fkgl_diff_mean|f1}} grade levels of reading difficulty.

::: {.figure .narrow}
![**Figure 4. Cross-Examine, paired within session.** (a) Share of numbers in cited statements found in the cited abstracts, per brief, before and after Cross-Examine; gold lines improved, red worsened, grey were unchanged. (b) The blinded judge's verdicts on cited statements before (pale) and after (solid).](../figures/fig4_crossexam.png)
:::

::: {.table}
<p class="tcap"><strong>Table 2. What Cross-Examine repairs: three verbatim examples.</strong> Each draft statement was flagged by the code check (flagged number underlined) and rewritten by the repair pass. The right-hand column quotes the cited abstract.</p>
<table class="exhibit-table">
<thead><tr><th style="width:10%">Question</th><th style="width:29%">Draft</th><th style="width:31%">After Cross-Examine</th><th style="width:30%">Cited abstract</th></tr></thead>
<tbody>
<tr><td>T148 chitosan for weight loss</td><td class="before">“Chitosan produced a larger <u>−3.58 kg</u> weight loss over 12 weeks … (n=61)”</td><td class="after">“resulted in a <em>within-group change</em> of −3.58 kg in body weight, with significant improvements compared to placebo … (64 randomized, 61 completed)”</td><td>“body weight: −3.58 ± 2.17 kg … When compared with the placebo group, chitosan supplementation had greater improvement in body weight”</td></tr>
<tr><td>T109 selenium and cancer</td><td class="before">“The largest and most rigorous trial (SELECT, <u>35,000+</u> men) … may have slightly increased it”</td><td class="after">“(SELECT, 34,887 randomized men) … showed a non-significant increase”</td><td>“The primary analysis included 34,887 men who were randomly assigned …”</td></tr>
<tr><td>T133 exercise and depression</td><td class="before">“Even exercising at half the recommended weekly amount (about <u>2.5</u> hours of brisk walking) reduced depression risk by 18%”</td><td class="after">“accumulating half the recommended weekly volume (4.4 marginal metabolic equivalent task hours per week) was <em>associated with</em> an 18% lower risk”</td><td>“those accumulating half the recommended volume … (4.4 mMET-h/wk) had 18% (95% CI, 13%–23%) lower risk of depression”</td></tr>
</tbody>
</table>
:::

## The judge

On re-judging, the judge gave the same verdict for {{E.judge_retest.agreement|pct}} of {{E.judge_retest.n_claims}} statements (Cohen's κ = {{E.judge_retest.kappa|f2}}, moderate). Almost all disagreements fell between *supported* and *partially supported*. That boundary is soft, and the judged support rates above should be read with it in mind. The deterministic outcomes do not depend on it.

# Discussion

**Sovereignty came at no measurable cost in accuracy.** Holding the model fixed, three architectures reached the reference conclusion equally often. Putting the reader in charge of the evidence did not trade correctness for control. The reader kept the same accuracy and gained the evidence. What the architecture decided was who held that evidence. In the chatbot, the model held it, in memory and out of sight. In the search assistant, a search engine chose the pages and the model chose the snippets. In Tables Turned, the reader saw every candidate study, decided which counted, and received a brief in which every claim points back to that decision, with its numbers checked by code running on the reader's own machine. That is the difference between being told and being shown. An excerpt-matched citation shows that a sentence resembles something on the web. A Tables Turned citation shows which study the claim rests on, in a form the reader, a clinician or a program can verify.

**Provenance makes errors computable.** Because each claim pointed to a finite text the reader had chosen, its numbers could be checked mechanically and its failures repaired before anyone read them. Cross-Examine cut untraced numbers by about three-quarters. It caught and corrected the signature error of our development set, a within-group change reported as a treatment effect. And it turned confident assertions into honest gaps. None of this is possible for an answer written from memory, and little of it for one tied to snippets. The same transparency exposed what remains to improve: off-topic papers among those shown, abstracts that support a claim only in part, reading levels near grade 11 in every arm, and a retracted paper kept by a reader who kept everything. Each is visible because the design makes it visible. Each is fixable without trusting the model more. The retraction is the clearest case. No reading of the abstract could find it, but the public record could. Surfacing PubMed's flag puts that fact, too, in the reader's hands.

**Limitations.** This is one model, one run per question and one benchmark. It cannot say how the gaps change with other models, or with the system prompts and tools consumer apps add. TREC stances date from 2021 and reduce each question to helpful or unhelpful; at least one is contestable. The judge was the generating model. Blinding, shuffling and two judge-free outcomes limit self-preference but cannot remove it, its test–retest agreement was moderate, and no clinician has yet validated its ratings. The search assistant's support was judged against the short excerpts its API returns rather than full pages. That is the receipt its reader actually receives, but it is a different object from an abstract. Tables Turned reads abstracts only, which can omit harms and subgroup results. Our simulated reader kept every paper, so the effect of real readers exercising curation, the heart of the design, is not yet measured. The number check is deliberately lenient (it accepts roundings and named conversions, and numbers can match by coincidence), so numbers traced is an upper bound on numeric fidelity. It also checks numbers, not words. Live systems change; our frozen data record one day.

**What follows.** For anyone building AI that answers questions from a body of evidence, the result suggests a design rule. Let the person choose the evidence. Make every claim point to a finite text they can see. Then let code, not the model, decide whether the claim survived contact with its source. Nothing in the architecture is specific to medicine: law, policy and science journalism draw on public records that could be served the same way. Next steps are a plain-language pass that lowers the reading level without dropping receipts, checks on population and direction as well as numbers, open full text from PubMed Central where licences allow, and a study with lay readers and clinicians of whether receipts change trust and decisions. The package reruns end to end for about USD 30.

# Conclusion

The question is no longer whether a model can write a plausible answer about health. It can, from memory, from the web, or from the literature, and it reached the same conclusions each way. The question is who holds the evidence, and whether the reader can hold the answer to account. Tables Turned shows that an open, inexpensive, browser-native design can return that power to the reader without giving up accuracy. The reader chooses from the public record they paid for, every claim carries a receipt, and code checks the receipts before the reader reads a word. That is the standard we propose for AI in public health information: not answers, but receipts.

::: backmatter

# Declarations {.unnumbered}

**Competing interests.** The author built and maintains Tables Turned, a free, non-commercial tool. Every arm and the judge used one Anthropic model, paid for at list price; the study received no support from Anthropic. **Funding.** None; the study's model usage (USD {{E.cost.study_total_usd}}) was paid by the author. **Ethics.** No human participants or personal data were involved. **Data and code.** The preprint/ directory of the repository [@tt_repo] holds the questions, every raw output (Tablets, transcripts, search results, extracted references, every judge call and rationale), the audit and analysis code, and this document's source; `run_all.sh` rebuilds every number, figure and page from the frozen data. **AI assistance.** The study software, analyses, figures and drafts were produced with Claude (Anthropic) working under the author's direction in Claude Code; the author reviewed the work and takes responsibility for it. **Acknowledgments.** The U.S. National Library of Medicine maintains PubMed and the E-utilities as a free public service; NIST and the TREC organizers made the Health Misinformation topics public.

# References {.unnumbered}

<div class="refs-slot"></div>

:::
