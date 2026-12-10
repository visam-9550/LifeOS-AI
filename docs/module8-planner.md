# Module 8: Planner agent

Tasks, reminders and a time-blocked plan for the day, in chat and on the Planner page (`/planner`: Today, Tasks, Reminders).

## What a task holds

Title, notes, due date (optionally with a time), priority, **estimate** (minutes), **list** (e.g. Work, Home), a **checklist of steps**,
and, once a day has been planned, its **time block**. Done tasks can be reopened. Every change is appended to the task's history.

## Plan my day (time-blocking)

`PlannerService.plan_day` + the pure `app/services/day_scheduler.py`:

1. **Window**: the user's working hours (`planner_day_start` / `planner_day_end` preferences, default 09:00-18:00; the Today tab saves
   new hours when you plan with them). For today, planning starts at the next quarter hour.
2. **Busy time**: Google Calendar meetings (timed, busy, not cancelled) and tasks that have their own time on that day (shown as "fixed
   time", never moved). If Calendar isn't connected or can't be reached, the plan says so.
3. **What gets planned**: open tasks that are overdue, due that day, due within 3 days, high priority, or have no due date. Tasks due later
   wait.
4. **Order**: overdue (oldest first), due that day, due soon, then priority, then oldest.
5. **Placement**: each task takes its estimate (30 min if none) in the earliest free slot it fits, with a 5-minute gap. Nothing is
   squeezed or split: a must-do task that fits nowhere is listed under "Didn't fit" with the reason; optional ones are only counted.
6. **Saved**: placed tasks get their time block; tasks planned on that day before but not now lose theirs. One plan per user and day
   (`day_plans`), re-planning replaces it.

## Agent actions (Intent PLANNER)

| Action | Example |
|---|---|
| `PLAN_DAY`, `GET_DAY_PLAN` | "Plan my day tomorrow", "What's my plan today?" |
| `CREATE_PLAN` | "Plan Saturday: gym at 7am, groceries at 10, then clean the garage" (items keep their times) |
| `GET_PLANNER_OVERVIEW` | "What's on my plate today?" |
| `RESCHEDULE_TASKS` | "Move my overdue tasks to tomorrow" (keeps each task's time of day) |
| `BREAK_DOWN_TASK` | "Break 'write the quarterly report' into steps" (AI-suggested steps + estimate) |
| `CREATE_TASK` (estimate, list, steps), `UPDATE_TASK`, `COMPLETE_TASK`, `REOPEN_TASK`, `DELETE_TASK`, `LIST_TASKS`, `GET_UPCOMING_TASKS` | |
| `CREATE_REMINDER`, `UPDATE_REMINDER`, `CANCEL_REMINDER`, `LIST_REMINDERS` | |

## REST API

`GET /tasks?status=&list=&q=&limit=` · `POST /tasks` · `PATCH /tasks/{id}` (`clear_due` removes the due date) · `POST /tasks/{id}/complete` ·
`POST /tasks/{id}/reopen` · `DELETE /tasks/{id}` · `GET /task-lists` · `POST|PATCH|DELETE /tasks/{id}/subtasks[/{step_id}]` ·
`POST /tasks/{id}/break-down` · `POST /tasks/reschedule` · `POST|GET /planner/day-plan` · `GET /planner/overview` · reminders as before.

## Tests

`tests/unit/test_day_scheduler.py` (ordering, gaps, meetings, what doesn't fit, parsers), `tests/api/test_planner_module.py` (plan around
meetings and fixed tasks, re-planning, working hours, privacy, chat, reschedule, steps, breakdown, overview, lists, timed plans), and the
existing `tests/api/test_planner.py`. Frontend: `lib/planner.test.ts`, `components/planner/planner-workspace.test.tsx`, `planner` e2e spec.
