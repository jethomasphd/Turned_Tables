/**
 * Synthesis — Anthropic API Integration
 *
 * Capabilities:
 * 1. generateSearchQueries: Turn a plain-English question into PubMed search terms
 * 2. generatePlainSummaries: Translate paper titles/abstracts into plain language
 * 3. generate: Synthesize papers into a receipted brief (streaming)
 * 4. crossExamine: Repair claims that overreach their cited abstracts (streaming)
 * 5. searchPubMed: Execute search queries against NCBI E-utilities
 */

const Synthesis = (() => {
  // Worker proxy URL — update this after deploying your Cloudflare Worker.
  // For local development: 'http://localhost:8787'
  // For production: 'https://tables-turned-api.<your-subdomain>.workers.dev'
  const WORKER_URL = 'https://tables-turned-api.jethomasphd.workers.dev';
  const MODEL = 'claude-opus-4-6';

  // ── Shared API call (non-streaming) ──

  async function callAPI(system, userContent, maxTokens) {
    const response = await fetch(WORKER_URL, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        model: MODEL,
        max_tokens: maxTokens || 1024,
        system: system,
        messages: [{ role: 'user', content: userContent }]
      })
    });

    if (!response.ok) {
      const errBody = await response.text();
      let msg = `API error (${response.status})`;
      try {
        const errJson = JSON.parse(errBody);
        if (errJson.error && errJson.error.message) msg = errJson.error.message;
      } catch (e) { /* use default */ }
      throw new Error(msg);
    }

    const data = await response.json();
    return data.content && data.content[0] ? data.content[0].text : '';
  }

  // ═══════════════════════════════════════════════════════════
  //  SEARCH QUERY GENERATION
  // ═══════════════════════════════════════════════════════════

  const SEARCH_SYSTEM = `You are a PubMed search expert. Your job is to turn a plain-English health or science question into optimized PubMed search queries.

## Rules
1. Generate 3-4 PubMed search queries, from broad to specific.
2. Use proper MeSH terms and boolean operators (AND, OR) where helpful.
3. Include relevant synonyms and alternative phrasings.
4. Prioritize queries that will find systematic reviews, meta-analyses, and RCTs when relevant.
5. Keep queries concise but effective.

## Output Format
Return ONLY a JSON array of objects. No markdown, no explanation, no code fences.
Each object has:
- "query": the PubMed search string
- "strategy": a brief plain-English description of what this query targets (1 sentence)

Example output:
[{"query":"vitamin D supplementation respiratory infection children","strategy":"Broad search for vitamin D and respiratory infections in children"},{"query":"(vitamin D OR cholecalciferol) AND (respiratory tract infection OR RTI OR common cold) AND (child OR pediatric) AND (randomized controlled trial OR meta-analysis)","strategy":"Targeted search for high-quality trials on vitamin D and respiratory infections in kids"}]`;

  async function generateSearchQueries(opts) {
    const { question, context } = opts;

    let prompt = `Question: ${question}`;
    if (context) prompt += `\nDecision context: ${context}`;
    prompt += '\n\nGenerate PubMed search queries for this question.';

    const raw = await callAPI(SEARCH_SYSTEM, prompt);

    let cleaned = raw.trim();
    if (cleaned.startsWith('```')) {
      cleaned = cleaned.replace(/^```(?:json)?\s*/, '').replace(/\s*```$/, '');
    }

    try {
      return JSON.parse(cleaned);
    } catch (e) {
      const match = cleaned.match(/\[[\s\S]*\]/);
      if (match) return JSON.parse(match[0]);
      throw new Error('Failed to parse search queries from AI response');
    }
  }

  // ═══════════════════════════════════════════════════════════
  //  PLAIN-LANGUAGE SUMMARIES
  //  Translate paper titles/abstracts into plain English
  // ═══════════════════════════════════════════════════════════

  const SUMMARY_SYSTEM = `You translate medical research paper titles and abstracts into plain language for people without medical training.

## Rules
1. Use no medical jargon. If a technical concept is essential, explain it in parentheses.
2. Be specific about findings (numbers, effects) when the abstract provides them.
3. Each summary should help a non-expert decide if this paper is relevant to their question.

## Output Format
Return ONLY a JSON array in the same order as the papers provided. No markdown, no explanation.
Each object has:
- "plain_title": A clear, jargon-free title (5-12 words)
- "plain_summary": One sentence explaining the key finding or purpose in everyday language`;

  async function generatePlainSummaries(opts) {
    const { papers, question } = opts;

    let prompt = `The user's question: "${question}"\n\nPapers to translate:\n\n`;
    for (let i = 0; i < papers.length; i++) {
      prompt += `Paper ${i + 1} (PMID: ${papers[i].pmid}):\n`;
      prompt += `Title: ${papers[i].title}\n`;
      if (papers[i].abstract) {
        prompt += `Abstract: ${papers[i].abstract.substring(0, 600)}\n`;
      }
      prompt += '\n';
    }
    prompt += 'Translate each paper into plain language.';

    const raw = await callAPI(SUMMARY_SYSTEM, prompt, 2048);

    let cleaned = raw.trim();
    if (cleaned.startsWith('```')) {
      cleaned = cleaned.replace(/^```(?:json)?\s*/, '').replace(/\s*```$/, '');
    }

    try {
      return JSON.parse(cleaned);
    } catch (e) {
      const match = cleaned.match(/\[[\s\S]*\]/);
      if (match) return JSON.parse(match[0]);
      return papers.map(() => ({ plain_title: '', plain_summary: '' }));
    }
  }

  // ═══════════════════════════════════════════════════════════
  //  PUBMED SEARCH (via NCBI esearch)
  // ═══════════════════════════════════════════════════════════

  async function searchPubMed(query, maxResults, sort) {
    maxResults = maxResults || 10;
    sort = sort || 'relevance';
    const url = `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&term=${encodeURIComponent(query)}&retmax=${maxResults}&sort=${sort}&retmode=json`;
    const response = await fetch(url);
    if (!response.ok) throw new Error(`PubMed search failed: ${response.status}`);
    const data = await response.json();
    return {
      pmids: data.esearchresult?.idlist || [],
      count: parseInt(data.esearchresult?.count || '0', 10),
      query: query
    };
  }

  // ═══════════════════════════════════════════════════════════
  //  BRIEF SYNTHESIS (streaming)
  // ═══════════════════════════════════════════════════════════

  const SYNTH_SYSTEM = `You are a research translator for Tables Turned, a tool that helps regular people understand PubMed research.

## Your Rules

1. **Answer the question first.** Open with a direct, clear answer in 2-3 sentences based on the evidence. This is the most important part.
2. **Every claim needs receipts.** Cite as [PMID: XXXXX]. If you cannot link a claim to a provided paper, mark it [UNWITNESSED].
3. **Surface contradictions.** If papers disagree, say so plainly.
4. **Write in common tongue.** No jargon. If a technical term is unavoidable, translate it in parentheses. Short sentences.
5. **Do not patronize.** The reader is intelligent and busy.
6. **State confidence honestly.** Strong, mixed, or thin with reasons.
7. **Do not hallucinate.** Never invent findings. Never cite a PMID not provided to you.

## Output Format

**CRITICAL: The entire brief must fit on ONE printed page. Be concise. No filler. No padding. Every sentence must earn its place.**

Produce a markdown document with exactly these sections:

# [Short title from the question]

**Question:** [question] · **Context:** [context; if no context was provided, omit " · **Context:** ..." entirely]

---

## The short answer

[2-3 sentences directly answering the user's question. Lead with what matters most to their decision. Cite key PMIDs inline.]

## Key findings

[4-6 bullet points maximum. Each bullet states one finding in plain language and cites [PMID: XXXXX]. If papers contradict each other, say so in the bullet.]

## What is unknown

[2-3 bullet points: gaps the papers do not address that the reader likely cares about.]

## Confidence: [Low / Medium / High]

[One sentence: why, based on study count, size, consistency, and design quality.]

---

*Generated by Tables Turned. Receipts only.*`;

  function buildUserMessage(question, context, papers) {
    const lines = [];
    lines.push(`**Question:** ${question}`);
    if (context) lines.push(`**Context:** ${context}`);
    lines.push('');
    lines.push('---');
    lines.push('');
    lines.push(`**Papers provided (${papers.length}):**`);
    lines.push('');

    for (const p of papers) {
      lines.push(`### PMID: ${p.pmid}`);
      lines.push(`**Title:** ${p.title}`);
      if (p.authors && p.authors.length) {
        const display = p.authors.length > 5
          ? p.authors.slice(0, 5).join(', ') + ' et al.'
          : p.authors.join(', ');
        lines.push(`**Authors:** ${display}`);
      }
      if (p.journal) {
        lines.push(`**Journal:** ${p.journal}${p.year ? ` (${p.year})` : ''}`);
      }
      if (p.abstract) {
        lines.push(`**Abstract:**`);
        lines.push(p.abstract);
      } else {
        lines.push(`**Abstract:** Not available.`);
      }
      lines.push('');
      lines.push('---');
      lines.push('');
    }

    lines.push('Based on these papers, generate a plain-language synthesis brief.');
    lines.push('CRITICAL: The brief MUST fit on ONE printed page. Be direct and concise. Cut all filler.');
    lines.push('Answer the question first. Every claim must cite PMID(s).');
    lines.push('Surface contradictions. State confidence honestly.');
    lines.push('Write for a regular person making a real decision.');

    return lines.join('\n');
  }

  // ── Shared streaming call ──

  async function streamAPI(system, userContent, maxTokens, onChunk) {
    const response = await fetch(WORKER_URL, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        model: MODEL,
        max_tokens: maxTokens,
        stream: true,
        system: system,
        messages: [{ role: 'user', content: userContent }]
      })
    });

    if (!response.ok) {
      const errBody = await response.text();
      let msg = `API error (${response.status})`;
      try {
        const errJson = JSON.parse(errBody);
        if (errJson.error && errJson.error.message) msg = errJson.error.message;
      } catch (e) { /* use default */ }
      throw new Error(msg);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let fullText = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop();

      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const data = line.slice(6).trim();
        if (!data || data === '[DONE]') continue;

        try {
          const parsed = JSON.parse(data);
          if (parsed.type === 'content_block_delta' && parsed.delta && parsed.delta.type === 'text_delta') {
            fullText += parsed.delta.text;
            if (onChunk) onChunk(parsed.delta.text, fullText);
          }
          if (parsed.type === 'error') {
            throw new Error(parsed.error ? parsed.error.message : 'Stream error');
          }
        } catch (parseErr) {
          if (parseErr.message && !parseErr.message.includes('JSON')) throw parseErr;
        }
      }
    }
    return fullText;
  }

  async function generate(opts) {
    const { question, context, papers, onChunk, onDone, onError } = opts;
    const userMessage = buildUserMessage(question, context, papers);

    try {
      const fullText = await streamAPI(SYNTH_SYSTEM, userMessage, 1500, onChunk);
      if (onDone) onDone(fullText);
      return fullText;
    } catch (err) {
      if (onError) onError(err);
      throw err;
    }
  }

  // ═══════════════════════════════════════════════════════════
  //  CROSS-EXAMINE (receipt repair)
  //  The draft brief is checked in code (receipts.js); then the model
  //  re-reads every cited claim against the abstracts it cites and
  //  repairs what overreaches. The repaired brief is checked again.
  // ═══════════════════════════════════════════════════════════

  const CROSSEXAM_SYSTEM = `You are the cross-examiner for Tables Turned. A draft brief has been written from PubMed abstracts. Your job is to make every cited claim say exactly what its cited abstract(s) say, and nothing more.

## For every sentence or bullet that cites [PMID: XXXXX], check it against the abstract(s) it cites:
1. **Numbers.** Every number must appear in a cited abstract, or be a plain rounding or unit conversion of one (29.6% may become "about 30%"; 1.3 kg may become "about 3 pounds"). Never report a within-group change as a difference between groups. Never widen or merge ranges across studies unless the abstract gives that range. If a number cannot be traced, remove it or replace it with the abstract's number.
2. **Population.** If the finding comes from a specific group (for example, children with autism, people with diabetes), say so.
3. **Direction and certainty.** Do not turn "associated with" into "causes", a non-significant result into a benefit, or one study into "studies show".
4. **Right receipt.** If the claim is true of a different provided paper, cite that paper. If no provided abstract supports it, keep it only if it matters to the reader and mark it [UNWITNESSED].

## Constraints
- Change only what the check requires. Keep the structure, headings, plain language, tone, and length. Do not add new findings.
- Never cite a PMID that was not provided.
- Keep the confidence rating unless your repairs change the evidence it rests on.

## Output
Return ONLY the corrected brief in Markdown, starting with its # title line. No preamble, no list of changes.`;

  function buildCrossExamMessage(question, context, papers, draft, flaggedText) {
    const lines = [];
    lines.push(buildUserMessage(question, context, papers).split('\nBased on these papers,')[0].trimEnd());
    lines.push('');
    lines.push('## Draft brief');
    lines.push('');
    lines.push(draft.trim());
    lines.push('');
    lines.push('---');
    lines.push('');
    lines.push('## Automatic receipt check');
    lines.push('');
    if (flaggedText) {
      lines.push('A code check could not find these numbers or PMIDs in the abstracts cited by their claims:');
      lines.push('');
      lines.push(flaggedText);
    } else {
      lines.push('The code check found no untraceable numbers. Still check every cited claim for population, direction, and certainty.');
    }
    lines.push('');
    lines.push('Cross-examine every cited claim against its abstract(s) and return the corrected brief.');
    return lines.join('\n');
  }

  async function crossExamine(opts) {
    const { question, context, papers, draft, flaggedText, onChunk } = opts;
    const userMessage = buildCrossExamMessage(question, context, papers, draft, flaggedText);
    let text = await streamAPI(CROSSEXAM_SYSTEM, userMessage, 2048, onChunk);
    text = text.trim();
    const start = text.indexOf('# ');
    if (start > 0) text = text.slice(start);       // drop any stray preamble
    return { text, userMessage };
  }

  // ── Public API ──

  return {
    generateSearchQueries,
    generatePlainSummaries,
    searchPubMed,
    generate,
    crossExamine,
    buildUserMessage,
    buildCrossExamMessage,
    // Expose prompts for transparency
    SEARCH_SYSTEM,
    SUMMARY_SYSTEM,
    SYNTH_SYSTEM,
    CROSSEXAM_SYSTEM,
    MODEL
  };
})();
