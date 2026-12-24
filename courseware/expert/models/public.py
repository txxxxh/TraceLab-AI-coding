def test_client():
    import mlflow
    assert callable(mlflow.initialize_logged_model)


def test_persist(tmp_path):
    from mlflow.store.tracking.file_store import FileStore
    path = str(tmp_path / 'store')
    model = FileStore(path).create_logged_model(name='one')
    assert FileStore(path).get_logged_model(model.model_id).name == 'one'


def test_distinct_ids(tmp_path):
    from mlflow.store.tracking.file_store import FileStore
    store = FileStore(str(tmp_path / 'store'))
    ids = {store.create_logged_model(name='same').model_id for _ in range(2)}
    assert len(ids) == 2
