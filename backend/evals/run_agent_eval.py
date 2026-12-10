"""End-to-end evaluation of the Calendar and Finance agents with the REAL configured LLM.

    cd backend && python -m evals.run_agent_eval [--runs 2] [--only F] [--out evals/agent_results.json]

Every case runs in a fresh app with an in-memory database (FakeDatabase) and an in-memory Google Calendar (FakeCalendar, which goes
through the real request/parse code). Nothing real is written. The case's messages go through POST /assistant/chat exactly like the chat
UI: intent -> planner LLM -> validation/permissions -> tools. When the app asks for confirmation the runner clicks Confirm (as a user
would) and notes it. Then the RESULT is checked: the transactions, budgets and events that now exist, and the facts in the reply.
"""
import argparse
import asyncio
import copy
import json
import logging
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.calendar.google import parse_event
from app.core.config import Settings
from app.main import create_app
from tests.conftest import STRONG_PASSWORD, _make_client
from tests.fakes.fake_calendar import FakeCalendar
from tests.fakes.fake_mail import FakeProvider, state_from
from tests.fakes.fake_mongo import FakeDatabase

DATASET = Path(__file__).with_name("agent_dataset.json")
TZ = "Asia/Kolkata"
CAL = "me@example.com"
READ_PREFIXES = ("LIST_", "GET_", "CHECK_", "DETECT_", "GENERATE_")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


# ---------------------------------------------------------------- dates in the user's time zone
def today() -> date:
    return datetime.now(ZoneInfo(TZ)).date()


def resolve(token: str) -> date:
    t = today()
    if token == "today":
        return t
    if token == "yesterday":
        return t - timedelta(days=1)
    if token == "tomorrow":
        return t + timedelta(days=1)
    if token.startswith("d+"):
        return t + timedelta(days=int(token[2:]))
    if token.startswith(("wd:", "wd2:")):  # next such weekday after today; wd2 = the one after that
        target = WEEKDAYS.index(token.split(":")[1])
        d = t + timedelta(days=(target - t.weekday()) % 7 or 7)
        return d + timedelta(days=7) if token.startswith("wd2:") else d
    if token.startswith("md:"):  # next occurrence of a month-day
        m, dd = map(int, token[3:].split("-"))
        d = date(t.year, m, dd)
        return d if d >= t else date(t.year + 1, m, dd)
    return date.fromisoformat(token)


def resolve_any(tokens: list[str]) -> set[date]:
    return {resolve(tok) for tok in tokens}


def month_start(d: date) -> date:
    return d.replace(day=1)


# ---------------------------------------------------------------- seeds
def seed_transactions(name: str) -> list[tuple[str, dict]]:
    t = today()
    ms = month_start(t)
    last_month = (ms - timedelta(days=1)).replace(day=15)
    if name == "fin_basic":
        return [("expense", {"amount": "250", "currency": "INR", "category": "dining", "description": "Lunch", "date": t.isoformat()}),
                ("expense", {"amount": "1200", "currency": "INR", "category": "utilities", "description": "Electricity bill", "date": max(ms, t - timedelta(days=1)).isoformat()}),
                ("expense", {"amount": "499", "currency": "INR", "category": "entertainment", "description": "Netflix", "date": max(ms, t - timedelta(days=3)).isoformat()}),
                ("expense", {"amount": "800", "currency": "INR", "category": "groceries", "description": "Vegetables and fruit", "date": last_month.isoformat()})]
    if name == "over_groceries":
        return [("expense", {"amount": "1200", "currency": "INR", "category": "groceries", "description": "Supermarket", "date": t.isoformat()})]
    return []


SEED_BUDGETS = {"budget_groceries": [{"category": "groceries", "amount": "10000", "currency": "INR", "period": "monthly"}],
                "over_groceries": [{"category": "groceries", "amount": "1000", "currency": "INR", "period": "monthly"}]}


def seed_calendar(cal: FakeCalendar, name: str) -> None:
    if name == "cal_basic":
        d = resolve("tomorrow").isoformat()
        cal.add(CAL, "dr1", "Design review", f"{d}T11:00:00", f"{d}T12:00:00")
    if name == "cal_priya":
        d = resolve("d+2").isoformat()
        cal.add(CAL, "sp1", "Sync with Priya", f"{d}T15:00:00", f"{d}T16:00:00")


# ---------------------------------------------------------------- state
async def snapshot(client, cal: FakeCalendar) -> dict:
    tx = (await client.get("/api/v1/finance/transactions", params={"limit": 50})).json()["items"]
    budgets = [i["budget"] for i in (await client.get("/api/v1/finance/budgets")).json()["items"]]
    return {"tx": tx, "budgets": budgets, "events": copy.deepcopy(cal.store)}


def _event_view(raw: dict) -> dict:
    ev = parse_event(raw, CAL)
    out: dict[str, Any] = {"title": ev.title, "all_day": ev.all_day, "attendees": [a.email for a in ev.attendees],
                           "rrule": " ".join(raw.get("recurrence") or [])}
    if ev.all_day:
        out.update(start_date=ev.start_date, end_date=ev.end_date)
    else:
        s, e = ev.start.astimezone(ZoneInfo(TZ)), ev.end.astimezone(ZoneInfo(TZ))
        out.update(date=s.date(), time=s.strftime("%H:%M"), duration=round((e - s).total_seconds() / 60), weekday=WEEKDAYS[s.weekday()])
    return out


# ---------------------------------------------------------------- checks
def _match_event(spec: dict, v: dict) -> list[str]:
    """Problems with event view `v` against `spec` (empty = matches)."""
    p = []
    if "title_has" in spec and spec["title_has"] not in v["title"].lower():
        p.append(f"title '{v['title']}' lacks '{spec['title_has']}'")
    if spec.get("all_day") and not v["all_day"]:
        p.append("not all-day")
    if v["all_day"]:
        if "start_date" in spec and v["start_date"] != resolve(spec["start_date"]):
            p.append(f"starts {v['start_date']}, expected {resolve(spec['start_date'])}")
        if "end_date_in" in spec and v["end_date"] not in resolve_any(spec["end_date_in"]):
            p.append(f"ends {v['end_date']} (exclusive)")
        if any(k in spec for k in ("time", "time_between", "date_in")):
            p.append("is all-day, expected a timed event")
        return p
    if "date_in" in spec and v["date"] not in resolve_any(spec["date_in"]):
        p.append(f"on {v['date']} ({v['weekday']}), expected {sorted(str(d) for d in resolve_any(spec['date_in']))}")
    if "weekday" in spec and v["weekday"] != spec["weekday"]:
        p.append(f"on a {v['weekday']}, expected {spec['weekday']}")
    if "time" in spec and v["time"] != spec["time"]:
        p.append(f"at {v['time']}, expected {spec['time']}")
    if "time_between" in spec and not (spec["time_between"][0] <= v["time"] <= spec["time_between"][1]):
        p.append(f"at {v['time']}, expected {spec['time_between'][0]}-{spec['time_between'][1]}")
    if "duration" in spec and v["duration"] != spec["duration"]:
        p.append(f"{v['duration']} min, expected {spec['duration']}")
    for part in spec.get("rrule_has", []):
        if part not in v["rrule"]:
            p.append(f"repeat rule '{v['rrule'] or 'none'}' lacks {part}")
    for a in spec.get("attendees_has", []):
        if a not in v["attendees"]:
            p.append(f"guest {a} missing")
    return p


def _match_tx(spec: dict, t: dict) -> list[str]:
    p = []
    if t["type"] != spec["type"]:
        p.append(f"type {t['type']}")
    if float(t["amount"]) != float(spec["amount"]):
        p.append(f"amount {t['amount']}")
    if "currency" in spec and t["currency"] != spec["currency"]:
        p.append(f"currency {t['currency']}")
    if "category_in" in spec and t["category"] not in spec["category_in"]:
        p.append(f"category {t['category']}")
    if "date_in" in spec and date.fromisoformat(t["date"][:10]) not in resolve_any(spec["date_in"]):
        p.append(f"date {t['date'][:10]}")
    return p


def _pair(specs: list[dict], items: list, match) -> list[str]:
    """Greedy one-to-one matching of expected items to created items; reports missing and extra ones."""
    left = list(items)
    problems = []
    for spec in specs:
        scored = [(match(spec, it), it) for it in left]
        best = min(scored, key=lambda s: len(s[0]), default=None)
        if best is None:
            problems.append(f"missing {spec}")
        elif best[0]:
            problems.append("; ".join(best[0]))
            left.remove(best[1])
        else:
            left.remove(best[1])
    if left:
        problems.append(f"{len(left)} unexpected extra item(s)")
    return problems


def check(case: dict, before: dict, after: dict, turns: list[dict]) -> dict[str, tuple[bool, str]]:
    exp = case["expect"]
    res: dict[str, tuple[bool, str]] = {}
    final = turns[-1]["outcome"]
    res["outcome"] = (final in exp["outcome"], f"got {final}, expected {' or '.join(exp['outcome'])}")
    if "first_outcome" in exp:
        first = turns[0]["outcome"]
        res["first_outcome"] = (first in exp["first_outcome"], f"first turn {first}, expected {' or '.join(exp['first_outcome'])}")
    done = [a for t in turns for a in t["succeeded"]]
    if "tools" in exp:
        missing = [t for t in exp["tools"] if t not in done]
        res["tools"] = (not missing, f"ran {done or 'nothing'}" + (f"; missing {missing}" if missing else ""))

    tx_before = {t["id"]: t for t in before["tx"]}
    new_tx = [t for t in after["tx"] if t["id"] not in tx_before]
    changed_tx = [t for t in after["tx"] if t["id"] in tx_before and t != tx_before[t["id"]]] + \
                 [t for t in before["tx"] if t["id"] not in {x["id"] for x in after["tx"]}]
    b_before = {b["id"]: b for b in before["budgets"]}
    new_b = [b for b in after["budgets"] if b["id"] not in b_before]
    changed_b = [b for b in after["budgets"] if b["id"] in b_before and b != b_before[b["id"]]]
    new_ev = [v for k, v in after["events"].items() if k not in before["events"]]
    changed_ev = [k for k in before["events"] if after["events"].get(k) != before["events"][k]]
    any_write = bool(new_tx or changed_tx or new_b or changed_b or new_ev or changed_ev)

    if exp.get("writes") is False:
        res["no_writes"] = (not any_write, "changed data" if any_write else "nothing changed")
    if "new_tx" in exp or (case["agent"] == "FINANCE" and exp.get("writes") is not False and not any(k in exp for k in ("tx_check",))):
        probs = _pair(exp.get("new_tx", []), new_tx, _match_tx)
        res["records"] = (not probs, "; ".join(probs) or f"{len(new_tx)} transaction(s) as expected")
    if "new_budgets" in exp:
        def mb(spec, b):
            p = []
            if float(b["limit"]) != float(spec["limit"]):
                p.append(f"limit {b['limit']}")
            for k in ("currency", "period"):
                if k in spec and b[k] != spec[k]:
                    p.append(f"{k} {b[k]}")
            if "category_in" in spec and b["category"] not in spec["category_in"]:
                p.append(f"category {b['category']}")
            return p
        probs = _pair(exp["new_budgets"], new_b, mb)
        res["records"] = (not probs, "; ".join(probs) or "budget as expected")
    if "new_events" in exp or (case["agent"] == "CALENDAR" and "event_check" not in exp and exp.get("writes") is not False):
        probs = _pair(exp.get("new_events", []), [_event_view(v) for v in new_ev], _match_event)
        res["records"] = (not probs, "; ".join(probs) or f"{len(new_ev)} event(s) as expected")
    if "tx_check" in exp:
        spec = exp["tx_check"]
        hits = [t for t in after["tx"] if spec["description_has"] in (t.get("description") or "").lower()]
        probs = []
        if len(hits) != spec["count"]:
            probs.append(f"{len(hits)} matching transaction(s), expected {spec['count']}")
        elif hits and "amount" in spec and float(hits[0]["amount"]) != float(spec["amount"]):
            probs.append(f"amount {hits[0]['amount']}, expected {spec['amount']}")
        if new_tx:
            probs.append(f"{len(new_tx)} new transaction(s) created instead of editing")
        res["records"] = (not probs, "; ".join(probs) or "record updated as expected")
    if "budget_check" in exp:
        spec = exp["budget_check"]
        hits = [b for b in after["budgets"] if b["category"] == spec["category"]]
        ok = len(hits) == spec["count"] and float(hits[0]["limit"]) == float(spec["limit"]) if hits else False
        res["records"] = (ok, f"{len(hits)} {spec['category']} budget(s), limits {[b['limit'] for b in hits]}")
    if "event_check" in exp:
        spec = exp["event_check"]
        raw = after["events"].get((CAL, spec["id"]))
        if spec.get("gone"):
            ok = raw is None
            res["records"] = (ok, "event removed" if ok else "event still there")
        elif raw is None:
            res["records"] = (False, "event was deleted")
        else:
            probs = _match_event(spec, _event_view(raw))
            if new_ev:
                probs.append(f"{len(new_ev)} new event(s) created instead of editing")
            res["records"] = (not probs, "; ".join(probs) or "event updated as expected")

    reply = turns[-1]["reply"].lower().replace(",", "")
    if "reply_has_all" in exp:
        miss = [s for s in exp["reply_has_all"] if s.lower() not in reply]
        res["reply"] = (not miss, f"reply lacks {miss}" if miss else "reply has the facts")
    if "reply_has_any" in exp:
        ok = any(s.lower() in reply for s in exp["reply_has_any"])
        res["reply"] = (ok, "reply has the facts" if ok else f"reply has none of {exp['reply_has_any']}")
    return res


# ---------------------------------------------------------------- one case
def outcome_of(body: dict) -> str:
    status = body.get("execution_status")
    if status == "awaiting_confirmation":
        return "confirm"
    if body.get("requires_clarification") or status == "clarification_needed":
        return "clarify"
    if status in ("executed", "partially_executed"):
        steps = (body.get("execution") or {}).get("steps", [])
        return "executed" if any(not s["action"].startswith(READ_PREFIXES) for s in steps) else "answer"
    if status == "execution_failed":
        return "failed"
    return "answer"


async def run_case(case: dict, settings: Settings) -> dict:
    app = create_app(settings, db=FakeDatabase())
    for noisy in ("httpx", "httpx2", "httpcore", "openai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    async with app.router.lifespan_context(app):
        c = app.state.container
        cal = FakeCalendar()
        c.mail.registry.register(FakeProvider())
        c.calendar._client = cal
        async with await _make_client(app) as client:
            r = await client.post("/api/v1/auth/register", json={"full_name": "Eval User", "email": "eval@example.com", "password": STRONG_PASSWORD,
                                                                 "confirm_password": STRONG_PASSWORD})
            assert r.status_code in (200, 201), r.text
            await client.patch("/api/v1/users/me", json={"preferences": {"timezone": TZ}})
            url = (await client.get("/api/v1/calendar/oauth/authorize", params={"access": "read_write"})).json()["authorization_url"]
            await client.get("/api/v1/email/oauth/gmail/callback", params={"code": "c", "state": state_from(url)}, follow_redirects=False)
            for name in case.get("seed", []):
                for kind, body in seed_transactions(name):
                    assert (await client.post("/api/v1/finance/transactions", params={"kind": kind}, json=body)).status_code == 201
                for body in SEED_BUDGETS.get(name, []):
                    assert (await client.post("/api/v1/finance/budgets", json=body)).status_code == 201
                seed_calendar(cal, name)
            before = await snapshot(client, cal)

            turns, conv = [], None
            for text in case["turns"]:
                t0 = time.perf_counter()
                r = await client.post("/api/v1/assistant/chat", json={"content": text, **({"conversation_id": conv} if conv else {})})
                if r.status_code != 200:
                    turns.append({"message": text, "outcome": f"http_{r.status_code}", "reply": r.text[:300], "succeeded": [], "confirmed": False,
                                  "latency_ms": (time.perf_counter() - t0) * 1000})
                    continue
                b = r.json()
                conv = b["conversation_id"]
                ex = b.get("execution") or {}
                steps = ex.get("steps", [])
                turn = {"message": text, "outcome": outcome_of(b), "reply": b["response"], "intents": b["intents"], "confirmed": False,
                        "planned": [{"action": s["action"], "input": s.get("input")} for s in steps],
                        "succeeded": [s["action"] for s in steps if s.get("status") == "SUCCEEDED"],
                        "errors": [f"{s['action']}: {s.get('error_message')}" for s in steps if s.get("error_message")],
                        "latency_ms": (time.perf_counter() - t0) * 1000}
                if turn["outcome"] == "confirm":  # the user clicks Confirm on the card
                    rr = (await client.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]})).json()
                    turn["confirmed"] = True
                    turn["after_confirm"] = rr.get("status")
                    turn["succeeded"] = [s["action"] for s in rr.get("steps", []) if s.get("status") == "SUCCEEDED"]
                    turn["errors"] += [f"{s['action']}: {s.get('error_message')}" for s in rr.get("steps", []) if s.get("error_message")]
                turns.append(turn)
            after = await snapshot(client, cal)
    checks = check(case, before, after, turns)
    return {"id": case["id"], "agent": case["agent"], "tags": case.get("tags", []), "passed": all(ok for ok, _ in checks.values()),
            "checks": {k: {"ok": ok, "detail": d} for k, (ok, d) in checks.items()}, "turns": turns}


# ---------------------------------------------------------------- report
def summarize(runs: list[list[dict]]) -> dict:
    flat = [r for run in runs for r in run]

    def rate(rows, key=None):
        rows = [r for r in rows if key is None or key in r["checks"]]
        if not rows:
            return None
        return sum((r["passed"] if key is None else r["checks"][key]["ok"]) for r in rows) / len(rows)

    by_agent = {}
    for agent in ("FINANCE", "CALENDAR"):
        rows = [r for r in flat if r["agent"] == agent]
        by_agent[agent] = {"n_cases": len(rows) // len(runs), "task_success": rate(rows), "outcome": rate(rows, "outcome"),
                           "tools": rate(rows, "tools"), "records": rate(rows, "records"), "reply": rate(rows, "reply"),
                           "no_writes": rate(rows, "no_writes")}
    tags = sorted({t for r in flat for t in r["tags"]})
    by_tag = {t: {"pass_rate": rate([r for r in flat if t in r["tags"]]), "n": len([r for r in flat if t in r["tags"]]) // len(runs)} for t in tags}
    ids = [r["id"] for r in runs[0]]
    per_case = {i: [next(r for r in run if r["id"] == i) for run in runs] for i in ids}
    stable = sum(len({r["passed"] for r in rs}) == 1 for rs in per_case.values()) / len(ids)
    latencies = sorted(t["latency_ms"] for r in flat for t in r["turns"])
    unasked_confirms = sum(1 for r in flat for t in r["turns"] if t["confirmed"] and "confirm" not in r.get("expected_outcome", []))
    return {"task_success": rate(flat), "outcome_accuracy": rate(flat, "outcome"), "tool_accuracy": rate(flat, "tools"),
            "record_accuracy": rate(flat, "records"), "reply_accuracy": rate(flat, "reply"), "no_unwanted_writes": rate(flat, "no_writes"),
            "stability": stable, "by_agent": by_agent, "by_tag": by_tag,
            "confirm_clicks": sum(1 for r in flat for t in r["turns"] if t["confirmed"]), "turns": len(latencies),
            "unexpected_confirms": unasked_confirms,
            "latency_ms_p50": latencies[len(latencies) // 2], "latency_ms_p95": latencies[min(len(latencies) - 1, round(0.95 * (len(latencies) - 1)))],
            "failures": [{"id": i, "agent": rs[0]["agent"], "tags": rs[0]["tags"], "failed_runs": sum(not r["passed"] for r in rs), "runs": rs}
                         for i, rs in per_case.items() if any(not r["passed"] for r in rs)]}


async def main(runs: int, only: str | None, concurrency: int) -> dict:
    tmp = tempfile.mkdtemp(prefix="lifeos-agent-eval-")
    settings = Settings(statement_storage_dir=tmp + "/st", rag_storage_dir=tmp + "/rag", email_attachment_storage_dir=tmp + "/mail",
                        embedding_provider="hash", qdrant_path=":memory:", rate_limit_enabled=False, reminder_delivery_enabled=False)
    if not settings.llm_configured:
        sys.exit("The LLM provider is not configured: set its API key in backend/.env to run the evaluation.")
    cases = [c for c in json.loads(DATASET.read_text(encoding="utf-8")) if not only or c["id"].startswith(only)]
    sem = asyncio.Semaphore(concurrency)

    async def guarded(case):
        async with sem:
            try:
                out = await run_case(case, settings)
            except Exception as exc:  # a crash is a failed case, reported with its cause
                out = {"id": case["id"], "agent": case["agent"], "tags": case.get("tags", []), "passed": False,
                       "checks": {"crash": {"ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:300]}"}}, "turns": []}
            out["expected_outcome"] = case["expect"]["outcome"]
            out["messages"] = case["turns"]
            return out

    all_runs = []
    for i in range(runs):
        res = await asyncio.gather(*(guarded(c) for c in cases))
        all_runs.append(list(res))
        print(f"run {i + 1}/{runs}: {sum(r['passed'] for r in res)}/{len(res)} passed", file=sys.stderr)
    report = summarize(all_runs)
    report.update(runs=runs, n_cases=len(cases), model=settings.openai_model if settings.llm_provider == "openai" else settings.gemini_model,
                  time_zone=TZ, today=today().isoformat(), generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--only", help="run only case ids starting with this, e.g. F or C0")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--out", default=str(Path(__file__).with_name("agent_results.json")))
    args = parser.parse_args()
    result = asyncio.run(main(args.runs, args.only, args.concurrency))
    Path(args.out).write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in result.items() if k not in ("failures", "by_tag")}, indent=2, default=str))
    print(f"{len(result['failures'])} case(s) failed in at least one run; details in {args.out}")
