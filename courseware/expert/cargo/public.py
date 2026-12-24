def test_caret():
    from mesonbuild.cargo.version import convert
    assert set(convert('^1.2.3')) == {'>= 1.2.3', '< 2'}


def test_condition():
    from mesonbuild.cargo.cfg import eval_cfg
    assert eval_cfg('all(unix, not(windows))', {'unix': ''})


def test_toml(tmp_path):
    from mesonbuild.cargo.toml import load_toml
    path = tmp_path / 'Cargo.toml'
    path.write_text('[package]\nname = "demo"\n')
    assert load_toml(path)['package']['name'] == 'demo'
