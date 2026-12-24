"""The review as a LangGraph graph.

fetch_repo -> index -> static_checks -> assess (one per category) -> verify
verify sends a category back to assess once, then -> synthesize -> save
"""

import operator
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from plumbline.agent import prompts
from plumbline.domain import progress, report, scoring
from plumbline.domain.budget import Budget
from plumbline.domain.checks import run_checks
from plumbline.domain.chunking import chunk_file
from plumbline.domain.findings import Finding, locate, unsupported
from plumbline.domain.models import Category, CheckResult, RepoSnapshot
from plumbline.domain.rubric import criteria_for, has_material
from plumbline.domain.secrets import redact
from plumbline.providers.base import ChatModel, ModelError, T, Usage
from plumbline.retrieval.base import Retriever
from plumbline.tracing import NoTrace, Trace

MAX_ROUNDS = 2
KEEP_SHARE = 0.5  # below this share of confirmed findings, a category is assessed again


@dataclass(frozen=True)
class Answer:
    round: int
    content: prompts.Assessment | None  # None when there was nothing to rate


@dataclass(frozen=True)
class Draft:
    """One category after its quotes were checked."""

    category: Category
    round: int
    ratings: dict[str, int]
    findings: tuple[Finding, ...] = ()
    rejected: tuple[str, ...] = ()


def _latest(old: dict, new: dict) -> dict:
    return {**old, **new}


class State(TypedDict, total=False):
    snapshot: RepoSnapshot  # secrets are hidden from static_checks onwards
    checks: list[CheckResult]
    answers: Annotated[dict[Category, Answer], _latest]  # what the model claimed, not yet checked
    drafts: Annotated[dict[Category, Draft], _latest]
    usage: Annotated[list[Usage], operator.add]
    review: report.Review
    markdown: str


class AssessInput(TypedDict):
    snapshot: RepoSnapshot
    checks: list[CheckResult]
    category: Category
    round: int
    rejected: tuple[str, ...]


@dataclass
class Tools:
    fetch: Callable[[], RepoSnapshot]
    retriever: Retriever
    model: ChatModel
    save: Callable[[RepoSnapshot, report.Review, str, list[Usage]], None]
    budget: Budget
    run_id: UUID
    trace: Trace = field(default_factory=NoTrace)
    progress: Callable[[str], None] = lambda _: None  # told about each finished step


def _ask(tools: Tools, step: str, system: str, prompt: str, schema: type[T]) -> tuple[T, list]:
    """Ask within the budget. An unusable answer gets one more try."""
    used: list[Usage] = []
    for _ in range(2):
        worst = tools.model.worst_case_usd(system, prompt)
        tools.budget.reserve(worst)
        cost = 0.0
        try:
            answer, usage = tools.model.ask(step, system, prompt, schema)
            cost = usage.cost_usd
            used.append(usage)
            tools.trace.generation(usage, system, prompt, answer)
        finally:
            tools.budget.settle(worst, cost)
        if answer is not None:
            return answer, used
    raise ModelError(f"No usable answer for {step}")


def confirm(category: Category, given: Answer, repo: RepoSnapshot) -> Draft:
    """Keep what code can prove. Everything the model says passes through here."""
    answer = given.content
    if answer is None:
        return Draft(category, given.round, {})
    known = {c.id for c in criteria_for(category)}
    ratings = {r.criterion: r.rating for r in answer.ratings if r.criterion in known}
    kept: list[Finding] = []
    rejected: list[str] = []
    for f in answer.findings:
        evidence = locate(f.path, f.quote, repo)
        if evidence is None or f.criterion not in known:
            rejected.append(f"{f.path}: {f.quote[:200]}")
        else:
            kept.append(Finding(category, f.criterion, f.kind, f.title, f.detail, evidence))
    return Draft(category, given.round, ratings, tuple(kept), tuple(rejected))


def needs_retry(draft: Draft, repo: RepoSnapshot) -> bool:
    wanted = {c.id for c in criteria_for(draft.category) if has_material(c, repo)}
    if not wanted or draft.round >= MAX_ROUNDS:
        return False
    total = len(draft.findings) + len(draft.rejected)
    share = len(draft.findings) / total if total else 0
    return (
        share < KEEP_SHARE
        or bool(unsupported(wanted, draft.findings))
        or bool(wanted - set(draft.ratings))
    )


def final_ratings(drafts: dict[Category, Draft], repo: RepoSnapshot) -> dict[str, int | None]:
    """0 without material, None when a rating has no confirmed evidence."""
    ratings: dict[str, int | None] = {}
    for category in Category:
        draft = drafts[category]
        bare = unsupported((c.id for c in criteria_for(category)), draft.findings)
        for c in criteria_for(category):
            if not has_material(c, repo):
                ratings[c.id] = 0
            else:
                ratings[c.id] = None if c.id in bare else draft.ratings.get(c.id)
    return ratings


def _items(checks: list[CheckResult], findings: list[Finding]) -> list[dict]:
    """Everything the summary may be based on, with ids it can refer to."""
    items = [
        {"id": c.id, "area": c.category, "kind": "problem" if c.score < 3 else "strength",
         "text": c.summary}
        for c in checks if c.score is not None
    ]  # fmt: skip
    for number, f in enumerate(findings, 1):
        items.append(
            {"id": f"finding-{number}", "area": f.category, "kind": f.kind,
             "text": f"{f.title}. {f.detail}", "path": f.evidence.path, "quote": f.evidence.quote}
        )  # fmt: skip
    return items


def build_graph(tools: Tools):
    def fetch_repo(_: State) -> State:
        snapshot = tools.fetch()
        tools.progress(progress.READ)
        return {"snapshot": snapshot}

    def index(state: State) -> State:
        files = redact(state["snapshot"]).files
        tools.retriever.index(
            tools.run_id, [chunk for p, text in files.items() for chunk in chunk_file(p, text)]
        )
        tools.progress(progress.INDEXED)
        return {}

    def static_checks(state: State) -> State:
        """The last node that sees the original text: the secrets check needs it."""
        raw = state["snapshot"]
        checks = run_checks(raw)
        tools.progress(progress.CHECKED)
        return {"checks": checks, "snapshot": redact(raw)}

    def start_assessing(state: State) -> list[Send]:
        return [
            Send("assess", AssessInput(snapshot=state["snapshot"], checks=state["checks"],
                                       category=c, round=1, rejected=()))
            for c in Category
        ]  # fmt: skip

    def assess(task: AssessInput) -> State:
        category, repo = task["category"], task["snapshot"]
        criteria = [c for c in criteria_for(category) if has_material(c, repo)]
        if not criteria:
            tools.progress(category.value)
            return {"answers": {category: Answer(task["round"], None)}}
        prompt = prompts.assess_prompt(
            criteria,
            [c for c in task["checks"] if c.category is category],
            tools.retriever.guides(" ".join(c.question for c in criteria)),
            tools.retriever.search(tools.run_id, prompts.queries(category, repo)),
            repo.commits[:30] if category is Category.CHANGE_HISTORY else (),
            repo.releases[:10] if category is Category.CHANGE_HISTORY else (),
            list(task["rejected"]),
        )
        answer, used = _ask(tools, f"assess:{category}", prompts.ASSESS, prompt, prompts.Assessment)
        tools.progress(category.value)
        return {"answers": {category: Answer(task["round"], answer)}, "usage": used}

    def verify(state: State) -> State:
        repo = state["snapshot"]
        return {"drafts": {c: confirm(c, a, repo) for c, a in state["answers"].items()}}

    def after_verify(state: State) -> list[Send] | str:
        again = [d for d in state["drafts"].values() if needs_retry(d, state["snapshot"])]
        return [
            Send("assess", AssessInput(snapshot=state["snapshot"], checks=state["checks"],
                                       category=d.category, round=d.round + 1,
                                       rejected=d.rejected))
            for d in again
        ] or "synthesize"  # fmt: skip

    def synthesize(state: State) -> State:
        repo, checks, drafts = state["snapshot"], state["checks"], state["drafts"]
        findings = [f for c in Category for f in drafts[c].findings]
        ratings = final_ratings(drafts, repo)
        scores = {c: scoring.category_score(c, checks, ratings) for c in Category}
        items = _items(checks, findings)
        answer, used = _ask(
            tools, "synthesize", prompts.SYNTHESIZE, prompts.synthesis_prompt(items),
            prompts.Synthesis,
        )  # fmt: skip
        problems = {i["id"] for i in items if i["kind"] == "problem"}
        fixes = [
            report.Fix(f.title, f.why, f.how, refs)
            for f in answer.fixes
            if (refs := tuple(r for r in f.refs if r in problems))
        ]
        review = report.Review(
            scoring.total_score(scores), scores, ratings, checks, findings, answer.summary, fixes
        )
        return {"review": review, "markdown": report.build(repo, review), "usage": used}

    def save(state: State) -> State:
        tools.save(state["snapshot"], state["review"], state["markdown"], state["usage"])
        return {}

    def traced(node: Callable) -> Callable:
        def run(state):
            with tools.trace.node(node.__name__):
                return node(state)

        return run

    graph = StateGraph(State)
    for node in (fetch_repo, index, static_checks, assess, verify, synthesize, save):
        graph.add_node(node.__name__, traced(node))
    graph.add_edge(START, "fetch_repo")
    graph.add_edge("fetch_repo", "index")
    graph.add_edge("index", "static_checks")
    graph.add_conditional_edges("static_checks", start_assessing, ["assess"])
    graph.add_edge("assess", "verify")
    graph.add_conditional_edges("verify", after_verify, ["assess", "synthesize"])
    graph.add_edge("synthesize", "save")
    graph.add_edge("save", END)
    return graph.compile()
