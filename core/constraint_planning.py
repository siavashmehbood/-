"""Exact bounded scheduling of explicit tasks in the local reasoning engine.

Plans are recommendations, not actions. The search never calls any tool or
changes a task's external state. Unsupported input produces a clarification,
not a generic checklist or invented duration.
"""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
from math import inf
import re

LABEL = r"(?:«[^»؛،]{1,48}»|[^\W\d_][\w‌-]{0,39})"
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
MAX_TASKS, MAX_WORKERS, MAX_STATES = 8, 4, 60000
OPENING = re.compile(r"^(?:برای این کارها\s+برنامه[‌ ]ریزی کن|برنامه[‌ ]ریزی(?: کارها| کن)?)\s*[:：]\s*")
FOLLOW = re.compile(r"^همین برنامه\s+(?:را\s+)?با\s+")


@dataclass(frozen=True)
class ScheduleResult:
    status: str
    answer: str
    problem: dict | None = None
    schedule: tuple = ()
    makespan: int | None = None
    explored_states: int = 0


def _label(value):
    return value.strip("«»").strip()


def _normalize(value):
    return str(value or "").replace("ي", "ی").replace("ك", "ک").translate(DIGITS).strip()


def recognizes(text):
    normalized = _normalize(text)
    return bool(OPENING.match(normalized) or FOLLOW.match(normalized))


def _parse(text, prior):
    text = _normalize(text)
    if len(text) > 4000 or re.search(r"\d{6}", text):
        return (None, "ورودی برنامه بسیار طولانی است.") if recognizes(text) else (None, None)
    follow = re.fullmatch(r"همین برنامه\s+(?:را\s+)?با\s+(\d+)\s+نفر(?:\s+(?:و\s+)?مهلت\s+(\d+)\s+دقیقه)?[.؟?]?", text)
    if follow:
        if not prior:
            return None, "برنامهٔ فعالی برای محاسبهٔ دوباره ندارم."
        problem = dict(prior)
        problem["workers"] = int(follow.group(1))
        if follow.group(2) is not None:
            problem["deadline"] = int(follow.group(2))
        return problem, ""
    opening = OPENING.match(text)
    if not opening:
        return (None, "تعداد افراد یا مهلت برنامهٔ جدید را دقیق مشخص کن.") if FOLLOW.match(text) else (None, None)
    rest = text[opening.end():].rstrip(".؟?")
    if len(rest) > 4000:
        return None, "ورودی برنامه بسیار طولانی است."
    items = [s.strip() for s in re.split(r"[؛;،,]", rest) if s.strip()]
    tasks, dependencies = {}, []
    workers, deadline = None, None
    for clause in items:
        task = re.fullmatch(rf"کار\s+({LABEL})\s+(\d+)\s+دقیقه", clause)
        dep = re.fullmatch(rf"({LABEL})\s+(قبل|بعد)\s+از\s+({LABEL})", clause)
        count = re.fullmatch(r"(?:حداکثر\s+)?(\d+)\s+نفر", clause)
        limit = re.fullmatch(r"(?:مهلت|حداکثر زمان)\s+(\d+)\s+دقیقه", clause)
        if task:
            name = _label(task.group(1))
            if name in tasks:
                return None, f"مدت کار «{name}» بیش از یک‌بار مشخص شده است."
            tasks[name] = int(task.group(2))
        elif dep:
            a, direction, b = _label(dep.group(1)), dep.group(2), _label(dep.group(3))
            dependencies.append((a, b) if direction == "قبل" else (b, a))
        elif count and workers is None:
            workers = int(count.group(1))
        elif limit and deadline is None:
            deadline = int(limit.group(1))
        else:
            return None, f"قید برنامه‌ریزی «{clause}» را نتوانستم دقیق تفسیر کنم."
    return {"tasks": tasks, "dependencies": dependencies, "workers": workers if workers is not None else 1,
            "deadline": deadline}, ""


def _validate_problem(problem):
    tasks, deps = problem.get("tasks"), problem.get("dependencies")
    workers, deadline = problem.get("workers"), problem.get("deadline")
    if not isinstance(tasks, dict) or not 1 <= len(tasks) <= MAX_TASKS:
        return f"برنامه باید بین ۱ تا {MAX_TASKS} کار مشخص داشته باشد."
    if not isinstance(deps, (list, tuple)):
        return "پیش‌نیازهای برنامه معتبر نیستند."
    if type(workers) is not int or not 1 <= workers <= MAX_WORKERS:
        return f"تعداد افراد باید بین ۱ تا {MAX_WORKERS} باشد."
    if deadline is not None and (type(deadline) is not int or not 1 <= deadline <= 24 * 60):
        return "مهلت باید بین ۱ تا ۱۴۴۰ دقیقه باشد."
    for name, duration in tasks.items():
        if not isinstance(name, str) or not name or type(duration) is not int or not 1 <= duration <= 120:
            return "نام کار و مدت صحیح بین ۱ تا ۱۲۰ دقیقه لازم است."
    for edge in deps:
        if not isinstance(edge, (tuple, list)) or len(edge) != 2 or any(x not in tasks for x in edge):
            return "پیش‌نیاز به کاری اشاره می‌کند که مدت آن مشخص نشده است."
    return ""


def _cycle(names, deps):
    graph = {x: [] for x in names}
    for a, b in deps:
        graph[a].append(b)
    active, done = [], set()
    def visit(x):
        if x in active:
            return active[active.index(x):] + [x]
        if x in done:
            return []
        active.append(x)
        for y in graph[x]:
            path = visit(y)
            if path:
                return path
        active.pop()
        done.add(x)
        return []
    for name in names:
        path = visit(name)
        if path:
            return path
    return []


def verify_schedule(problem, schedule):
    """Check the returned schedule against every user-supplied constraint."""
    tasks, nworkers = problem["tasks"], problem["workers"]
    if len(schedule) != len(tasks):
        return False
    by_name = {}
    for name, worker, start, end in schedule:
        if (name not in tasks or name in by_name or not 1 <= worker <= nworkers
                or start < 0 or end - start != tasks[name]):
            return False
        by_name[name] = (worker, start, end)
    for a, b in problem["dependencies"]:
        if by_name[a][2] > by_name[b][1]:
            return False
    for worker in range(1, nworkers + 1):
        intervals = sorted((s, e) for w, s, e in by_name.values() if w == worker)
        if any(a[1] > b[0] for a, b in zip(intervals, intervals[1:])):
            return False
    return True


class SearchLimit(Exception):
    pass


def solve(problem):
    error = _validate_problem(problem)
    if error:
        return ScheduleResult("CLARIFY", "UNKNOWN: " + error)
    tasks, workers = problem["tasks"], problem["workers"]
    dependencies = problem["dependencies"]
    names = tuple(sorted(tasks))
    cycle = _cycle(names, dependencies)
    if cycle:
        return ScheduleResult("CYCLE", "برنامه شدنی نیست: پیش‌نیازها چرخه دارند: " + " ← ".join(cycle), problem)
    n = len(names)
    durations = tuple(tasks[name] for name in names)
    indices = {name: i for i, name in enumerate(names)}
    required = [0] * n
    for a, b in dependencies:
        required[indices[b]] |= 1 << indices[a]
    all_done = (1 << n) - 1
    successors = [[] for _ in names]
    for a, b in dependencies:
        successors[indices[a]].append(indices[b])

    @lru_cache(maxsize=None)
    def tail(i):
        return durations[i] + max((tail(j) for j in successors[i]), default=0)

    def lower_bound(done, running):
        active = dict(running)
        unfinished = [i for i in range(n) if not done & (1 << i)]
        work = sum(active.get(i, durations[i]) for i in unfinished)
        # Longest unfinished critical path ignoring worker contention.
        ends = {}
        def earliest(i):
            if done & (1 << i):
                return 0
            if i in active:
                return active[i]
            if i not in ends:
                ends[i] = durations[i] + max(
                    (earliest(j) for j in range(n) if required[i] & (1 << j)), default=0)
            return ends[i]
        critical = max((earliest(i) for i in unfinished), default=0)
        return max(critical, (work + workers - 1) // workers)

    chosen = {}
    explored = 0

    @lru_cache(maxsize=None)
    def best(done, running):
        nonlocal explored
        explored += 1
        if explored > MAX_STATES:
            raise SearchLimit
        if done == all_done:
            return 0
        running_mask = sum(1 << i for i, _ in running)
        ready = sorted((i for i in range(n) if not (done | running_mask) & (1 << i)
                        and required[i] & done == required[i]), key=lambda i: (-tail(i), i))
        free = workers - len(running)
        minimum = inf
        # Consider intentional idle capacity while another task runs; greedy
        # earliest-start can be suboptimal with limited parallel resources.
        lo = 0 if running else 1
        bound = lower_bound(done, running)
        for count in range(min(free, len(ready)), lo - 1, -1):
            for start in combinations(ready, count):
                active = tuple(sorted((*running, *((i, durations[i]) for i in start))))
                if not active:
                    continue
                delta = min(rem for _, rem in active)
                finished = sum(1 << i for i, rem in active if rem == delta)
                next_running = tuple((i, rem - delta) for i, rem in active if rem > delta)
                if delta + lower_bound(done | finished, next_running) >= minimum:
                    continue
                cost = delta + best(done | finished, next_running)
                if cost < minimum:
                    minimum = cost
                    chosen[(done, running)] = (start, delta, done | finished, next_running)
                if minimum == bound:
                    return minimum
        return minimum

    try:
        makespan = best(0, ())
    except SearchLimit:
        return ScheduleResult("LIMIT", "UNKNOWN: جست‌وجوی بهینه از سقف محاسبه عبور کرد؛ زمان قطعی اعلام نمی‌کنم.", problem, explored_states=explored)
    if makespan == inf:
        return ScheduleResult("CLARIFY", "UNKNOWN: برنامهٔ قابل بررسی پیدا نشد.", problem)
    elapsed, done, running = 0, 0, ()
    allocation, schedule = {}, []
    while done != all_done:
        start, delta, next_done, next_running = chosen[(done, running)]
        busy = set(allocation.values())
        available = [w for w in range(1, workers + 1) if w not in busy]
        for i, worker in zip(start, available):
            allocation[i] = worker
            schedule.append((names[i], worker, elapsed, elapsed + durations[i]))
        elapsed += delta
        allocation = {i: allocation[i] for i, _ in next_running}
        done, running = next_done, next_running

    schedule = tuple(sorted(schedule, key=lambda row: (row[2], row[1], row[0])))
    if not verify_schedule(problem, schedule) or max(row[3] for row in schedule) != makespan:
        return ScheduleResult("CLARIFY", "UNKNOWN: برنامهٔ محاسبه‌شده کنترل پیش‌نیازها را نگذرانده است.", problem)
    deadline = problem.get("deadline")
    if deadline is not None and makespan > deadline:
        head = f"با {workers} نفر، مهلت {deadline} دقیقه شدنی نیست؛ حداقل زمان {makespan} دقیقه است."
        status = "INFEASIBLE"
    else:
        head = f"برنامهٔ بهینه با {workers} نفر: حداقل زمان {makespan} دقیقه."
        status = "FEASIBLE"
    body = "\n".join(f"کار {name}: دقیقه {start} تا {end} (نفر {worker})" for name, worker, start, end in schedule)
    return ScheduleResult(status, head + "\n" + body, problem, schedule, int(makespan), explored)


def plan_text(text, prior=None):
    problem, error = _parse(text, prior)
    if error is None:
        return None
    if error:
        return ScheduleResult("CLARIFY", "UNKNOWN: " + error)
    return solve(problem)
