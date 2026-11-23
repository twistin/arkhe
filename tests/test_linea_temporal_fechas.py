"""Las fechas que propone el modelo para la línea temporal no se presentan como verificadas."""
from docente_ai.music.didactic import resolver_componente_didactico

HITOS_BARROCO = [
    {'autor': 'Jean-Baptiste Lully', 'ano_numerico': 1672, 'obra': 'Académie Royale de Musique',
     'fuente': 'Bukofzer, p. 145'},
    {'autor': 'Jean-Philippe Rameau', 'ano_numerico': 1722, 'obra': 'Traité de l’harmonie'},
]
EVIDENCIA = [{
    'source_id': 'S1',
    'text': 'In 1672 Lully obtained the privilege of the opera and established his own Académie.',
    'metadata': {'authors': ['Manfred F. Bukofzer'], 'title': 'Music in the Baroque Era'},
}]


def resolver(evidence=None):
    return resolver_componente_didactico('linea_temporal', {'inicio': 1650, 'fin': 1760, 'hitos': HITOS_BARROCO},
                                         evidence=evidence)


def test_fechas_del_modelo_sin_fuente_no_se_dan_por_verificadas():
    res = resolver()
    assert res['estado'] == 'cumplido'
    assert res['verificado'] is False
    assert all(h['sin_fuente'] and not h['fecha_documentada'] and not h['cronologia_verificada'] for h in res['hitos'])
    # La «fuente» que escribe el modelo no se acepta como referencia.
    assert all('Bukofzer' not in h['fuente'] for h in res['hitos'])
    assert 'sin fuente' in res['descripcion']
    assert res['hitos_sin_fuente'] == ['Jean-Baptiste Lully', 'Jean-Philippe Rameau']
    assert '[sin fuente]' in res['svg']
    assert 'Rameau' not in res['svg_alumnado'] and 'Lully' not in res['svg_alumnado']


def test_fecha_presente_en_un_pasaje_citado_queda_documentada():
    res = resolver(EVIDENCIA)
    lully = next(h for h in res['hitos'] if 'Lully' in h['autor'])
    rameau = next(h for h in res['hitos'] if 'Rameau' in h['autor'])
    assert lully['fecha_documentada'] and not lully['sin_fuente'] and lully['origen'] == 'fuente_citada'
    assert 'Bukofzer' in lully['fuente']
    assert not lully['cronologia_verificada']
    assert rameau['sin_fuente'] and rameau['origen'] == 'modelo'
    assert res['verificado'] is False and res['hitos_sin_fuente'] == ['Jean-Philippe Rameau']
    assert 'Lully' in res['svg_alumnado'] and 'Rameau' not in res['svg_alumnado']


def test_el_ano_debe_ir_junto_al_nombre_en_el_mismo_pasaje():
    evidencia = [{'text': 'Rameau published his treatise.', 'metadata': {'title': 'A'}},
                 {'text': 'In 1722 something else happened.', 'metadata': {'title': 'B'}}]
    res = resolver(evidencia)
    assert all(h['sin_fuente'] for h in res['hitos'])
