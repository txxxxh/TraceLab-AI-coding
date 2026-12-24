from lxml import etree


def load():
    from openlibrary.catalog.marc.marc_xml import MarcXml
    return MarcXml(etree.fromstring("""<record xmlns="http://www.loc.gov/MARC21/slim">
    <controlfield tag="001">TL-1</controlfield>
    <datafield tag="245" ind1="1" ind2="0"><subfield code="a">Roads</subfield>
    <subfield code="6">880-02</subfield></datafield>
    <datafield tag="880" ind1="1" ind2="0"><subfield code="6">245-02/$1</subfield>
    <subfield code="a">道路</subfield></datafield></record>"""))


def test_control_field():
    assert load().get_control('001') == 'TL-1'


def test_xml_indicators():
    field, = load().get_fields('245')
    assert (field.ind1(), field.ind2()) == ('1', '0')
    assert field.get_subfield_values('a') == ['Roads']


def test_linked_title():
    from openlibrary.catalog.marc.parse import read_edition
    record = load()
    counterpart = record.get_linkage('245', '880-02')
    assert counterpart.get_subfield_values('a') == ['道路']
