def test_ai_product_manager_uses_shared_rubric(isolated_app):
    events = [
        {"id": 1, "type": "tests_ran", "detail": {"total": 10, "passed": 8}},
        {"id": 2, "type": "code_edited", "detail": {}},
        {"id": 3, "type": "agent_prompt", "detail": {"mode": "live"}},
        {"id": 4, "type": "agent_reply", "detail": {"mode": "live"}},
        {"id": 5, "type": "tests_ran", "detail": {"total": 10, "passed": 8}},
    ]
    score = isolated_app.score_session(events, dict(total=10, passed=8, visible_total=5, visible_passed=5, hidden_total=5, hidden_passed=3),
                          "this note explains the product decision and evidence", {"role": "AI 产品经理"})
    assert score["result"] == 54
    assert "process" not in score
    assert score["agent"] == 15
    assert score["auto_subtotal"] == 69
    assert score["max_auto"] == 85
    assert score["category_max"]["quality"] == 15
    assert "业务目标" in score["quality_criteria"]
