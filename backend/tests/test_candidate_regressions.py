from types import SimpleNamespace

from app.services.candidates import prepare


def test_alias_street_keeps_parent_identity_and_independent_park():
    records = {key: dict(id=key, name=name, aliases=[]) for key, name in
               [('a', '古城镇景区'), ('b', '古城镇步行街'), ('c', '人民公园')]}
    hits = {key: dict(poi_id=key, coordinates=[104 + i * .001, 30.6], poi_type='旅游景点')
            for i, key in enumerate(records)}
    result, excluded = prepare(records, hits, SimpleNamespace(choices={}, fixed=[]))
    assert 'c' in result and len(result) == 2
    assert any(item.get('representative') in result for item in excluded)


def test_geographic_group_has_bounded_diameter():
    records = {str(i): dict(id=str(i), name=f'独立公园{i}', aliases=[]) for i in range(3)}
    hits = {str(i): dict(poi_id=str(i), coordinates=[104+i*.025, 30.6]) for i in range(3)}
    result, _ = prepare(records, hits, SimpleNamespace(choices={}, fixed=[]))
    assert result['0']['area_id'] != result['2']['area_id']

