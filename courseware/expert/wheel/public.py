def test_abi_tag():
    from setuptools.command.bdist_wheel import get_abi_tag
    assert get_abi_tag().startswith('cp')


def test_pure_wheel():
    from setuptools import Distribution
    from setuptools.command.bdist_wheel import bdist_wheel
    cmd = bdist_wheel(Distribution({'name':'sample', 'version':'2.0'}))
    cmd.ensure_finalized()
    assert cmd.get_tag()[1:] == ('none', 'any')


def test_build_options():
    from setuptools import Distribution
    d = Distribution({'name':'tiny', 'version':'1.0'})
    assert d.get_command_obj('build').build_base == 'build'
