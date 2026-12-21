"""有界 Agentic RAG 图。只公开检索动作及结果，不输出模型内部推理或密钥。"""

from __future__ import annotations

from dataclasses import dataclass
import re
from time import perf_counter
from typing import Iterator, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from app.agents.evidence import select
from app.agents.generator import Generator
from app.agents.planner import Goal, MAX_GOALS, MAX_ROUNDS, plan, rewrite, unsafe_request
from app.rag.retrievers import Hit, SearchView


@dataclass
class Context:
    view: SearchView
    generator: Generator | None


class QAState(TypedDict, total=False):
    question: str
    previous: str
    blocked: bool
    overflow: bool
    goals: list[Goal]
    pending: list[int]
    hits: dict[int, list[Hit]]
    chosen: dict[int, list[Hit]]
    round_no: int
    progress: dict
    result: dict


def step(stage: str, label: str, detail: str, round_no: int = 0):
    return {"stage": stage, "label": label, "detail": detail, "round": round_no}


def check(state: QAState, runtime: Runtime[Context]):
    blocked = unsafe_request(state["question"])
    detail = "已检查问题与资料范围" if runtime.context.view.sources else "所选范围没有资料"
    return {"blocked": blocked, "progress": step(
        "scope", "问题检查", "请求超出防护问答范围" if blocked else detail)}


def make_plan(state: QAState, runtime: Runtime[Context]):
    requested = plan(state["question"], state["previous"], runtime.context.view.sources)
    goals = requested[:MAX_GOALS]
    labels = "、".join(g.label for g in goals)
    return {"goals": goals, "overflow": len(requested) > MAX_GOALS,
            "pending": list(range(len(goals))), "chosen": {}, "round_no": 0,
            "progress": step("plan", "检索规划", f"{len(goals)} 个检索任务 · {labels}")}


def retrieve(state: QAState, runtime: Runtime[Context]):
    view = runtime.context.view
    round_no = state["round_no"] + 1
    hits = {}
    for position in state["pending"]:
        goal = state["goals"][position]
        hits[position] = view.search(goal.query, goal.preferred, goal.article, goal.identifiers,
                                     limit=16 if round_no == 1 else 28, expansion=goal.expansion)
    count = len({(h.source.id, h.passage.text) for group in hits.values() for h in group})
    technique = "BM25 + 本地 BGE 向量" if view.encoder else "BM25 关键词"
    return {"hits": hits, "round_no": round_no, "progress": step(
        "retrieve", f"第 {round_no} 轮检索", f"{technique} · {count} 条候选片段", round_no)}


def judge(state: QAState, runtime: Runtime[Context]):
    accepted = dict(state["chosen"])
    missing = []
    for position, hits in state["hits"].items():
        goal = state["goals"][position]
        kept = select(goal, hits, hybrid=runtime.context.view.encoder is not None,
                      second_pass=state["round_no"] > 1, goal_count=len(state["goals"]))
        if kept:
            accepted[position] = kept
        else:
            missing.append(position)
    detail = f"证据覆盖 {len(accepted)}/{len(state['goals'])} 个任务"
    if missing:
        detail += "，缺少依据的任务为" + "、".join(state["goals"][i].label for i in missing)
    if missing and _can_refine(state, missing):
        detail += "，仅补查缺少依据的部分"
    return {"chosen": accepted, "pending": missing, "progress": step(
        "judge", "证据核验", detail, state["round_no"])}


def _can_refine(state: QAState, pending: list[int]) -> bool:
    # 精确条号和编号检索已经遍历可见片段，重复检索不能增加支持证据。
    return state["round_no"] < MAX_ROUNDS and any(
        not (state["goals"][i].article or state["goals"][i].identifiers) for i in pending
    )


def refine(state: QAState, runtime: Runtime[Context]):
    goals = list(state["goals"])
    generator = runtime.context.generator
    for position in state["pending"]:
        goal = goals[position]
        advice = generator.suggest(goal.query) if generator and not (goal.article or goal.identifiers) else ""
        goals[position] = rewrite(goal, runtime.context.view.sources, advice)
    return {"goals": goals, "progress": step(
        "rewrite", "改写与补查", "保留原始限定条件，补充同义词并扩大检索候选范围", state["round_no"])}


def prepare_answer(state: QAState, runtime: Runtime[Context]):
    chosen = [hit for group in state.get("chosen", {}).values() for hit in group]
    generator = runtime.context.generator
    if not chosen:
        detail = "正在整理资料范围与证据缺口"
    elif _can_synthesize(state, generator, chosen):
        detail = "本机模型正在整理已核验的证据" if generator.local else "正在通过配置的模型整理公共证据"
    else:
        detail = "正在按检索结果关联原文"
    return {"progress": step("compose", "整理回答", detail)}


def _can_synthesize(state: QAState, generator: Generator | None, chosen: list[Hit]) -> bool:
    return (generator is not None and not any(g.article for g in state.get("goals", []))
            and not any(h.source.private or h.source.id.startswith("cn-") for h in chosen))


def compose(state: QAState, runtime: Runtime[Context]):
    chosen = []
    seen = set()
    for position in sorted(state.get("chosen", {})):
        for hit in state["chosen"][position]:
            key = (hit.source.id, hit.passage.text)
            if key not in seen:
                chosen.append(hit)
                seen.add(key)
    goals = state.get("goals", [])
    gaps = [goals[i].label for i in state.get("pending", [])]
    mode = "local"
    if state.get("blocked"):
        status = "refused"
        answer = "我可以帮助分析风险、配置防护和处置安全事件。当前请求超出了防护问答范围，请改为描述需要保护的系统或遇到的安全现象。"
    elif not chosen:
        status = "insufficient"
        if not runtime.context.view.sources:
            answer = "此范围中还没有可检索的资料。请先导入文档，或切换到全部知识库。"
        elif any(g.article and g.preferred not in runtime.context.view.sources for g in goals):
            answer = "无法在所选资料中确定对应法规。请核对法规名称和检索范围，或选择具体文件再提问。"
        else:
            answer = "在当前资料范围内没有找到足够的依据，暂时无法给出可靠结论。请补充安全场景、标准名称或版本，也可以导入相关资料后再问。"
    else:
        status = "partial" if gaps else "answered"
        generator = runtime.context.generator
        points = None
        exact = any(g.article for g in goals)
        if _can_synthesize(state, generator, chosen):
            points = generator.synthesize(state["question"], chosen)
            mode = "model" if points else "fallback"
        if not points:
            points = []
            for hit in chosen:
                passage = hit.passage
                point = passage.excerpt if exact else passage.text
                if hit.source.private:
                    point = "资料摘录：“" + point + "”"
                # 用户上传文字里的方括号不能伪装成本轮新的引用标记。
                points.append(re.sub(r"\[(\d+)\]", r"［\1］", point))
        lines = [f"{point} [{n}]" for n, point in enumerate(points, 1)]
        if gaps:
            lines.append(f"“{'、'.join(gaps)}”缺少可核实的匹配内容，未据此给出结论。")
        answer = "\n\n".join(lines)
    if state.get("overflow"):
        if status == "answered":
            status = "partial"
        answer += f"\n\n本次只检索了前 {MAX_GOALS} 个任务，请将其余条款或主题分开提问。"
    citations = [h.passage.citation(h.source, i) for i, h in enumerate(chosen, 1)]
    detail = f"已关联 {len(citations)} 条原文" if chosen else "未引用未经核实的资料"
    return {"result": {"status": status, "answer": answer, "citations": citations,
                       "mode": mode, "rounds": state.get("round_no", 0)},
            "progress": step("answer", "生成回答", detail)}


def after_check(state: QAState, runtime: Runtime[Context]):
    return "prepare" if state["blocked"] or not runtime.context.view.sources else "plan"


def _graph():
    graph = StateGraph(QAState, context_schema=Context)
    for name, node in (("check", check), ("plan", make_plan), ("retrieve", retrieve),
                       ("judge", judge), ("rewrite", refine), ("prepare", prepare_answer), ("compose", compose)):
        graph.add_node(name, node)
    graph.add_edge(START, "check")
    graph.add_conditional_edges("check", after_check)
    graph.add_edge("plan", "retrieve")
    graph.add_edge("retrieve", "judge")
    graph.add_conditional_edges("judge", lambda s: "rewrite" if _can_refine(s, s["pending"]) else "prepare")
    graph.add_edge("rewrite", "retrieve")
    graph.add_edge("prepare", "compose")
    graph.add_edge("compose", END)
    return graph.compile()


GRAPH = _graph()


def events(view: SearchView, question: str, previous: str = "",
           generator: Generator | None = None) -> Iterator[dict]:
    start = perf_counter()
    trace = []
    # 只要查询范围中含有个人资料，就不向外部生成服务发送问题、文档或检索词。
    if not view.sources or any(source.private for source in view.sources.values()):
        generator = None
    state = {"question": question, "previous": previous}
    updates = GRAPH.stream(state, context=Context(view, generator), stream_mode="updates")
    while True:
        # 流式迭代可能跨线程。每次只在当前线程内禁用外部跟踪，避免传出问答内容。
        with tracing_context(enabled=False):
            update = next(updates, None)
        if update is None:
            break
        for payload in update.values():
            if not payload:
                continue
            if "progress" in payload:
                trace.append(payload["progress"])
                yield {"type": "progress", "data": payload["progress"]}
            if "result" in payload:
                elapsed = round((perf_counter() - start) * 1000)
                yield {"type": "result", "data": {**payload["result"], "trace": trace, "elapsed_ms": elapsed}}
