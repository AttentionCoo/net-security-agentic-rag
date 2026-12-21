"""检查召回证据是否覆盖问题。区分命中主题、命中具体要求及证据缺失。"""

from __future__ import annotations

import re

from app.agents.planner import Goal, REWRITES
from app.rag.bm25_tokenizer import important, normalize
from app.rag.retrievers import Hit

SPECIFICS = re.compile(
    r"核实|单独同意|保存期限|多久|时限|时间限制|几个月|多少年|多少天|多少小时|赔偿|罚款|处罚|罚金|"
    r"金额|收费|费用|价格|成本|条文|法条|内存|参数值|参数配置|电话号码|报告热线|受理电话|"
    r"公司名称|开源地址|下载地址|官方下载|发布日期|生效日期|施行日期|有效期|"
    r"第[0-9一二三四五六七八九十]+款|归档|联系人"
)
DEFINITION = {"定义", "原理", "概念", "区别"}
PREVENTION = {"预防", "防护", "防御", "加固"}
RESPONSE = {"应急", "处置", "第一步"}
TIMING = {"时限", "期限", "多久"}


def _specifics_supported(goal: Goal, hit: Hit) -> bool:
    if goal.article:
        return True
    query = normalize(goal.query)
    text = normalize(f"{hit.passage.keywords} {hit.passage.text} {hit.passage.excerpt}")
    if re.search(r"价格|收费|多少钱|年费|售价|费用", query) and not re.search(r"价格|收费|费用|元/月", text):
        return False
    if re.search(r"处罚|罚款|罚金|赔偿", query) and not re.search(r"处罚|罚款|罚金|赔偿|责任", text):
        return False
    if re.search(r"多久|时限|几小时|几个月|多少天|多少年|留存期限|保存期限", query):
        if not re.search(r"时限|期限|小时|分钟|周岁|个月|[0-9一二三四五六七八九十]\s*[年月日天]|超时|及时|立即", text):
            return False
    if re.search(r"联系人|电话号码|下载地址|开源地址|生效日期|发布日期", query) and not re.search(
        r"联系方式|联系渠道|联系人|热线|电话|下载地址|开源地址|施行|发布于", text
    ):
        return False
    return True


def _adjusted_score(hit: Hit, goal: Goal) -> float:
    keywords = set(hit.passage.keywords.split())
    focus = set(goal.focus)
    score = hit.score
    if hit.source.id == goal.preferred:
        score += 0.07
    if focus and keywords:
        if focus & keywords:
            score += 0.19
        if "投毒" in focus and "概念" not in keywords and "投毒" in keywords:
            score += 0.18
        if keywords & DEFINITION and not focus & DEFINITION and focus & (PREVENTION | RESPONSE):
            score -= 0.25
        if focus & RESPONSE and keywords & PREVENTION and not focus & PREVENTION:
            score -= 0.20
        if focus & PREVENTION and keywords & RESPONSE and not focus & RESPONSE:
            score -= 0.17
        if focus & TIMING and keywords & TIMING:
            score += 0.2
    if "第一步" in keywords and focus & RESPONSE:
        score += 0.14
    if "定义" in keywords and "定义" in focus:
        score += 0.18
    if hit.source.id.startswith("cn-") and not keywords and not goal.article:
        score -= 0.08
    return score


def _supported(goal: Goal, hit: Hit, hybrid: bool, second_pass: bool) -> bool:
    if goal.required and goal.required not in hit.passage.keywords.split():
        return False
    if goal.article or goal.identifiers:
        return True
    if not _specifics_supported(goal, hit):
        return False
    if goal.preferred == hit.source.id:
        if (SPECIFICS.search(goal.query) and not hit.keyword_hits and hit.similarity < 0.56
                and len(hit.matches) < 2):
            return False
        return bool(hit.matches or hit.similarity >= 0.48 or goal.focus and hit.passage.keywords)
    matches = len(hit.matches)
    coverage = matches / max(len(important(goal.query)), 1)
    if hit.source.private:
        return bool(matches and (coverage >= 0.27 or hit.similarity >= 0.56 or matches >= 3))
    if not second_pass and any(re.search(pattern, goal.query, re.I) for pattern, _ in REWRITES):
        return False
    if not hybrid:
        return matches >= 2 and coverage >= 0.42
    return (matches >= 2 and coverage >= 0.3 and hit.similarity >= 0.47
            or hit.similarity >= 0.66 and matches >= 1
            or matches >= 1 and coverage >= 0.67 and hit.similarity >= 0.53)


def select(goal: Goal, hits: list[Hit], *, hybrid: bool, second_pass: bool,
           goal_count: int) -> list[Hit]:
    if goal.article and not goal.preferred and len({h.source.id for h in hits}) > 1:
        # 不知道是哪部法律时，同一条号之间不能互相替代。
        return []
    candidates = [h for h in hits if _supported(goal, h, hybrid, second_pass)]
    if not candidates:
        return []
    ranked = sorted(candidates, key=lambda h: _adjusted_score(h, goal), reverse=True)
    first = ranked[0]
    if goal.article or goal.identifiers:
        return [first]
    if first.source.private:
        return [h for h in ranked if h.source.private and h.score >= first.score - 0.075][:2]
    focus = set(goal.focus)
    if first.source.id.startswith("cn-") and not re.search(r"敏感个人信息.*(处理|要求|注意)|处理敏感个人信息", goal.query):
        return [first]
    if SPECIFICS.search(goal.query) or "第一步" in goal.query:
        return [first]
    if focus & DEFINITION and not focus & (PREVENTION | RESPONSE) and "定义" in first.passage.keywords:
        return [first]
    # 同主题证据按意图重排，限制重复和低相关补充，复合问题优先保障每个主题的名额。
    cap = 3 if goal_count == 1 else 2
    margin = 0.36 if focus else 0.17
    if first.source.id == "nist-csf" and re.search("职能|功能|六大", goal.query):
        ranked = [h for h in ranked if "六大职能" in h.passage.keywords]
        return sorted(ranked, key=lambda h: h.passage.location)[:2] or [first]
    if first.source.id == "cisa-ransom" and focus & RESPONSE and "第一步" in first.passage.keywords:
        if not focus & PREVENTION:
            follow = ("取证", "恢复") if "关机" not in goal.query else ("关机", "取证")
            best = [next((h for h in ranked if word in h.passage.keywords), None) for word in follow]
            return list(dict.fromkeys([first] + [h for h in best if h]))[:cap]
    selected = [first]
    for candidate in ranked[1:]:
        if candidate.source.id != first.source.id or len(selected) >= cap:
            continue
        if _adjusted_score(candidate, goal) < _adjusted_score(first, goal) - margin:
            continue
        if first.keyword_hits and not candidate.keyword_hits and not set(candidate.passage.keywords.split()) & focus:
            continue
        if not goal.preferred and candidate.score < first.score - 0.06:
            continue
        selected.append(candidate)
    # 同一指南内遵循章节顺序，先说明主措施，再说明补充性措施。
    if first.source.id.startswith("owasp-") and focus & PREVENTION:
        selected.sort(key=lambda h: "加固" in h.passage.keywords)
    return selected
