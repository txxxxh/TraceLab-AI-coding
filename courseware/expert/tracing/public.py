def test_nested_span():
    import mlflow
    with mlflow.start_span(name='outer') as outer:
        with mlflow.start_span(name='child') as child:
            assert child.parent_id == outer.span_id
            assert child.trace_id == outer.trace_id


def test_cleanup():
    import mlflow
    with mlflow.start_span(name='only') as span:
        assert mlflow.get_current_active_span().span_id == span.span_id
    assert mlflow.get_current_active_span() is None


def test_assessment_api():
    import mlflow
    assert callable(mlflow.log_feedback) and callable(mlflow.log_expectation)
