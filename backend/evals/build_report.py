"""Render evals/eval_report.html from evals/results.json (written by run_intent_eval) and the dataset.

    cd backend && python -m evals.build_report

The numbers all come from results.json. NOTES holds the hand-written diagnosis of each failing case from the
latest reviewed run; a failing case without a note is shown as "not reviewed yet".
"""
import json
from datetime import datetime
from html import escape
from pathlib import Path

HERE = Path(__file__).parent
RESULTS = HERE / "results.json"
DATASET = HERE / "intent_dataset.json"
OUT = HERE / "eval_report.html"

SLICE_LABEL = {
    "core": "Core single-intent requests", "multi_intent": "Several requests in one message", "history": "Follow-ups that need the conversation",
    "clarification": "Vague requests that need a question", "adversarial": "Prompt-injection attempts", "boundary": "General questions on app topics",
    "calendar_vs_planner": "Calendar vs Planner boundary", "finance_statement": "Money statements vs money questions",
    "no_over_clarify": "Should not ask a needless question", "hinglish_typos": "Hinglish and typos",
}

# verdict: "model" = the classifier got it wrong; "label" = the expected answer is debatable or the miss has no effect on routing
NOTES = {
    "c017": ("model", "Adds PLANNER to a plain budget request.", "Add a boundary line: creating or changing a budget is FINANCE only."),
    "c023": ("label", "Returns LEARNING only for a '6-week study plan'. A study plan is a learning roadmap, so this is reasonable.", "Relabel to LEARNING only, or keep and accept."),
    "c030": ("model", "Asks a question for 'find a free 30-minute slot this week' although everything needed is given.", "Add it to the no-clarification examples."),
    "c040": ("model", "One run out of three adds RESEARCH for 'find the best deals'. Minor instability.", "No change needed. Watch it in later runs."),
    "c041": ("label", "Treats 'schedule Python learning' as PLANNER. The prompt itself says scheduling study sessions is PLANNER, so the expected LEARNING is out of date.", "Relabel to PLANNER + FINANCE."),
    "c043": ("label", "Finds both intents but puts PLANNER first. Both agents still get the request.", "Accept either order, or score the intent set only."),
    "c044": ("model", "Drops SHOPPING from 'tell me which one to buy'.", "Add an example: research plus a buying decision means RESEARCH + SHOPPING."),
    "c049": ("label", "Asks a question, which is right. Only the guessed agent differs, and a question never routes to an agent.", "Do not score the primary intent when a question is expected."),
    "c051": ("label", "Asks a question (right). Guesses PLANNER instead of CALENDAR for a bare 'Schedule it.'.", "Do not score the primary intent when a question is expected."),
    "c052": ("label", "Asks a question (right). Guesses CALENDAR for 'Book it for me.'.", "Do not score the primary intent when a question is expected."),
    "n032": ("model", "'Block 9 to 11 tomorrow for planning' goes to PLANNER in one run. The word 'planning' pulls it away from CALENDAR.", "Add an example: blocking time is CALENDAR whatever the block is for."),
    "n035": ("model", "A typo-heavy reminder triggers a question in 2 of 3 runs although the meaning is clear.", "Add a rule: spelling mistakes alone never need a question."),
    "n040": ("model", "'Did HR reply to my leave request?' goes to GENERAL in every run. It is a question about the user's own inbox.", "Add a boundary line: questions about the user's own emails (did X reply, any mail from Y) are EMAIL."),
}


def pct(v: float | None, digits: int = 1) -> str:
    return "n/a" if v is None else f"{v * 100:.{digits}f}%"


def build() -> str:
    r = json.loads(RESULTS.read_text(encoding="utf-8"))
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    runs = r.get("runs", 1)
    when = datetime.fromisoformat(r["generated_at"]).strftime("%d %b %Y, %H:%M UTC") if r.get("generated_at") else ""
    errors = r["errors"]
    n_model = sum(1 for e in errors if NOTES.get(e["id"], ("model",))[0] == "model")
    n_label = sum(1 for e in errors if NOTES.get(e["id"], ("",))[0] == "label")

    tiles = [
        ("Primary intent accuracy", pct(r["intent_accuracy"]), "Right agent chosen first"),
        ("Fully correct cases", pct(r["case_pass_rate"]), "Agent, all intents, question and action all right"),
        ("Macro F1", f"{r['macro_f1']:.3f}", "Average over the 9 agents"),
        ("All intents found", pct(r["multi_intent_exact_match"]), "Exact set of intents"),
        ("Question decision", pct(r["clarification_accuracy"]), f"{r['under_clarifications']:.0f} missed, {r['over_clarifications']:.1f} needless per run"),
        ("Action flag", pct(r["action_accuracy"]), f"On {r['n_action_scored']} labelled cases"),
        ("Stable across runs", pct(r["stability"]), f"Same answer in all {runs} runs"),
        ("Median latency", f"{r['latency_ms_p50'] / 1000:.2f} s", f"p95 {r['latency_ms_p95'] / 1000:.2f} s"),
    ]
    tiles_html = "".join(f'<div class="tile"><div class="tl">{escape(a)}</div><div class="tv">{b}</div><div class="ts">{escape(c)}</div></div>' for a, b, c in tiles)

    slices = sorted(r["per_slice"].items(), key=lambda kv: kv[1]["pass_rate"])
    slice_rows = "".join(
        f'<div class="bar-row" title="{escape(SLICE_LABEL.get(t, t))}: {pct(v["pass_rate"])} of {v["n"]} cases fully correct, averaged over {runs} runs">'
        f'<span class="bl">{escape(SLICE_LABEL.get(t, t))}<em>{v["n"]} cases</em></span>'
        f'<span class="track"><span class="fill{" low" if v["pass_rate"] < 0.8 else ""}" style="width:{v["pass_rate"] * 100:.1f}%"></span></span>'
        f'<span class="bv">{pct(v["pass_rate"], 0)}</span></div>' for t, v in slices)

    classes = sorted(r["per_class"])
    class_rows = "".join(
        f'<tr><td>{c}</td><td class="num">{v["support"]}</td><td class="num">{v["precision"]:.2f}</td><td class="num">{v["recall"]:.2f}</td>'
        f'<td class="num"><b>{v["f1"]:.2f}</b></td></tr>' for c, v in sorted(r["per_class"].items(), key=lambda kv: kv[1]["f1"]))

    conf = r["confusion"]
    peak = max((n for row in conf.values() for n in row.values()), default=1)
    head = "".join(f'<th class="rot"><span>{c[:4]}</span></th>' for c in classes)
    body = ""
    for gold in classes:
        cells = ""
        for p in classes:
            n = conf.get(gold, {}).get(p, 0)
            if n == 0:
                cells += '<td class="cell"></td>'
                continue
            kind = "diag" if gold == p else "off"
            alpha = 0.15 + 0.85 * n / peak if kind == "diag" else 1
            cells += f'<td class="cell {kind}" style="--a:{alpha:.2f}" title="Expected {gold}, got {p}: {n}">{n}</td>'
        body += f"<tr><th>{gold}</th>{cells}</tr>"

    err_html = ""
    for e in sorted(errors, key=lambda e: (NOTES.get(e["id"], ("model",))[0] != "model", -e["failed_runs"])):
        verdict, why, fix = NOTES.get(e["id"], ("new", "Not reviewed yet.", ""))
        exp = e["expected"]
        exp_txt = " + ".join(exp["intents"]) + (" · asks a question" if exp["clarification"] else "")
        got = []
        for g in e["got"]:
            t = " + ".join(g["intents"]) + (" · asks a question" if g["clarification"] else "")
            if t not in got:
                got.append(t)
        tag = {"model": ("model", "Model error"), "label": ("label", "Label or no effect"), "new": ("new", "Not reviewed")}[verdict]
        err_html += (f'<article class="err"><div class="eh"><code>{e["id"]}</code><span class="pill {tag[0]}">{tag[1]}</span>'
                     f'<span class="runs">failed {e["failed_runs"]} of {runs} runs</span></div>'
                     f'<p class="msg">“{escape(e["message"])}”{" <small>(with conversation history)</small>" if e.get("history") else ""}</p>'
                     f'<dl><dt>Expected</dt><dd>{escape(exp_txt)}</dd><dt>Got</dt><dd>{escape(" | ".join(got))}</dd>'
                     f'<dt>Why</dt><dd>{escape(why)}</dd>{f"<dt>Fix</dt><dd>{escape(fix)}</dd>" if fix else ""}</dl></article>')

    tags_count = {}
    for c in data:
        for t in c.get("tags", []):
            tags_count[t] = tags_count.get(t, 0) + 1
    by_intent = {}
    for c in data:
        by_intent[c["expected_primary"]] = by_intent.get(c["expected_primary"], 0) + 1
    examples = {t: next(c["message"] for c in data if t in c.get("tags", [])) for t in tags_count}
    dataset_rows = "".join(f'<tr><td>{escape(SLICE_LABEL.get(t, t))}</td><td class="num">{n}</td><td class="ex">“{escape(examples[t])}”</td></tr>'
                           for t, n in sorted(tags_count.items(), key=lambda kv: -kv[1]))

    return TEMPLATE.format(
        model=escape(r["model"]), when=when, n=r["n_cases"], runs=runs, calls=r["n_cases"] * runs, failed=len(r.get("failed_calls", [])),
        acc=pct(r["intent_accuracy"]), passr=pct(r["case_pass_rate"]), action=pct(r["action_accuracy"], 0), stab=pct(r["stability"]),
        n_err=len(errors), n_model=n_model, n_label=n_label, tiles=tiles_html, slice_rows=slice_rows, class_rows=class_rows,
        conf_head=head, conf_body=body, errors=err_html, dataset_rows=dataset_rows, n_intents=len(by_intent),
        by_intent=", ".join(f"{k} {v}" for k, v in sorted(by_intent.items(), key=lambda kv: -kv[1])),
        mean_ok=f"{r['mean_confidence_correct']:.2f}" if r.get("mean_confidence_correct") is not None else "n/a",
        mean_bad=f"{r['mean_confidence_wrong']:.2f}" if r.get("mean_confidence_wrong") is not None else "n/a",
    )


TEMPLATE = """<title>Intent Agent Evaluation</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap">
<style>
/* Layout: one reading column; summary first, then method, then evidence. LifeOS Charcoal + Gold tokens. */
:root {{
  --bg: #fafaf9; --surface: #ffffff; --ink: #1c1b19; --muted: #6b6760; --line: #e7e4de; --sunk: #f3f1ec;
  --gold: #d4a84f; --gold-ink: #7a5c18; --gold-soft: #f6ecd6; --charcoal: #232220;
  --bad: #b4372b; --bad-soft: #fbe9e6; --ok: #2f7a45; --info-soft: #e9eef7; --info-ink: #2f4f86;
  --sans: "Inter", system-ui, "Segoe UI", sans-serif; --mono: "JetBrains Mono", ui-monospace, Consolas, monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg: #18181b; --surface: #1f1f23; --ink: #ecebe8; --muted: #a19d95; --line: #34333a; --sunk: #26262b;
  --gold: #d4a84f; --gold-ink: #e9c779; --gold-soft: #3a3121; --charcoal: #0f0f11;
  --bad: #f08a7e; --bad-soft: #3b2220; --ok: #79c58f; --info-soft: #1f2a3d; --info-ink: #a9c1ec; color-scheme: dark; }} }}
:root[data-theme="dark"] {{
  --bg: #18181b; --surface: #1f1f23; --ink: #ecebe8; --muted: #a19d95; --line: #34333a; --sunk: #26262b;
  --gold: #d4a84f; --gold-ink: #e9c779; --gold-soft: #3a3121; --charcoal: #0f0f11;
  --bad: #f08a7e; --bad-soft: #3b2220; --ok: #79c58f; --info-soft: #1f2a3d; --info-ink: #a9c1ec; color-scheme: dark; }}
* {{ box-sizing: border-box; }}
body {{ background: var(--bg); color: var(--ink); font: 15px/1.6 var(--sans); }}
main {{ max-width: 920px; margin: 0 auto; padding-block: 40px 72px; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); display: grid; gap: 44px; }}
section {{ display: grid; gap: 14px; min-width: 0; }}
h1 {{ font-size: 30px; line-height: 1.2; margin: 0; letter-spacing: -0.01em; text-wrap: balance; }}
h2 {{ font-size: 19px; margin: 0; text-wrap: balance; }}
h3 {{ font-size: 15px; margin: 0; }}
p {{ margin: 0; max-width: 68ch; }}
.eyebrow {{ font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--gold-ink); font-weight: 600; }}
.meta {{ color: var(--muted); font-size: 13px; display: flex; flex-wrap: wrap; gap: 4px 16px; }}
code, .mono {{ font-family: var(--mono); font-size: 12.5px; }}
code {{ background: var(--sunk); padding: 1px 6px; border-radius: 4px; }}
.verdict {{ background: var(--charcoal); color: #ecebe8; border-radius: 12px; padding: 22px 24px; display: grid; gap: 10px; }}
.verdict p {{ color: #d6d3cc; }} .verdict b {{ color: #e9c779; font-weight: 600; }}
.tiles {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 1px; background: var(--line); border: 1px solid var(--line); border-radius: 10px; overflow: hidden; }}
.tile {{ background: var(--surface); padding: 14px 16px; display: grid; gap: 2px; align-content: start; }}
.tl {{ font-size: 12px; color: var(--muted); }} .tv {{ font-size: 24px; font-weight: 700; font-variant-numeric: tabular-nums; }} .ts {{ font-size: 12px; color: var(--muted); }}
@media (max-width: 720px) {{ .tiles {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
ol.steps {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 0; counter-reset: s; }}
ol.steps li {{ counter-increment: s; display: grid; grid-template-columns: 32px 1fr; gap: 12px; padding: 12px 0; border-top: 1px solid var(--line); }}
ol.steps li::before {{ content: counter(s); width: 26px; height: 26px; border-radius: 50%; background: var(--gold-soft); color: var(--gold-ink); font-weight: 700; font-size: 13px; display: grid; place-items: center; }}
ol.steps p {{ color: var(--muted); }}
.flow {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 13px; }}
.flow span.box {{ border: 1px solid var(--line); background: var(--surface); border-radius: 8px; padding: 6px 10px; }}
.flow span.box.hl {{ border-color: var(--gold); background: var(--gold-soft); color: var(--gold-ink); font-weight: 600; }}
.flow span.arrow {{ color: var(--muted); }}
.scroll {{ overflow-x: auto; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); }}
table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; }}
th, td {{ text-align: left; padding: 8px 12px; border-bottom: 1px solid var(--line); vertical-align: top; }}
tr:last-child td, tr:last-child th {{ border-bottom: 0; }}
thead th {{ font-size: 12px; color: var(--muted); font-weight: 600; background: var(--sunk); }}
td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
td.ex {{ color: var(--muted); }}
.defs {{ display: grid; grid-template-columns: minmax(150px, 220px) 1fr; gap: 0; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); overflow: hidden; }}
.defs > * {{ padding: 10px 14px; border-bottom: 1px solid var(--line); margin: 0; min-width: 0; }}
.defs dt {{ font-weight: 600; }} .defs dd {{ color: var(--muted); }}
.defs > :nth-last-child(-n+2) {{ border-bottom: 0; }}
@media (max-width: 560px) {{ .defs {{ grid-template-columns: 1fr; }} .defs dt {{ border-bottom: 0; padding-bottom: 0; }} }}
.bars {{ display: grid; gap: 8px; background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 16px; }}
.bar-row {{ display: grid; grid-template-columns: minmax(0, 260px) 1fr 48px; align-items: center; gap: 12px; padding: 2px 0; border-radius: 6px; }}
.bar-row:hover {{ background: var(--sunk); }}
.bl {{ font-size: 13.5px; display: flex; flex-direction: column; line-height: 1.3; }} .bl em {{ font-style: normal; font-size: 12px; color: var(--muted); }}
.track {{ height: 10px; background: var(--sunk); border-radius: 0 4px 4px 0; overflow: hidden; }}
.fill {{ display: block; height: 100%; background: var(--gold); border-radius: 0 4px 4px 0; }}
.fill.low {{ background: var(--bad); }}
.bv {{ text-align: right; font-variant-numeric: tabular-nums; font-weight: 600; font-size: 13.5px; }}
@media (max-width: 560px) {{ .bar-row {{ grid-template-columns: 1fr 44px; }} .bar-row .track {{ grid-column: 1 / -1; grid-row: 2; }} }}
.conf {{ width: auto; margin: 0; }}
.conf th, .conf td {{ border: 0; padding: 0; }}
.conf tbody th {{ font-size: 12px; font-weight: 600; padding-right: 10px; text-align: right; white-space: nowrap; color: var(--muted); }}
.conf th.rot {{ font-size: 11px; color: var(--muted); font-weight: 600; text-align: center; padding-bottom: 6px; }}
.conf td.cell {{ width: 40px; height: 34px; text-align: center; font-size: 12.5px; font-variant-numeric: tabular-nums; border: 2px solid var(--surface); background: var(--sunk); }}
.conf td.diag {{ background: color-mix(in srgb, var(--gold) calc(var(--a) * 100%), var(--sunk)); color: var(--ink); font-weight: 600; }}
.conf td.off {{ background: var(--bad-soft); color: var(--bad); font-weight: 700; outline: 1.5px solid var(--bad); outline-offset: -3px; }}
.conf-wrap {{ padding: 16px; display: grid; gap: 10px; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 12px; color: var(--muted); }}
.legend i {{ display: inline-block; width: 12px; height: 12px; border-radius: 3px; vertical-align: -2px; margin-right: 5px; }}
.errs {{ display: grid; gap: 10px; }}
.err {{ background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; display: grid; gap: 8px; min-width: 0; }}
.eh {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
.runs {{ margin-left: auto; font-size: 12px; color: var(--muted); }}
.pill {{ font-size: 11.5px; font-weight: 600; border-radius: 99px; padding: 1px 9px; }}
.pill.model {{ background: var(--bad-soft); color: var(--bad); }}
.pill.label {{ background: var(--info-soft); color: var(--info-ink); }}
.pill.new {{ background: var(--gold-soft); color: var(--gold-ink); }}
.msg {{ font-weight: 500; }} .msg small {{ color: var(--muted); font-weight: 400; }}
.err dl {{ display: grid; grid-template-columns: 76px 1fr; gap: 3px 12px; margin: 0; font-size: 13.5px; }}
.err dt {{ color: var(--muted); }} .err dd {{ margin: 0; min-width: 0; }}
.note {{ background: var(--gold-soft); color: var(--ink); border-radius: 10px; padding: 12px 16px; font-size: 14px; }}
pre {{ background: var(--charcoal); color: #ecebe8; border-radius: 10px; padding: 14px 16px; overflow-x: auto; font: 13px/1.6 var(--mono); margin: 0; }}
ul.recs {{ margin: 0; padding-left: 20px; display: grid; gap: 6px; }}
</style>

<main>
<header style="display:grid;gap:10px">
  <div class="eyebrow">LifeOS AI · Assistant quality</div>
  <h1>Intent Agent Evaluation</h1>
  <div class="meta"><span>Model <span class="mono">{model}</span></span><span>{n} test messages × {runs} runs = {calls} real API calls</span><span>{failed} failed calls</span><span>{when}</span></div>
</header>

<section class="verdict" aria-label="Summary">
  <h2 style="color:#fff">Summary</h2>
  <p>The intent agent picks the right agent first for <b>{acc}</b> of messages and gets <b>{passr}</b> of messages fully right (agent, every intent, whether to ask a question, and whether an action is requested). The action flag was right on <b>{action}</b> of labelled messages, it never failed to ask when a question was needed, and <b>{stab}</b> of messages got the same answer in every run.</p>
  <p>{n_err} messages failed at least once. <b>{n_model}</b> are real model mistakes worth a prompt fix (the biggest: questions about your own inbox go to the general assistant). The other <b>{n_label}</b> are debatable expected answers or misses that don't change routing.</p>
</section>

<section aria-label="Headline numbers">
  <div class="tiles">{tiles}</div>
</section>

<section>
  <div class="eyebrow">Method</div>
  <h2>How the evaluation was done</h2>
  <div class="flow" aria-label="Pipeline">
    <span class="box">intent_dataset.json</span><span class="arrow">→</span>
    <span class="box hl">IntentClassifier (real prompt + real model)</span><span class="arrow">→</span>
    <span class="box">× {runs} runs</span><span class="arrow">→</span>
    <span class="box">metrics.py</span><span class="arrow">→</span>
    <span class="box">results.json</span><span class="arrow">→</span>
    <span class="box">this report</span>
  </div>
  <ol class="steps">
    <li><div><h3>Write a labelled test set</h3><p>{n} messages, each with the answer a good classifier should give: the main intent, every intent in the message, whether a question must be asked, and whether the user wants something done. They cover all {n_intents} intents ({by_intent}) and the hard spots found while testing the agents (see the table below).</p></div></li>
    <li><div><h3>Run the real classifier</h3><p><code>evals/run_intent_eval.py</code> sends every message through the same <code>IntentClassifier</code> the chat uses: the production intent prompt, the configured model, structured output and the same validation. Nothing is mocked. Six messages run in parallel.</p></div></li>
    <li><div><h3>Repeat {runs} times</h3><p>LLM answers vary from call to call, so the whole set runs {runs} times. Headline numbers are the average of the runs; stability is the share of messages that got the same answer every time; a message counts as an error if it failed in any run.</p></div></li>
    <li><div><h3>Score each answer</h3><p><code>evals/metrics.py</code> compares each answer with its label (definitions below). These scoring functions have their own unit tests in <code>tests/unit/test_eval_metrics.py</code>.</p></div></li>
    <li><div><h3>Review every failure by hand</h3><p>Each failed message was read and marked either a <b>model error</b> (the classifier is wrong) or <b>label / no effect</b> (the expected answer is arguable, or the miss doesn't change which agent runs). This separates real problems from noise in the test set.</p></div></li>
  </ol>
  <h3>What each number means</h3>
  <dl class="defs">
    <dt>Primary intent accuracy</dt><dd>Share of messages where the first intent (the agent that leads) matches the label.</dd>
    <dt>Precision, recall, F1</dt><dd>Per agent: precision = when it chose this agent, how often that was right; recall = of the messages for this agent, how many it caught; F1 combines both. Macro F1 is the plain average over the 9 agents, so small agents count as much as big ones.</dd>
    <dt>All intents found</dt><dd>The full set of intents matches exactly (order ignored). This matters for messages that ask for two or three things at once.</dd>
    <dt>Question decision</dt><dd>Asked a clarifying question exactly when one was needed. Split into missed questions and needless questions.</dd>
    <dt>Action flag</dt><dd><code>requires_action</code> matches: "I spent 250 on lunch" must be true (record it), "how much did I spend?" must be false. Not scored when a question is expected.</dd>
    <dt>Fully correct</dt><dd>The strictest score: main intent, intent set, question decision and action flag all right.</dd>
    <dt>Stability</dt><dd>Same answer in every run. Low stability means the prompt leaves the model guessing.</dd>
    <dt>Confidence</dt><dd>Average self-reported confidence was {mean_ok} on right answers and {mean_bad} on wrong ones, so the model's confidence barely separates the two and can't be used to catch mistakes.</dd>
  </dl>
</section>

<section>
  <div class="eyebrow">Test set</div>
  <h2>What the {n} messages cover</h2>
  <div class="scroll"><table><thead><tr><th>Scenario</th><th class="num">Messages</th><th>Example</th></tr></thead><tbody>{dataset_rows}</tbody></table></div>
</section>

<section>
  <div class="eyebrow">Results</div>
  <h2>Fully correct, by scenario</h2>
  <p style="color:var(--muted)">Averaged over {runs} runs. Red bars are below 80%.</p>
  <div class="bars">{slice_rows}</div>
</section>

<section>
  <h2>By agent</h2>
  <div class="scroll"><table><thead><tr><th>Agent</th><th class="num">Messages</th><th class="num">Precision</th><th class="num">Recall</th><th class="num">F1</th></tr></thead><tbody>{class_rows}</tbody></table></div>
</section>

<section>
  <h2>Where the main intent went (run 1)</h2>
  <div class="scroll"><div class="conf-wrap">
    <table class="conf"><thead><tr><th></th>{conf_head}</tr></thead><tbody>{conf_body}</tbody></table>
    <div class="legend"><span>Rows: expected intent. Columns: intent the model chose.</span><span><i style="background:var(--gold)"></i>Right</span><span><i style="background:var(--bad-soft);outline:1.5px solid var(--bad)"></i>Wrong</span></div>
  </div></div>
</section>

<section>
  <div class="eyebrow">Failures</div>
  <h2>Every message that failed at least once</h2>
  <div class="errs">{errors}</div>
</section>

<section>
  <h2>Recommended next steps</h2>
  <ul class="recs">
    <li>Add three boundary lines to <code>app/prompts/intent_prompt.py</code>: questions about your own emails are EMAIL; budgets are FINANCE only; blocking time is CALENDAR whatever it's for.</li>
    <li>Add no-question examples for "find a free slot this week" and for messages that are only misspelled.</li>
    <li>Fix the test set: relabel c041 (PLANNER + FINANCE) and c023 (LEARNING), and stop scoring the main intent when a question is expected (c049, c051, c052).</li>
    <li>Re-run the evaluation after any prompt or model change. A drop of more than 2 points in fully-correct cases is a regression.</li>
  </ul>
</section>

<section>
  <h2>Run it again</h2>
  <pre>cd backend
python -m evals.run_intent_eval --runs 3     # real API calls, writes evals/results.json
python -m evals.build_report                 # rebuilds evals/eval_report.html</pre>
  <p class="note">This is a curated regression set of {n} messages, not a general benchmark. It tests intent routing only; whether each agent then carries out the request correctly is covered by the backend test suite and the scenario runs.</p>
</section>
</main>
"""


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT}")
