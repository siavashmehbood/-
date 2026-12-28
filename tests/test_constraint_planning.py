"""Independent scheduling oracle and public-runtime planning acceptance."""
import itertools
import json
import random
from pathlib import Path

import pytest

from core.constraint_planning import plan_text, solve, verify_schedule
from runtime.app import IranRuntime


QUERY = ("برای این کارها برنامه‌ریزی کن: کار آلفا ۳ دقیقه؛ کار بتا ۲ دقیقه؛ "
         "کار گاما ۴ دقیقه؛ آلفا قبل از گاما؛ بتا قبل از گاما؛ ۲ نفر؛ مهلت ۷ دقیقه.")


def make_runtime(root):
    config = json.loads((Path(__file__).parents[1] / "config.json").read_text(encoding="utf-8-sig"))
    config["language_engine"]["enabled"] = False
    (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
    return IranRuntime(root)


def test_public_runtime_replans_deadline_and_capacity_across_restart(tmp_path):
    r = make_runtime(tmp_path)
    try:
        answer = r.handle(QUERY)
        assert "حداقل زمان 7 دقیقه" in answer
        assert "کار گاما: دقیقه 3 تا 7" in answer
        assert r.dialogue.last_trace.reasoning_status == "SCHEDULE_FEASIBLE"
        answer = r.handle("همین برنامه با ۱ نفر")
        assert "شدنی نیست" in answer and "حداقل زمان 9 دقیقه" in answer
        assert r.dialogue.last_trace.reasoning_status == "SCHEDULE_INFEASIBLE"
    finally:
        r.close()
    r = IranRuntime(tmp_path)
    try:
        answer = r.handle("همین برنامه با ۲ نفر و مهلت ۸ دقیقه")
        assert "حداقل زمان 7 دقیقه" in answer and "شدنی نیست" not in answer
        assert r.dialogue.last_trace.reasoning_status == "SCHEDULE_FEASIBLE"
        r.handle("پایتون چیه؟")
        assert "constraint_schedule" not in r.dialogue.state.references
        assert r.handle("همین برنامه با ۳ نفر").startswith("UNKNOWN:")
    finally:
        r.close()


def test_cycles_and_missing_constraints_are_not_a_guess(tmp_path):
    r = make_runtime(tmp_path)
    try:
        answer = r.handle("برنامه‌ریزی کارها: کار الف ۳ دقیقه؛ کار ب ۲ دقیقه؛ الف قبل از ب؛ ب قبل از الف؛ ۱ نفر.")
        assert "چرخه" in answer and "شدنی نیست" in answer
        assert r.dialogue.last_trace.reasoning_status == "SCHEDULE_CYCLE"
        answer = r.handle("برنامه‌ریزی کارها: کار الف ۳ دقیقه؛ الف قبل از ب؛ ۱ نفر.")
        assert answer.startswith("UNKNOWN:") and "مدت" in answer
    finally:
        r.close()


def test_plan_does_not_route_tool_label_as_execution(tmp_path, monkeypatch):
    r = make_runtime(tmp_path)
    try:
        def forbidden(*args, **kwargs):
            raise AssertionError("plan-only request routed to tool execution")
        monkeypatch.setattr(r.orchestrator.router, "choose", forbidden)
        monkeypatch.setattr(r.computer_use, "execute", forbidden)
        answer = r.handle("برنامه‌ریزی کارها: کار «برنامه را باز کن» ۳ دقیقه؛ ۱ نفر.")
        assert "حداقل زمان 3 دقیقه" in answer
        assert r.dialogue.last_trace.reasoning_status == "SCHEDULE_FEASIBLE"
    finally:
        r.close()


def brute_force(problem):
    """Independent oracle: enumerate topological orders and worker assignments.

    Earliest start for each assigned worker order cannot be worse than any
    delayed schedule with the same order; enumeration is complete for this
    small test domain and does not use the event-DP implementation.
    """
    tasks = problem["tasks"]
    deps = problem["dependencies"]
    workers = problem["workers"]
    best = float("inf")
    for order in itertools.permutations(tasks):
        position = {task: i for i, task in enumerate(order)}
        if any(position[a] >= position[b] for a, b in deps):
            continue
        for assignment in itertools.product(range(workers), repeat=len(order)):
            end, free = {}, [0] * workers
            for task, worker in zip(order, assignment):
                start = max([free[worker]] + [end[a] for a, b in deps if b == task])
                end[task] = free[worker] = start + tasks[task]
            best = min(best, max(free))
    return best


def test_generated_schedules_match_independent_exhaustive_oracle():
    rng = random.Random(1729)
    for _ in range(65):
        names = [f"کار{i}" for i in range(rng.randint(3, 5))]
        tasks = {name: rng.randint(1, 8) for name in names}
        shuffled = list(names)
        rng.shuffle(shuffled)
        deps = [(a, b) for a, b in itertools.combinations(shuffled, 2) if rng.random() < .35]
        workers = rng.randint(1, 3)
        problem = {"tasks": tasks, "dependencies": deps, "workers": workers, "deadline": rng.randint(1, 20)}
        reference = brute_force(problem)
        actual = solve(problem)
        assert actual.makespan == reference, (problem, actual, reference)
        assert verify_schedule(problem, actual.schedule)
        expected = "FEASIBLE" if reference <= problem["deadline"] else "INFEASIBLE"
        assert actual.status == expected


def test_resource_limit_does_not_claim_optimality(monkeypatch):
    monkeypatch.setattr("core.constraint_planning.MAX_STATES", 1)
    result = plan_text(QUERY)
    assert result.status == "LIMIT"
    assert not result.schedule and result.makespan is None


@pytest.mark.parametrize("text", [
    "برنامه‌ریزی کارها: کار الف ۰ دقیقه؛ ۱ نفر",
    "برنامه‌ریزی کارها: کار الف ۳ دقیقه؛ کار الف ۴ دقیقه؛ ۱ نفر",
    "برنامه‌ریزی کارها: کار الف ۳ دقیقه؛ ۵ نفر",
    "برنامه‌ریزی کارها: کار الف ۳ دقیقه؛ ۱ نفر؛ همزمان با ب",
])
def test_unsupported_or_invalid_constraints_require_clarification(text):
    assert plan_text(text).status == "CLARIFY"


def test_eight_task_resource_bound_and_feasible_witness():
    problem = {"tasks": dict(zip("ABCDEFGH", [37, 12, 5, 16, 30, 20, 23, 11])),
               "dependencies": [("C", "D")], "workers": 4, "deadline": 41}
    # Independent lower bound: exhaustive worker partitions (ignore the
    # dependency only for this lower bound). A valid schedule of that length
    # proves optimality even for the larger eight-task problem.
    bound = float("inf")
    for assignment in itertools.product(range(4), repeat=8):
        load = [0] * 4
        for worker, duration in zip(assignment, problem["tasks"].values()):
            load[worker] += duration
        bound = min(bound, max(load))
    result = solve(problem)
    assert result.status == "FEASIBLE"
    assert result.makespan == bound == 41
    assert verify_schedule(problem, result.schedule)
