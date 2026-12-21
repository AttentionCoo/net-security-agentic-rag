"""检索、证据与引用的端到端回归。"""

import re


def ask(api, question, scope="public", previous=""):
    response = api.post("/api/ask", json={
        "question": question, "scope": scope, "previous_question": previous,
    })
    assert response.status_code == 200, response.text
    result = response.json()
    markers = re.findall(r"\[(\d+)\]", result["answer"])
    assert markers == [str(c["number"]) for c in result["citations"]]
    return result


def test_agentic_rag_definition_has_architecture_evidence(api):
    result = ask(api, "什么是 Agentic RAG？")
    assert result["status"] == "answered"
    assert "智能体" in result["answer"]
    assert result["citations"][0]["location"] == "Agentic RAG"
    assert "投毒" not in result["answer"]


def test_incident_report_evidence_distinguishes_content_from_deadline(api):
    result = ask(api, "网络安全事件需要提交哪些信息？")
    assert [(c["doc_id"], c["location"]) for c in result["citations"]] == [("cn-report", "第七条")]
    assert "补报" in result["answer"]


def test_statutes_and_article_numbers_remain_paired(api):
    result = ask(api, "网络安全法第23条和个人信息保护法第13条分别是什么？")
    assert [(c["doc_id"], c["location"]) for c in result["citations"]] == [
        ("cn-csl", "第二十三条"), ("cn-pipl", "第十三条"),
    ]
    assert all(c["excerpt"] in result["answer"] for c in result["citations"])
    assert result["status"] == "answered"


def test_excess_tasks_are_explicitly_reported(api):
    result = ask(api, "网络安全法第一条、第二条、第三条、第四条")
    assert result["status"] == "partial"
    assert len(result["citations"]) == 3
    assert "分开提问" in result["answer"]


def test_article_cannot_be_substituted_from_other_laws(api):
    for question, scope in [
        ("网络安全法第23条", "cn-pipl"),
        ("《民法典》第十三条", "cn-pipl"),
        ("第八十一条是什么？", "public"),
        ("第十三条是什么？", "public"),
    ]:
        result = ask(api, question, scope)
        assert result["status"] == "insufficient", (question, scope)
        assert result["citations"] == []
    result = ask(api, "第23条和第二十七条", "cn-csl")
    assert [c["location"] for c in result["citations"]] == ["第二十三条", "第二十七条"]
    result = ask(api, "第十三条呢？", previous="个人信息保护法第六条")
    assert result["citations"][0]["doc_id"] == "cn-pipl"
    assert result["citations"][0]["location"] == "第十三条"


def test_multiple_incident_requirements_are_covered_separately(api):
    content = ask(api, "网络安全事件上报材料包括哪些？")
    assert [c["location"] for c in content["citations"]] == ["第七条"]
    both = ask(api, "网络安全事件报告时限和内容有哪些？")
    assert [c["location"] for c in both["citations"]] == ["第四条", "第七条"]
    assert both["status"] == "answered"
    assert "2/2" in next(s["detail"] for s in both["trace"] if s["stage"] == "judge")


def test_knowledge_base_risks_are_distinct_from_architectures(api):
    result = ask(api, "如何防止知识库投毒和提示注入？")
    assert {c["doc_id"] for c in result["citations"]} == {"owasp-rag", "owasp-llm"}
    result = ask(api, "Agentic RAG 如何防止投毒？")
    assert {c["doc_id"] for c in result["citations"]} == {"owasp-rag"}
    for name, location in [("RAG", "From retrieval to RAG"), ("混合 RAG", "Hybrid RAG"), ("两步 RAG", "2-step RAG")]:
        result = ask(api, f"什么是{name}？")
        assert result["citations"][0]["location"] == location


def test_new_topic_does_not_inherit_a_previous_security_topic(api):
    unrelated = ask(api, "如何种植樱桃？", previous="如何防止 SQL 注入？")
    assert unrelated["status"] == "insufficient"
    assert unrelated["citations"] == []
    follow_up = ask(api, "那应该怎么防护？", previous="什么是 SQL 注入？")
    assert follow_up["status"] == "answered"
    assert "参数绑定" in follow_up["answer"]
    assert ask(api, "那怎么炒白菜？", previous="什么是多因素认证？")["status"] == "insufficient"


def test_definitions_and_backup_questions_use_the_right_reference(api):
    for question in ["什么是信息安全？", "信息安全的三要素是什么？", "CIA 三元组是什么？"]:
        result = ask(api, question)
        assert [c["doc_id"] for c in result["citations"]] == ["nist-fips199"]
        assert all(term in result["answer"] for term in ["机密性", "完整性", "可用性"])
    assert "未授权" in ask(api, "什么是机密性？")["answer"]
    assert "3-2-1" in ask(api, "如何备份数据？")["answer"]
    assert "换绑" not in ask(api, "多因素认证能用哪几类因素？")["answer"]
    comparison = ask(api, "RAG 和 Agentic RAG 的区别是什么？")
    assert {c["location"] for c in comparison["citations"]} == {"From retrieval to RAG", "Agentic RAG"}


def test_mfa_setup_is_not_account_recovery(api):
    for q in ["如何配置双重验证？", "多因素认证怎么开启？"]:
        result = ask(api, q)
        assert "管理员" in result["citations"][0]["summary"]
        assert "换绑" not in result["answer"]
