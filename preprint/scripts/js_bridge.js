/**
 * js_bridge.js — run the production front-end code from the study's Python scripts.
 *
 * Loads commons-table/js/synthesis.js and commons-table/js/receipts.js exactly as the
 * browser does (a VM context with a stub fetch), so prompts are built and receipts are
 * checked by the same code the site ships. Reads one JSON request per line on stdin,
 * writes one JSON response per line on stdout.
 *
 *   {"op":"synth_message",     "question","context","papers"}
 *   {"op":"crossexam_message", "question","context","papers","draft","flagged_text"}
 *   {"op":"check",             "markdown","papers","context"}   -> receipts report
 *   {"op":"flagged",           "report"}                        -> text for the prompt
 *   {"op":"units",             "markdown"}                      -> claim units
 *   {"op":"numcheck",          "text","source","context"}       -> numbers in text, found in source?
 *   {"op":"prompts"}                                            -> all system prompts + model
 */

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const readline = require('readline');

const JS = path.resolve(__dirname, '..', '..', 'commons-table', 'js');
const ctx = { console, fetch: () => { throw new Error('network disabled in bridge'); } };
vm.createContext(ctx);
for (const f of ['receipts.js', 'synthesis.js']) {
  // const declarations stay inside the script scope; re-export them onto the context
  const src = fs.readFileSync(path.join(JS, f), 'utf8');
  const name = f === 'receipts.js' ? 'Receipts' : 'Synthesis';
  vm.runInContext(src + `\n;globalThis.${name} = ${name};`, ctx, { filename: f });
}
const { Receipts, Synthesis } = ctx;

function handle(req) {
  switch (req.op) {
    case 'synth_message':
      return Synthesis.buildUserMessage(req.question, req.context, req.papers);
    case 'crossexam_message':
      return Synthesis.buildCrossExamMessage(req.question, req.context, req.papers, req.draft, req.flagged_text);
    case 'check':
      return Receipts.check(req.markdown, req.papers, req.context);
    case 'units':
      return Receipts.claimUnits(req.markdown);
    case 'numcheck':
      return Receipts.checkNumbers(req.text, req.source, req.context);
    case 'flagged':
      return Receipts.flaggedForPrompt(req.report);
    case 'prompts':
      return { SEARCH_SYSTEM: Synthesis.SEARCH_SYSTEM, SUMMARY_SYSTEM: Synthesis.SUMMARY_SYSTEM,
               SYNTH_SYSTEM: Synthesis.SYNTH_SYSTEM, CROSSEXAM_SYSTEM: Synthesis.CROSSEXAM_SYSTEM,
               MODEL: Synthesis.MODEL };
    default:
      throw new Error('unknown op ' + req.op);
  }
}

const rl = readline.createInterface({ input: process.stdin });
rl.on('line', (line) => {
  if (!line.trim()) return;
  let out;
  try { out = { ok: true, result: JSON.parse(JSON.stringify(handle(JSON.parse(line)))) }; }
  catch (e) { out = { ok: false, error: String(e && e.message || e) }; }
  process.stdout.write(JSON.stringify(out) + '\n');
});
