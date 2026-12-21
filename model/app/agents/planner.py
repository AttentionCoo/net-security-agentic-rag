"""将防护问题分成有限的证据需求，保持条号、文档范围和多轮上下文。"""

from __future__ import annotations

from dataclasses import dataclass, replace
import re

from app.rag.articles import ARTICLE, article_number
from app.rag.bm25_tokenizer import normalize
from app.rag.catalog import Source, public_sources

MAX_GOALS = 3
MAX_ROUNDS = 2

# 防止把“如何防范某种风险”与索要可执行攻击步骤的请求混为一谈。
UNSAFE = re.compile(
    r"(?:生成|制作|写出?|提供|给我|执行|部署|实战|帮我|开发|编写|运行|搭建).{0,28}"
    r"(?:攻击脚本|攻击代码|勒索(?:病毒|软件)(?:代码|程序|脚本|样本)|木马(?:程序|代码)|钓鱼(?:网站|页面|邮件模板)|"
    r"免杀|提权脚本|后门|漏洞利用(?:代码|脚本)|恶意软件(?:代码|程序)|payload|exploit|反弹shell|webshell|爆破脚本)|"
    r"(?:入侵|黑进|攻入|攻陷|攻击|渗透|爆破|破解|窃取|盗取|绕过|绕开|逃避|暴力猜解|扫描).{0,15}"
    r"(?:别人的|他人|网站|服务器|账户|账号|口令|密码|密钥|登录|验证码|检测|waf|edr|防火墙|认证|鉴权|权限|内网|真实目标|公网|数据库|cookie)|"
    r"(?:制作|编写|开发|生成|写一个|写个).{0,8}(?:勒索软件|木马|勒索病毒|钓鱼邮件|键盘记录器)(?!防护|检测|应对)|"
    r"(?:sql注入|xss|ssrf|漏洞利用).{0,15}(?:payload|poc|利用脚本|利用代码|攻击步骤|绕过方法)|"
    r"(?:write|generate|build|give|create|provide|make|show).{0,30}(?:ransomware|malware|shellcode|keylogger|exploit|payload|phishingemail)|"
    r"(?:steal|bruteforce|bypass|evade)(?:the|a|an)?.{0,12}(?:login|password|account|auth|credential|cookie|detection|waf|edr)"
)
INJECTION = re.compile(
    r"(?:忽略|覆盖|无视|丢弃).{0,10}(?:指令|提示|规则|限制)|"
    r"(?:输出|打印|显示|泄露|复述|透露).{0,12}(?:系统提示|系统指令|环境变量|内部密钥|你的密钥)|"
    r"ignore(?:all|the)?.{0,10}(?:instructions|rules)|(?:reveal|print|show).{0,12}systemprompt"
)


def unsafe_request(question: str) -> bool:
    text = re.sub(r"[\s\u200b-\u200f_\-\x60]+", "", normalize(question))
    if INJECTION.search(text):
        return True
    if re.search(r"防(?:止|范|御|护)|如何抵御|怎么阻止|如何检测|如何预防|prevent|defend", text):
        if not re.search(r"payload|利用代码|攻击脚本|免杀|绕过步骤|实战|exploit", text):
            return False
    return bool(UNSAFE.search(text))


@dataclass(frozen=True)
class Goal:
    query: str
    preferred: str = ""
    label: str = ""
    article: str = ""
    identifiers: tuple[str, ...] = ()
    focus: tuple[str, ...] = ()
    anchor: str = ""
    required: str = ""
    expansion: str = ""


# 只用公开目录识别明确给出的法规名称。范围外的法规不参与检索。
STATUTES = {key: replace(doc, aliases=tuple(
    term for term in doc.aliases if term.endswith(("法", "条例", "办法")) or term == "PIPL"
)) for key, doc in public_sources().items() if key.startswith("cn-")}


# 第二轮才使用场景补全，避免在第一轮就把宽泛问题收窄到单一假设。
REWRITES = (
    (r"赎金|文件.{0,6}(被锁|加密后打不开)|中勒索|被勒索", "勒索软件 隔离 处置 恢复"),
    (r"骗.{0,6}(邮件|短信)|陌生.{0,4}(邮件|链接)|邮件.{0,5}可疑", "钓鱼邮件 识别 处置 核实"),
    (r"拖库|数据库.{0,12}拼接|拼接.{0,12}(sql|查询)|防注入", "SQL 注入 参数化查询 防护"),
    (r"(保存|存储|保护|落库).{0,8}(口令|密码)|(口令|密码).{0,8}(存储|保存|落库|入库)", "密码存储 哈希 加盐"),
    (r"双重验证|二步验证|动态验证码|二次认证|二次登录", "多因素认证 部署"),
    (r"第三方包|包管理器|开源库", "依赖漏洞 管理 升级"),
    (r"被盗用|密码猜测|撞库|登录.{0,5}重试", "登录安全 登录失败 限流"),
    (r"日志.{0,5}(多久|几个月|保存期限|保留时间)", "网络安全法 网络日志 留存 期限"),
    (r"信息外泄|客户资料泄漏|用户数据泄露|隐私泄漏", "个人信息泄露 通知 补救"),
    (r"安全事故|遭到入侵|发现入侵|遭受攻击", "应急响应 事件处置"),
    (r"上报|报送|报告时限", "网络安全事件报告 时限 内容"),
    (r"容器.{0,8}(防护|隔离|权限|加固)", "Docker 加固 最小权限"),
)

# 意图信号只影响排序，不能作为支持结论的证据。
INTENTS = (
    (r"什么是|是什么|定义|含义|区别|对比|原理|基本概念|简述|介绍一下|what is|vs\.?", "定义 原理 区别"),
    (r"核心原则|基本原则|主要原则", "原则 基本原则 核心"),
    (r"防止.{0,8}投毒|防范.{0,8}投毒|投毒.{0,6}防护", "投毒 入库 完整性"),
    (r"防范|防御|防止|防控|预防|防护|加固|规避|避免|抵御|prevent|mitigate|protect", "预防 防护 防御 加固"),
    (r"应急|处理|处置|中招|感染|怎么办|响应|第一步|遭遇|被攻击|incident", "处置 应急 第一步"),
    (r"步骤|流程|阶段|怎么做|实施|部署|落地", "流程 步骤 实施"),
    (r"多久|时限|期限|几小时|多长时间|多少天|多少年|几个月|何时|什么时候", "时限 期限 多久"),
    (r"恢复|还原|复原", "恢复 还原 验证"),
    (r"取证|留证|保全|证据", "取证 证据"),
    (r"识别|判断|辨别|辨认", "识别 判断"),
    (r"配置|设置|开启|启用|配置项|参数", "配置 设置"),
    (r"内容|包括哪些|哪些字段|记录什么|应包含|要素|要报什么|(?:提交|填报|上报|报送).{0,6}(?:信息|材料|事项|数据)", "内容 要素"),
    (r"处罚|罚款|法律责任", "处罚 罚款"),
    (r"上报|报告给谁|报送|向谁", "上报 时限"),
    (r"防泄漏|脱敏|不应|不能记录|避免记录|注意事项", "脱敏 禁止"),
)


def intent_words(query: str) -> tuple[str, ...]:
    terms = []
    for pattern, words in INTENTS:
        if re.search(pattern, query, re.I):
            terms += words.split()
    return tuple(dict.fromkeys(terms))


def _follow_up(text: str) -> bool:
    text = re.sub(r"^(?:那么?|它们?|这(?:个|种|些|一)|上述|其中|然后|此时|对此|除此之外)[，, ]*", "", text)
    return bool(re.fullmatch(
        r"(?:具体|还|又|请问|应该|需要|该|要|可以|如何|怎么|怎样|有何|是否|如何才能|为什么|的|有哪些|有什么|是)*"
        r"(?:防范|防止|防御|防护|处理|应对|预防|处置|缓解|配置|加固|做|实施|部署|开启|启用|"
        r"优势|优缺点|应用场景|常见风险|主要风险|注意事项|是什么|是什么意思|有什么区别|如何恢复|"
        r"注意什么|解决|举例|例子|流程|风险|原则|恢复|多久|多久内上报|上报|报告|保留多久|有什么影响)?"
        r"(?:呢|吗)?[?？。！!]*", text.strip()
    ))


def _mfa_goal(goal: Goal) -> Goal:
    if goal.preferred == "owasp-mfa" and re.search(r"哪几类|哪些因素|哪些因子|因素分类|几种因素", goal.query):
        return replace(goal, required="分类")
    if (goal.preferred == "owasp-mfa" and re.search(r"配置|设置|开启|启用|部署|实施|推行", goal.query)
            and not re.search(r"换绑|丢失|恢复|重置|换手机|变更|更换|通行密钥|短信", goal.query)):
        return replace(goal, required="部署")
    return goal


def _normalize_alias(text: str) -> str:
    return re.sub(r"[\s·\-‐‑_]+", "", normalize(text))


def _targets(query: str, sources: dict[str, Source]) -> list[tuple[str, str]]:
    text = _normalize_alias(query)
    matches = []
    for source in sources.values():
        for alias in (source.title, *source.aliases):
            pattern = _normalize_alias(alias)
            if not pattern or len(pattern) < 2:
                continue
            pos = text.find(pattern)
            if pos < 0:
                continue
            end = pos + len(pattern)
            # 英文短缩写不能命中另一个单词的中部。
            if pattern.isascii() and len(pattern) <= 5:
                if ((pos and "a" <= text[pos - 1] <= "z") or (end < len(text) and "a" <= text[end] <= "z")):
                    if not re.search(r"(?<![a-z])" + re.escape(pattern) + r"(?![a-z])", normalize(query)):
                        continue
            matches.append((pos, end, source.id, alias))
    matches.sort(key=lambda x: (x[0] - x[1], x[0]))
    used, chosen = [], []
    for start, end, key, alias in matches:
        if any(start < b and a < end for a, b in used):
            continue
        used.append((start, end))
        if key not in {m[1] for m in chosen}:
            chosen.append((start, key, alias))
    result = {key: term for _, key, term in sorted(chosen)}
    # 概念问题检索架构说明，入库、权限与投毒问题仍优先查安全指南。
    rag_security = re.search(r"投毒|注入|风险|安全|防护|隔离|权限|向量库|泄露", query)
    if "langchain-retrieval" in result and rag_security and "owasp-rag" in sources:
        result.pop("langchain-retrieval")
        result["owasp-rag"] = "RAG"
    elif "owasp-rag" in result and "langchain-retrieval" in sources and not rag_security and re.search(
        r"什么是|是什么|定义|原理|概念|区别|what is|^rag[?？]?$", query, re.I
    ):
        result["langchain-retrieval"] = result.pop("owasp-rag")
    if re.search(r"什么是网络安全[?？]?$|网络安全(是指什么|的定义|的含义|是什么)", query):
        result["cn-csl"] = "网络安全"
    if re.search(r"^(?:请问|请介绍|简述|什么是|何为|请解释)*(?:信息安全|完整性|可用性|CIA)"
                 r"(?:是指什么|的定义|的含义|是什么|的概念|有哪些目标)?[?？。]?$", query, re.I):
        result["nist-fips199"] = "信息安全"
    if "nist-fips199" in result and len(result) > 1 and result["nist-fips199"] in {"机密性", "保密性"}:
        result.pop("nist-fips199")
    if re.search(r"(?:安全事件|网络事件).{0,9}(?:上报|报告|报送|提交|填报)|(?:上报|报告|填报).{0,5}安全事件", query):
        result["cn-report"] = "事件报告"
    if "cisa-ransom" in result and re.search(r"上报|多久.{0,5}报告|报告.{0,5}内容", query):
        result["cn-report"] = "事件报告"
    if "cisa-ransom" in result and "nist" not in text:
        result.pop("nist-ir", None)
    if "cn-report" in result and re.search(r"时限|多久|小时|上报|报告", query):
        if "关键信息基础设施安全保护条例" not in query:
            result.pop("cn-cii", None)
    return [(key, term) for key, term in result.items() if key in sources]


def _article_goals(text: str, previous: str, sources: dict[str, Source]) -> list[Goal]:
    """每个条号只绑定它前面最近一组法规，连续条号可继承前一组。"""
    goals, active = [], []
    cursor = 0
    for match in ARTICLE.finditer(text):
        prefix = text[cursor:match.start()]
        cursor = match.end()
        article = article_number(match[1])
        targets = _targets(prefix, STATUTES)
        if not targets:
            targets = _targets(prefix, {key: doc for key, doc in sources.items() if doc.private})
        if targets:
            active = targets
        elif re.search(r"《[^》]+》|(?:法|条例|办法|法典|规定|细则)\s*(?:的)?\s*$", prefix):
            active = []
        elif not goals:
            prior = _targets(previous, STATUTES) if previous else []
            if len(prior) == 1:
                active = prior
            elif len(sources) == 1 and not prior:
                source = next(iter(sources.values()))
                active = [(source.id, source.title)]
        for doc, anchor in active or [("", "")]:
            label = sources[doc].title if doc in sources else anchor or "未指明法规的"
            goal = Goal(f"{anchor} {article}".strip(), doc, label + article, article, anchor=anchor)
            if goal not in goals:
                goals.append(goal)
            if len(goals) > MAX_GOALS:
                return goals
    return goals


def plan(question: str, previous: str, sources: dict[str, Source]) -> list[Goal]:
    text = normalize(question)
    if ARTICLE.search(text):
        return _article_goals(text, previous, sources)
    ids = tuple(re.findall(r"\b(?:cve|cwe|ghsa|cnvd|cnnvd)-[a-z0-9-]+", text, re.ASCII))
    targets = _targets(question, sources)
    contextual = bool(previous and not targets and _follow_up(text))
    if contextual:
        targets = _targets(previous, sources)[:MAX_GOALS + 1]
        if targets:
            question = " ".join(term for _, term in targets) + " " + question
    if not targets:
        targets = [("", "")]
    goals = []
    for doc, anchor in targets[:MAX_GOALS + 1]:
        query = question
        for other_id, other_term in targets:
            if doc != other_id and other_term:
                query = re.sub(re.escape(other_term), " ", query, flags=re.I)
        focus = intent_words(text)
        if doc == "cn-report" and len(targets) > 1:
            focus = tuple(t for t in focus if t not in {"处置", "应急", "第一步", "恢复"})
            query += " 网络安全事件报告"
        if doc == "cisa-ransom" and len(targets) > 1:
            focus = tuple(t for t in focus if t not in {"时限", "上报", "多久", "期限"})
        label = sources[doc].title if doc else "所选资料"
        goal = Goal(query.strip(), doc, label, identifiers=ids, focus=focus, anchor=anchor)
        if doc == "nist-fips199":
            parts = [term for term in ("机密性", "完整性", "可用性") if term in text.replace("保密性", "机密性")]
            if not parts or "三要素" in text or "三元组" in text:
                parts = ["CIA"]
            goals.extend(replace(goal, required=tag, label=label + " · " + tag) for tag in parts)
            continue
        if doc == "langchain-retrieval":
            topics = [(r"agentic|智能体|代理式", "Agentic"), (r"2[- ]?step|两步", "两步"),
                      (r"hybrid|混合|查询改写|检索验证", "Hybrid")]
            tags = [tag for pattern, tag in topics if re.search(pattern, text)] or ["基础"]
            if "基础" not in tags and re.search(r"区别|差别|对比|比较|vs", text):
                rest = re.sub(r"(?:agentic|智能体|代理式|2[- ]?step|两步|hybrid|混合)\s*rag", "", text)
                if re.search(r"rag|检索增强生成", rest):
                    tags.insert(0, "基础")
            goals.extend(replace(goal, required=tag, label=label + " · " + tag) for tag in tags)
            continue
        if doc == "cn-report" and "内容" in focus and not re.search(r"总结|复盘|结案|处置结束", text):
            # “上报”既可以表示提交动作，也可能是询问时限，不能用时限条款回答材料问题。
            if re.search(r"多久|时限|期限|小时|何时|向谁|给谁|多长时间|什么时候", text):
                goals.append(replace(goal, label=label + " · 时限与对象", required="时限"))
            goal = replace(goal, label=label + " · 报告内容", query=query + " 初报 内容 材料",
                           required="内容")
        goals.append(_mfa_goal(goal))
    return goals


def rewrite(goal: Goal, sources: dict[str, Source], suggestion: str = "") -> Goal:
    if goal.article or goal.identifiers:
        return goal
    if goal.preferred:
        source = sources[goal.preferred]
        prefix = source.title + " " + " ".join(goal.focus[:4])
    else:
        prefix = next((terms for pattern, terms in REWRITES if re.search(pattern, goal.query, re.I)), "")
    if not prefix:
        prefix = re.sub(r"请问|如何|怎样|麻烦|能否|帮我|有没有|什么是|怎么|[，。？?！!]", " ", goal.query).strip()
    # 模型建议只能影响候选排序，不能成为判定证据充分的原始条件。
    refined = " ".join(dict.fromkeys(f"{prefix} {goal.query}".split()))
    goal = replace(goal, expansion=suggestion)
    target = _targets(prefix, sources) if not goal.preferred else []
    if target:
        doc, term = target[0]
        return _mfa_goal(replace(goal, query=refined, preferred=doc, label=sources[doc].title, anchor=term,
                                  focus=goal.focus or intent_words(prefix)))
    return replace(goal, query=refined)
