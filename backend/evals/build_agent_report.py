"""Render evals/agent_eval_report.html from evals/agent_results.json (written by run_agent_eval).

    cd backend && python -m evals.build_agent_report

Numbers come from agent_results.json. NOTES is the hand-written diagnosis of each failing case from the latest reviewed run.
"""
import json
from datetime import datetime
from html import escape
from pathlib import Path

from evals.build_report import TEMPLATE as INTENT_TEMPLATE

HERE = Path(__file__).parent
RESULTS = HERE / "agent_results.json"
DATASET = HERE / "agent_dataset.json"
OUT = HERE / "agent_eval_report.html"

STYLE = INTENT_TEMPLATE.split("<main>")[0].replace("<title>Intent Agent Evaluation</title>", "<title>Calendar and Finance Agent Evaluation</title>")

TAG_LABEL = {
    "record": "Record an expense or income", "terse": "Very short message", "currency": "Other currency", "date": "Relative dates",
    "multi_item": "Two items in one message", "hinglish": "Hinglish", "budget": "Budgets", "clarify": "Needs a question first",
    "advice": "Advice, nothing to record", "read": "Questions about my data", "period": "Named periods", "update": "Change an existing item",
    "delete": "Delete an item", "multi_turn": "Over several messages", "create": "Create an event", "part_of_day": "Morning / afternoon",
    "recurring": "Repeating events", "all_day": "All-day events", "guests": "Inviting guests", "availability": "Am I free?",
}

CHECKS = {"outcome": "Right outcome", "first_outcome": "Asked first", "tools": "Right tool ran", "records": "Data correct",
          "reply": "Reply has the facts", "no_writes": "Nothing written", "crash": "Crashed"}

# verdict, what went wrong, where to fix it
NOTES: dict[str, tuple[str, str, str]] = {
    "F09": ("model", "The planner sends category 'food', which is not a real category. The budget is created, says 'Created food monthly budget', "
                     "but it matches none of your spending (food spending is stored as groceries or dining), so it will always show 0 spent.",
            "Map 'food' to groceries/dining (or ask which) before creating a budget; reject budget categories that no transaction can have."),
    "F18": ("model", "In one run the planner looked for a transaction called 'Netflix expense'. The stored one is 'Netflix', so nothing matched and "
                     "the delete failed after the user had already confirmed.",
            "When matching a transaction, drop filler words such as 'expense', 'transaction' and 'payment'."),
    "F19": ("model", "'Change my groceries budget to 15000' gets the question 'Which category should it go under?' although the message names the "
                     "category and a groceries budget exists.",
            "UPDATE_BUDGET should find the budget by the category in the message; the planner prompt needs a 'change my X budget' example."),
    "F20": ("model", "'I spent 450' correctly asks what it was for, and the second message records it correctly. But the first reply is marked as a "
                     "failed execution, so the chat shows a failure badge on a normal question.",
            "In chat_status, treat a missing category/description error as clarification_needed."),
    "C05": ("model", "'Daily standup at 9:30 on weekdays' is saved as a weekly repeat starting Monday, so it only happens on Mondays. The tool has a "
                     "'weekdays' option and the model doesn't use it.",
            "Planner prompt: 'on weekdays' / 'every weekday' means repeat=weekdays."),
    "C07": ("model", "In one run the email address went into the title ('Call with bob@example.com') and the guest list stayed empty, so Bob is never "
                     "invited and no confirmation was asked. The other run invited him correctly.",
            "Planner rule: any email address named for a meeting goes in attendees. As a backstop, move addresses found in the title into attendees."),
    "C17": ("model", "In one run 'Rename the design review to Architecture review' was not routed to Calendar; the general assistant replied that it "
                     "can't do that.",
            "Intent prompt: renaming, moving or changing a named event is CALENDAR."),
    "C19": ("model", "'Push my sync with Priya to 5pm' moved the meeting from Tuesday to Monday. The planner had to guess the event's date and "
                     "filled in tomorrow.",
            "Let calendar_update_event take a new time without a date and keep the event's own date in the backend."),
    "C21": ("model", "'Add ravi@example.com to the design review' goes to the Email agent and saves an email draft. The event is not changed.",
            "Intent prompt: adding or removing a guest on an event is CALENDAR, even when the message contains an email address."),
}


def pct(v, digits=0):
    return "n/a" if v is None else f"{v * 100:.{digits}f}%"


def _inputs(planned: list[dict]) -> str:
    parts = []
    for p in planned:
        args = {k: v for k, v in (p.get("input") or {}).items() if v not in (None, False, [], "none", "posted") and k not in ("alert_thresholds", "allow_duplicate")}
        parts.append(f"{p['action']} {json.dumps(args, ensure_ascii=False)}")
    return " · ".join(parts) or "no tool planned"


def build() -> str:
    r = json.loads(RESULTS.read_text(encoding="utf-8"))
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    runs = r["runs"]
    when = datetime.fromisoformat(r["generated_at"]).strftime("%d %b %Y, %H:%M UTC")
    fin, calr = r["by_agent"]["FINANCE"], r["by_agent"]["CALENDAR"]

    tiles = [
        ("Tasks fully correct", pct(r["task_success"], 1), "Every check passed"),
        ("Finance", pct(fin["task_success"], 1), f"{fin['n_cases']} cases"),
        ("Calendar", pct(calr["task_success"], 1), f"{calr['n_cases']} cases"),
        ("Right outcome", pct(r["outcome_accuracy"], 1), "Did it / asked / confirmed / answered"),
        ("Data correct", pct(r["record_accuracy"], 1), "Amounts, dates, times, categories"),
        ("No unwanted writes", pct(r["no_unwanted_writes"]), "When nothing should change"),
        ("Same result both runs", pct(r["stability"], 1), f"{runs} runs per case"),
        ("Median reply time", f"{r['latency_ms_p50'] / 1000:.1f} s", f"p95 {r['latency_ms_p95'] / 1000:.1f} s per message"),
    ]
    tiles_html = "".join(f'<div class="tile"><div class="tl">{escape(a)}</div><div class="tv">{b}</div><div class="ts">{escape(c)}</div></div>' for a, b, c in tiles)

    rows = ""
    for key, label in (("task_success", "Fully correct"), ("outcome", "Right outcome"), ("tools", "Right tool ran"), ("records", "Data correct"),
                       ("reply", "Reply has the facts"), ("no_writes", "Nothing written when it shouldn't")):
        rows += f"<tr><td>{label}</td><td class='num'>{pct(fin[key], 1)}</td><td class='num'>{pct(calr[key], 1)}</td></tr>"

    tags = sorted(r["by_tag"].items(), key=lambda kv: (kv[1]["pass_rate"] if kv[1]["pass_rate"] is not None else 1, kv[0]))
    bars = "".join(
        f'<div class="bar-row" title="{escape(TAG_LABEL.get(t, t))}: {pct(v["pass_rate"])} of {v["n"]} cases fully correct over {runs} runs">'
        f'<span class="bl">{escape(TAG_LABEL.get(t, t))}<em>{v["n"]} cases</em></span>'
        f'<span class="track"><span class="fill{" low" if v["pass_rate"] < 0.8 else ""}" style="width:{v["pass_rate"] * 100:.1f}%"></span></span>'
        f'<span class="bv">{pct(v["pass_rate"])}</span></div>' for t, v in tags)

    by_agent_tag: dict[tuple[str, str], list[dict]] = {}
    for c in data:
        by_agent_tag.setdefault((c["agent"], c["tags"][0]), []).append(c)
    set_rows = ""
    for c in data:
        set_rows += (f"<tr><td><code>{c['id']}</code></td><td>{escape(' → '.join(c['turns']))}</td>"
                     f"<td>{escape(', '.join(TAG_LABEL.get(t, t) for t in c['tags']))}</td></tr>")

    fails = ""
    for f in sorted(r["failures"], key=lambda f: (NOTES.get(f["id"], ("model",))[0] != "model", -f["failed_runs"], f["id"])):
        verdict, why, fix = NOTES.get(f["id"], ("new", "Not reviewed yet.", ""))
        pill = {"model": ("model", "Agent error"), "check": ("label", "Check too strict"), "new": ("new", "Not reviewed")}[verdict]
        runs_html = ""
        for i, run in enumerate(f["runs"], 1):
            bad = [f"{CHECKS.get(k, k)}: {v['detail']}" for k, v in run["checks"].items() if not v["ok"]]
            last = run["turns"][-1] if run["turns"] else {}
            planned = _inputs([p for t in run["turns"] for p in t.get("planned", [])])
            runs_html += (f"<dt>Run {i}</dt><dd><b>{'Passed' if run['passed'] else 'Failed'}</b>"
                          f"{' — ' + escape('; '.join(bad)) if bad else ''}<br><span class='mono small'>{escape(planned[:360])}</span>"
                          f"{'<br><span class=small>Reply: ' + escape(last.get('reply', '')[:220].replace(chr(10), ' ')) + '</span>' if last else ''}</dd>")
        fails += (f'<article class="err"><div class="eh"><code>{f["id"]}</code><span class="pill {pill[0]}">{pill[1]}</span>'
                  f'<span class="runs">{f["agent"].title()} · failed {f["failed_runs"]} of {runs} runs</span></div>'
                  f'<p class="msg">{" → ".join("“" + escape(m) + "”" for m in f["runs"][0].get("messages", []))}</p>'
                  f'<dl>{runs_html}<dt>Why</dt><dd>{escape(why)}</dd>{f"<dt>Fix</dt><dd>{escape(fix)}</dd>" if fix else ""}</dl></article>')

    n_model = sum(1 for f in r["failures"] if NOTES.get(f["id"], ("",))[0] == "model")
    return (STYLE + BODY).format(
        model=escape(r["model"]), when=when, n=r["n_cases"], runs=runs, turns=r["turns"], tz=r["time_zone"], today=r["today"],
        succ=pct(r["task_success"], 1), fin=pct(fin["task_success"], 1), cal=pct(calr["task_success"], 1), nowrite=pct(r["no_unwanted_writes"]),
        reply=pct(r["reply_accuracy"]), n_fail=len(r["failures"]), n_model=n_model, n_fin=fin["n_cases"], n_cal=calr["n_cases"],
        tiles=tiles_html, agent_rows=rows, bars=bars, set_rows=set_rows, failures=fails, clicks=r["confirm_clicks"],
    )


BODY = """
<style>.small {{ font-size: 12.5px; color: var(--muted); }} td code {{ white-space: nowrap; }}</style>
<main>
<header style="display:grid;gap:10px">
  <div class="eyebrow">LifeOS AI · Assistant quality</div>
  <h1>Calendar and Finance Agent Evaluation</h1>
  <div class="meta"><span>Model <span class="mono">{model}</span></span><span>{n} cases × {runs} runs = {turns} chat messages</span><span>User time zone {tz}, today {today}</span><span>{when}</span></div>
</header>

<section class="verdict" aria-label="Summary">
  <h2 style="color:#fff">Summary</h2>
  <p>Across {n} real conversations, the agents completed <b>{succ}</b> of tasks exactly right: <b>{fin}</b> for Finance and <b>{cal}</b> for Calendar. They never changed data when they shouldn't have ({nowrite}), and when you asked about your data the reply contained the right facts {reply} of the time.</p>
  <p>{n_fail} cases failed at least once; <b>{n_model}</b> are real agent mistakes. The serious ones write the wrong thing without noticing: an invited guest put in the title instead of the guest list, a moved meeting jumping to a different day, and a "food" budget that won't count food spending.</p>
</section>

<section aria-label="Headline numbers"><div class="tiles">{tiles}</div></section>

<section>
  <div class="eyebrow">Method</div>
  <h2>How the evaluation was done</h2>
  <div class="flow" aria-label="Pipeline">
    <span class="box">agent_dataset.json</span><span class="arrow">→</span>
    <span class="box">fresh app + seeded data</span><span class="arrow">→</span>
    <span class="box hl">POST /assistant/chat (real model)</span><span class="arrow">→</span>
    <span class="box">Confirm if asked</span><span class="arrow">→</span>
    <span class="box">check the stored data</span><span class="arrow">→</span>
    <span class="box">agent_results.json</span>
  </div>
  <ol class="steps">
    <li><div><h3>Write cases with the expected result</h3><p>{n} cases ({n_fin} Finance, {n_cal} Calendar). Each has one or more messages and states what must be true afterwards: for example "an expense of 250 INR, category dining, dated today", or "the Design review now starts at 15:00 tomorrow and still lasts 60 minutes", or "nothing was written and a question was asked".</p></div></li>
    <li><div><h3>Start a clean, isolated app per case</h3><p><code>evals/run_agent_eval.py</code> starts the real backend with an in-memory database and an in-memory Google Calendar that uses the real Google request and parsing code. It signs up a test user in Asia/Kolkata, connects the calendar, and adds the case's starting data (for example four transactions, a groceries budget, or a "Design review" tomorrow at 11:00). Nothing real is touched.</p></div></li>
    <li><div><h3>Chat exactly like the app does</h3><p>Each message goes to <code>POST /api/v1/assistant/chat</code>: intent classifier, planner, validation, permissions and the tools, all with the real model. When the app shows a Confirm card, the runner clicks Confirm, as you would ({clicks} clicks in total).</p></div></li>
    <li><div><h3>Check the result, not the wording</h3><p>After the conversation the runner reads back every transaction, budget and event and compares them with the expected result. Read-only questions are checked for the right numbers in the reply (for example 1,949 for "how much did I spend this month"). Any extra or changed record counts as a failure.</p></div></li>
    <li><div><h3>Run twice, review failures by hand</h3><p>All cases run {runs} times because model answers vary. A case counts as failed if any run failed. Each failure was read and marked as an agent error or a check that was too strict.</p></div></li>
  </ol>
  <h3>What is checked</h3>
  <dl class="defs">
    <dt>Right outcome</dt><dd>The agent did the task, asked a question, asked for confirmation or answered, as the case expects. Deleting and inviting guests must ask for confirmation first.</dd>
    <dt>Right tool ran</dt><dd>The expected tool actually succeeded, for example UPDATE_EVENT for a move rather than a new event.</dd>
    <dt>Data correct</dt><dd>The stored records match: amount, currency, type, category, date; event title, day, start time, length, repeat rule, all-day dates and guests. No extra records.</dd>
    <dt>Reply has the facts</dt><dd>For questions about your data, the reply contains the right totals or names from the seeded data.</dd>
    <dt>Nothing written</dt><dd>For vague requests, advice and questions, no data changed at all.</dd>
    <dt>Fully correct</dt><dd>All of the checks above that apply to the case passed.</dd>
  </dl>
</section>

<section>
  <div class="eyebrow">Results</div>
  <h2>By agent</h2>
  <div class="scroll"><table><thead><tr><th>Check</th><th class="num">Finance</th><th class="num">Calendar</th></tr></thead><tbody>{agent_rows}</tbody></table></div>
</section>

<section>
  <h2>Fully correct, by scenario</h2>
  <p style="color:var(--muted)">A case can belong to several scenarios. Red bars are below 80%.</p>
  <div class="bars">{bars}</div>
</section>

<section>
  <div class="eyebrow">Failures</div>
  <h2>Every case that failed at least once</h2>
  <div class="errs">{failures}</div>
</section>

<section>
  <h2>Recommended fixes</h2>
  <ul class="recs">
    <li><b>Guests:</b> when a message names an email address for a meeting, put it in <code>attendees</code>; and route "add someone to an event" to Calendar, not Email. Both are planner and intent prompt rules.</li>
    <li><b>Moving to a new time only:</b> keep the event's own date. Let <code>calendar_update_event</code> take a time without a date, and fill the date from the event in the backend instead of trusting the model.</li>
    <li><b>Budget categories:</b> map "food" (and similar words) to a real category, or ask, instead of creating a budget that matches no spending. Look up an existing budget by its category for "change my groceries budget".</li>
    <li><b>Finding records:</b> ignore filler words like "expense" or "transaction" when matching "the Netflix expense".</li>
    <li><b>All-day ranges and weekday repeats:</b> say in the tool description that the end date is the last day (inclusive), and that "on weekdays" means repeat on weekdays.</li>
    <li><b>Status:</b> when a record needs a missing detail ("I spent 450"), report it as a question, not as a failure.</li>
  </ul>
</section>

<section>
  <h2>All {n} cases</h2>
  <div class="scroll"><table><thead><tr><th>Case</th><th>Messages</th><th>Scenario</th></tr></thead><tbody>{set_rows}</tbody></table></div>
</section>

<section>
  <h2>Run it again</h2>
  <pre>cd backend
python -m evals.run_agent_eval --runs 2      # real API calls, about 5 minutes, writes evals/agent_results.json
python -m evals.run_agent_eval --only C1     # just the cases whose id starts with C1
python -m evals.build_agent_report           # rebuilds evals/agent_eval_report.html</pre>
  <p class="note">The calendar and database are in-memory copies, so this measures the agents' understanding and the backend logic, not Google's servers. Dates are relative to the day the eval runs, so results can shift slightly near month ends or weekends.</p>
</section>
</main>
"""


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT}")
