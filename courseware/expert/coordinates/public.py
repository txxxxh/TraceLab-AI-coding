def test_transform():
    from xarray.core.coordinate_transform import CoordinateTransform
    t = CoordinateTransform(['north', 'east'], {'y': 2, 'x': 4})
    assert t.dims == ('y', 'x')
    assert t.dim_size == {'y': 2, 'x': 4}


def test_index():
    import xarray as xr
    data = xr.DataArray([17, 4], dims='k', coords={'k': ['b', 'a']})
    assert data.sel(k='a').item() == 4


def test_merge():
    import xarray as xr
    a = xr.Dataset({'a': ('x', [1, 2])}, coords={'x': [1, 2]})
    b = xr.Dataset({'b': ('x', [3, 4])}, coords={'x': [2, 1]})
    assert xr.merge([a, b], join='outer').b.values.tolist() == [4, 3]
