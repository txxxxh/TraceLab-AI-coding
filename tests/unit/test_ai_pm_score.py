def test_ai_product_manager_reserves_half_of_score_for_human_review(isolated_app):
    events = [
        {"id": 1, "type": "tests_ran", "detail": {"total": 10}},
        {"id": 2, "type": "code_edited", "detail": {}},
        {"id": 3, "type": "agent_prompt", "detail": {"mode": "live"}},
        {"id": 4, "type": "agent_reply", "detail": {"mode": "live"}},
        {"id": 5, "type": "tests_ran", "detail": {"total": 10}},
    ]
    score = isolated_app.score_session(events, {"passed": 8, "total": 10},
                          "this note explains the product decision and evidence", {"role": "AI 产品经理"})
    assert score["result"] == 24
    assert score["process"] == 15
    assert score["agent"] == 5
    assert score["auto_subtotal"] == 44
    assert score["max_auto"] == 50
    assert score["category_max"]["quality"] == 50
    assert score["quality_label"] == "产品判断与方案质量"
