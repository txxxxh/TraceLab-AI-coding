def test_public_url():
    from sphinx.ext.intersphinx._load import _strip_basic_auth
    assert _strip_basic_auth('https://user:sample@example.org/docs') == 'https://example.org/docs'


def test_local_path():
    from sphinx.ext.intersphinx._load import _get_safe_url
    assert _get_safe_url('docs/index.html') == 'docs/index.html'


def test_extension():
    from sphinx.ext import intersphinx
    from sphinx.ext.intersphinx._resolve import missing_reference
    assert callable(intersphinx.setup) and callable(missing_reference)
