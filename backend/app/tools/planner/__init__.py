"""Planner tools: thin adapters from the framework (ToolContext + validated input) to PlannerService."""
from zoneinfo import ZoneInfo

from app.schemas.execution import PermissionCategory as Cat
from app.schemas.intent import Intent
from app.schemas.planner import (BreakDownIn, DayPlanOut, DayPlanRefIn, DeletedOut, OverviewIn, OverviewOut, PlanCreateIn, PlanDayIn, PlanOut,
                                 ReminderCreateIn, ReminderItem, ReminderListIn, ReminderListOut, ReminderPatch, ReminderRefIn, ReminderUpdateIn,
                                 RescheduleIn, RescheduleOut, TaskCreateIn, TaskItem, TaskListIn, TaskListOut, TaskPatch, TaskRefIn, TaskUpdateIn,
                                 UpcomingIn, UpcomingOut, day_plan_out, plan_text)
from app.services import planner_service as ps
from app.services.planner_service import PlannerService
from app.tools.registry import ToolContext, ToolRegistry, ToolSpec
from app.utils.recurrence import get_zone


def _zone(ctx: ToolContext) -> ZoneInfo:
    return get_zone(ctx.timezone)


def _reminder_notice() -> str | None:
    return "I'll notify you in LifeOS at that time." if ps.REMINDER_DELIVERY_ACTIVE else ps.DELIVERY_NOTICE


def _task_lines(items: list[TaskItem]) -> str:
    return "\n".join(f"  - {t.title}" + (f" (due {t.due})" if t.due else "") + (" - OVERDUE" if t.overdue else "")
                     for t in items)


def register(registry: ToolRegistry, svc: PlannerService) -> None:
    P = Intent.PLANNER

    async def create_task(ctx: ToolContext, i: TaskCreateIn) -> TaskItem:
        return TaskItem.from_model(await svc.create_task(ctx.user_id, ctx.timezone, i), _zone(ctx), ctx.now)

    async def update_task(ctx: ToolContext, i: TaskUpdateIn) -> TaskItem:
        patch = TaskPatch(**{k: v for k, v in i.model_dump(exclude={"task"}).items() if v not in (None, False)})  # chat never clears by omission
        return TaskItem.from_model(await svc.update_task(ctx.user_id, ctx.timezone, i.task, patch), _zone(ctx), ctx.now)

    async def complete_task(ctx: ToolContext, i: TaskRefIn) -> TaskItem:
        return TaskItem.from_model(await svc.complete_task(ctx.user_id, i.task), _zone(ctx), ctx.now)

    async def delete_task(ctx: ToolContext, i: TaskRefIn) -> DeletedOut:
        task = await svc.delete_task(ctx.user_id, i.task)
        return DeletedOut(id=str(task.id), title=task.title)

    async def list_tasks(ctx: ToolContext, i: TaskListIn) -> TaskListOut:
        tasks, total = await svc.list_tasks(ctx.user_id, status=i.status, priority=i.priority, limit=i.limit, list_name=i.list_name)
        return TaskListOut(items=[TaskItem.from_model(t, _zone(ctx), ctx.now) for t in tasks], total=total)

    async def upcoming(ctx: ToolContext, i: UpcomingIn) -> UpcomingOut:
        coming, overdue = await svc.upcoming(ctx.user_id, i.days)
        return UpcomingOut(upcoming=[TaskItem.from_model(t, _zone(ctx), ctx.now) for t in coming],
                           overdue=[TaskItem.from_model(t, _zone(ctx), ctx.now) for t in overdue])

    async def create_plan(ctx: ToolContext, i: PlanCreateIn) -> PlanOut:
        tasks = await svc.create_plan(ctx.user_id, ctx.timezone, i)
        return PlanOut(title=i.title, created=[TaskItem.from_model(t, _zone(ctx), ctx.now) for t in tasks])

    async def create_reminder(ctx: ToolContext, i: ReminderCreateIn) -> ReminderItem:
        return ReminderItem.from_model(await svc.create_reminder(ctx.user_id, ctx.timezone, i), _zone(ctx),
                                       _reminder_notice())

    async def update_reminder(ctx: ToolContext, i: ReminderUpdateIn) -> ReminderItem:
        patch = ReminderPatch(**i.model_dump(exclude={"reminder"}))
        return ReminderItem.from_model(await svc.update_reminder(ctx.user_id, ctx.timezone, i.reminder, patch),
                                       _zone(ctx), _reminder_notice())

    async def cancel_reminder(ctx: ToolContext, i: ReminderRefIn) -> ReminderItem:
        return ReminderItem.from_model(await svc.cancel_reminder(ctx.user_id, i.reminder), _zone(ctx))

    async def list_reminders(ctx: ToolContext, i: ReminderListIn) -> ReminderListOut:
        items, total = await svc.list_reminders(ctx.user_id, status=i.status, limit=i.limit)
        return ReminderListOut(items=[ReminderItem.from_model(r, _zone(ctx)) for r in items], total=total)

    async def reopen_task(ctx: ToolContext, i: TaskRefIn) -> TaskItem:
        return TaskItem.from_model(await svc.reopen_task(ctx.user_id, i.task), _zone(ctx), ctx.now)

    async def break_down(ctx: ToolContext, i: BreakDownIn) -> TaskItem:
        return TaskItem.from_model(await svc.break_down(ctx.user_id, i.task, i.steps), _zone(ctx), ctx.now)

    async def reschedule(ctx: ToolContext, i: RescheduleIn) -> RescheduleOut:
        moved = await svc.reschedule(ctx.user_id, ctx.timezone, i.which, i.to_date)
        return RescheduleOut(moved=[TaskItem.from_model(t, _zone(ctx), ctx.now) for t in moved], to=i.to_date[:10])

    async def plan_day(ctx: ToolContext, i: PlanDayIn) -> DayPlanOut:
        return day_plan_out(await svc.plan_day(ctx.user_id, ctx.timezone, i.date, i.start_time, i.end_time), _zone(ctx))

    async def get_plan(ctx: ToolContext, i: DayPlanRefIn) -> DayPlanOut:
        doc = await svc.get_day_plan(ctx.user_id, ctx.timezone, i.date)
        if doc is None:
            from app.core.errors import RecordNotFoundError
            raise RecordNotFoundError("There's no plan for that day yet. Ask me to plan it.")
        return day_plan_out(doc, _zone(ctx))

    async def overview(ctx: ToolContext, i: OverviewIn) -> OverviewOut:
        return overview_out(await svc.overview(ctx.user_id, ctx.timezone), _zone(ctx), ctx.now)

    def overview_text(o: OverviewOut) -> str:
        head = (f"{o.day_label}: {o.due_today} due today, {o.overdue} overdue, {o.done_today} done today "
                f"({o.done_this_week} this week), {o.open_total} open in total.")
        focus = ("\nFocus on:\n" + _task_lines(o.focus[:8])) if o.focus else "\nNothing urgent."
        plan = f"\nToday's plan has {sum(1 for b in o.plan.blocks if b.kind == 'task')} time block(s)." if o.plan else ""
        return head + focus + plan

    def reminder_line(o: ReminderItem, verb: str) -> str:
        return f"{verb}: '{o.message}' - {o.schedule}." + (f" {o.notice}" if o.notice else "")

    specs = [
        ToolSpec("planner_create_task", "CREATE_TASK", P, "Create a task", TaskCreateIn, TaskItem, create_task, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Created task '{o.title}'" + (f", due {o.due}." if o.due else "."),
                 describe=lambda i: f"Create task '{i.title}'" + (f" due {i.due_date}" if i.due_date else "")),
        ToolSpec("planner_update_task", "UPDATE_TASK", P, "Change a task's title, notes, due date or priority",
                 TaskUpdateIn, TaskItem, update_task, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Updated task '{o.title}'.", describe=lambda i: f"Update the task matching '{i.task}'"),
        ToolSpec("planner_complete_task", "COMPLETE_TASK", P, "Mark a task as done", TaskRefIn, TaskItem, complete_task,
                 Cat.INTERNAL_WRITE, render=lambda o: f"Marked '{o.title}' as done.",
                 describe=lambda i: f"Complete the task matching '{i.task}'"),
        ToolSpec("planner_delete_task", "DELETE_TASK", P, "Permanently delete a task", TaskRefIn, DeletedOut, delete_task,
                 Cat.CONSEQUENTIAL, render=lambda o: f"Deleted task '{o.title}'.",
                 describe=lambda i: f"Permanently delete the task matching '{i.task}'"),
        ToolSpec("planner_list_tasks", "LIST_TASKS", P, "List the user's tasks", TaskListIn, TaskListOut, list_tasks,
                 Cat.READ, idempotency="read_only",
                 render=lambda o: (f"You have {o.total} task(s):\n" + _task_lines(o.items)) if o.items else "You have no matching tasks."),
        ToolSpec("planner_upcoming_tasks", "GET_UPCOMING_TASKS", P, "Show tasks due soon and overdue tasks", UpcomingIn,
                 UpcomingOut, upcoming, Cat.READ, idempotency="read_only",
                 render=lambda o: ((("Overdue:\n" + _task_lines(o.overdue) + "\n") if o.overdue else "")
                                   + (("Upcoming:\n" + _task_lines(o.upcoming)) if o.upcoming else "Nothing else is due soon.")).strip()),
        ToolSpec("planner_create_plan", "CREATE_PLAN", P, "Create a daily or weekly plan as a set of tasks", PlanCreateIn,
                 PlanOut, create_plan, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Created plan '{o.title}' with {len(o.created)} task(s):\n" + _task_lines(o.created),
                 describe=lambda i: f"Create {i.period} plan '{i.title}' with {len(i.items)} task(s)"),
        ToolSpec("planner_create_reminder", "CREATE_REMINDER", P, "Create a one-time or recurring reminder", ReminderCreateIn,
                 ReminderItem, create_reminder, Cat.INTERNAL_WRITE, render=lambda o: reminder_line(o, "Reminder saved"),
                 describe=lambda i: f"Create {i.frequency} reminder '{i.message}'"),
        ToolSpec("planner_update_reminder", "UPDATE_REMINDER", P, "Change a reminder", ReminderUpdateIn, ReminderItem,
                 update_reminder, Cat.INTERNAL_WRITE, render=lambda o: reminder_line(o, "Reminder updated"),
                 describe=lambda i: f"Update the reminder matching '{i.reminder}'"),
        ToolSpec("planner_cancel_reminder", "CANCEL_REMINDER", P, "Cancel a reminder", ReminderRefIn, ReminderItem,
                 cancel_reminder, Cat.INTERNAL_WRITE, render=lambda o: f"Cancelled reminder '{o.message}'.",
                 describe=lambda i: f"Cancel the reminder matching '{i.reminder}'"),
        ToolSpec("planner_list_reminders", "LIST_REMINDERS", P, "List reminders", ReminderListIn, ReminderListOut,
                 list_reminders, Cat.READ, idempotency="read_only",
                 render=lambda o: (f"You have {o.total} reminder(s):\n" + "\n".join(f"  - {r.message} - {r.schedule}" for r in o.items))
                 if o.items else "You have no matching reminders."),
        ToolSpec("planner_reopen_task", "REOPEN_TASK", P, "Mark a done task as not done again", TaskRefIn, TaskItem, reopen_task,
                 Cat.INTERNAL_WRITE, render=lambda o: f"Reopened '{o.title}'.", describe=lambda i: f"Reopen the task matching '{i.task}'"),
        ToolSpec("planner_break_down_task", "BREAK_DOWN_TASK", P, "Split a task into concrete checklist steps with time estimates (AI-suggested)",
                 BreakDownIn, TaskItem, break_down, Cat.INTERNAL_WRITE, timeout_seconds=90.0,
                 render=lambda o: f"Broke '{o.title}' into steps (AI-suggested" + (f", about {o.estimate_minutes} min in total" if o.estimate_minutes else "")
                 + "):\n" + "\n".join(f"  {n}. {st.title}" for n, st in enumerate(o.subtasks, 1)),
                 describe=lambda i: f"Break the task matching '{i.task}' into steps"),
        ToolSpec("planner_reschedule_tasks", "RESCHEDULE_TASKS", P, "Move every overdue (or every due-today) task to another date",
                 RescheduleIn, RescheduleOut, reschedule, Cat.INTERNAL_WRITE,
                 render=lambda o: (f"Moved {len(o.moved)} task(s) to {o.to}:\n" + _task_lines(o.moved)) if o.moved else "There were no tasks to move.",
                 describe=lambda i: f"Move all {i.which} tasks to {i.to_date[:10]}"),
        ToolSpec("planner_plan_day", "PLAN_DAY", P,
                 "Plan a day: fit the user's open tasks into free time around their meetings (time-blocking). Use when the user asks to plan or "
                 "organise their day without listing the items themselves", PlanDayIn, DayPlanOut, plan_day, Cat.INTERNAL_WRITE, render=plan_text,
                 describe=lambda i: f"Plan {i.date[:10] if i.date else 'today'} around your calendar"),
        ToolSpec("planner_get_day_plan", "GET_DAY_PLAN", P, "Show the saved plan for a day", DayPlanRefIn, DayPlanOut, get_plan, Cat.READ,
                 idempotency="read_only", render=plan_text),
        ToolSpec("planner_overview", "GET_PLANNER_OVERVIEW", P, "Today at a glance: due today, overdue, done, what to focus on", OverviewIn,
                 OverviewOut, overview, Cat.READ, idempotency="read_only", render=overview_text),
    ]
    for spec in specs:
        registry.register(spec)



def overview_out(data: dict, zone: ZoneInfo, now) -> OverviewOut:
    from datetime import date as _date
    return OverviewOut(date=data["date"], day_label=_date.fromisoformat(data["date"]).strftime("%A %d %B"), overdue=data["overdue"],
                       due_today=data["due_today"], done_today=data["done_today"], done_this_week=data["done_this_week"],
                       open_total=data["open_total"], focus=[TaskItem.from_model(t, zone, now) for t in data["focus"]],
                       next_reminders=[ReminderItem.from_model(r, zone) for r in data["next_reminders"]],
                       plan=day_plan_out(data["plan"], zone) if data.get("plan") else None)
