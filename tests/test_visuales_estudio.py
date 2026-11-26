"""Elementos visuales de estudio: cronología y cuadro comparativo."""
import json

import pytest

from docente_ai.generation.render import (
    formato_anos, items_visual_para_lista, lineas_markdown_visual, marcar_fechas_documentadas,
)
from docente_ai.generation.validation import validate_response

TEXTO = ('In 1672 Lully obtained the privilege of the opera and founded the Académie Royale de Musique. '
         'Louis XIV reigned from 1643 until his death. Rameau published his Traité in 1722.')
FUENTES = [{'source_id': 'S1', 'text': TEXTO, 'category': 'documental',
            'metadata': {'authors': ['Manfred F. Bukofzer'], 'title': 'Music in the Baroque Era'}}]
CITA = {'source_id': 'S1', 'quote': 'In 1672 Lully obtained the privilege of the opera'}
CITA_REINADO = {'source_id': 'S1', 'quote': 'Louis XIV reigned from 1643 until his death.'}


def respuesta(*visuales):
    return json.dumps({'status': 'answered',
                       'claims': [{'kind': 'summary', 'text': 'Lully dominó la ópera francesa.', 'evidence': [CITA]}],
                       'visualizations': list(visuales)}, ensure_ascii=False)


def cronologia(**cambios):
    visual = {
        'type': 'timeline', 'title': 'Francia, 1643-1760', 'caption': 'Reinados, compositores y obras.',
        'evidence': [CITA, CITA_REINADO],
        'items': [
            {'label': 'Reinado de Luis XIV', 'detail': 'Corte de Versalles.', 'start': 1643, 'end': 1715, 'lane': 'contexto'},
            {'label': 'Lully obtiene el privilegio de la ópera', 'detail': 'Académie Royale.', 'start': 1672,
             'lane': 'acontecimiento'},
            {'label': 'Rameau, Hippolyte et Aricie', 'detail': 'Primera tragédie lyrique.', 'start': 1733, 'lane': 'obra'},
        ],
    }
    visual.update(cambios)
    return visual


def comparativa(**cambios):
    visual = {
        'type': 'comparison', 'title': 'Ópera italiana y tragédie en musique', 'caption': 'Rasgos principales.',
        'evidence': [CITA], 'columns': ['Ópera italiana', 'Tragédie en musique'],
        'items': [
            {'label': 'Recitativo', 'detail': 'Distinto peso del texto.', 'values': ['Rápido y silábico', 'Declamado y medido']},
            {'label': 'Danza', 'detail': 'Peso del ballet.', 'values': ['Secundaria', 'Central']},
        ],
    }
    visual.update(cambios)
    return visual


def test_cronologia_y_comparativa_validas():
    datos = validate_response(respuesta(cronologia(), comparativa()), FUENTES)
    linea, cuadro = datos['visualizations']
    assert linea['items'][0]['lane'] == 'contexto' and linea['items'][0]['end'] == 1715
    assert cuadro['columns'] == ['Ópera italiana', 'Tragédie en musique']


def test_nulos_opcionales_se_eliminan_y_lane_por_defecto():
    visual = cronologia()
    visual['items'][1]['end'] = None
    visual['items'][1].pop('lane')
    visual['items'][1]['values'] = None
    datos = validate_response(respuesta(visual), FUENTES)
    hito = datos['visualizations'][0]['items'][1]
    assert 'end' not in hito and 'values' not in hito and hito['lane'] == 'acontecimiento'


@pytest.mark.parametrize('cambio, mensaje', [
    (lambda v: v['items'][0].pop('start'), 'necesita start'),
    (lambda v: v['items'][0].update(start='hacia 1643'), 'necesita start'),
    (lambda v: v['items'][0].update(end=1600), 'end inválido'),
    (lambda v: v['items'][0].update(lane='reinado'), 'lane debe ser'),
])
def test_cronologia_invalida(cambio, mensaje):
    visual = cronologia()
    cambio(visual)
    with pytest.raises(ValueError, match=mensaje):
        validate_response(respuesta(visual), FUENTES)


def test_comparativa_invalida():
    with pytest.raises(ValueError, match='columns'):
        validate_response(respuesta(comparativa(columns=['Solo una'])), FUENTES)
    visual = comparativa()
    visual['items'][0]['values'] = ['Uno']
    with pytest.raises(ValueError, match='un valor por columna'):
        validate_response(respuesta(visual), FUENTES)


def test_esquemas_basicos_descartan_campos_ajenos():
    visual = {'type': 'sequence', 'title': 'Etapas', 'caption': 'Orden.', 'evidence': [CITA],
              'items': [{'label': 'A', 'detail': 'Primera', 'start': 1600}, {'label': 'B', 'detail': 'Segunda'}]}
    datos = validate_response(respuesta(visual), FUENTES)
    assert 'start' not in datos['visualizations'][0]['items'][0]


def run_con(visual):
    return {'result': {'claims': [{'text': 'x', 'evidence': [CITA]}], 'visualizations': [visual]},
            'evidence': FUENTES}


def test_marcado_de_fechas_documentadas():
    run = marcar_fechas_documentadas(run_con(cronologia()))
    reinado, privilegio, rameau = run['result']['visualizations'][0]['items']
    assert reinado['fecha_documentada'] and 'Bukofzer' in reinado['fuente_fecha']  # «XIV» y 1643 en la misma cita
    assert privilegio['fecha_documentada']
    assert not rameau['fecha_documentada'] and rameau['fuente_fecha'] == ''  # 1733 no figura en ninguna cita


def test_markdown_de_cronologia_para_profesor_y_alumnado():
    visual = marcar_fechas_documentadas(run_con(cronologia()))['result']['visualizations'][0]
    profesor = '\n'.join(lineas_markdown_visual(visual))
    alumnado = '\n'.join(lineas_markdown_visual(visual, para_alumnado=True))
    assert '| 1643–1715 | **Reinado de Luis XIV** |' in profesor
    assert 'Hippolyte' in profesor and 'fecha sin fuente en la biblioteca' in profesor
    assert 'Hippolyte' not in alumnado and 'Reinado de Luis XIV' in alumnado


def test_markdown_y_lista_de_comparativa():
    visual = comparativa()
    texto = '\n'.join(lineas_markdown_visual(visual))
    assert '| Aspecto | Ópera italiana | Tragédie en musique |' in texto
    assert '| **Recitativo** | Rápido y silábico | Declamado y medido |' in texto
    lista = items_visual_para_lista(visual)
    assert lista[0]['detail'] == 'Ópera italiana: Rápido y silábico · Tragédie en musique: Declamado y medido'


def test_formato_anos():
    assert formato_anos(1643, 1715) == '1643–1715'
    assert formato_anos(-530) == '530 a. C.'
    assert formato_anos(1672, 1672) == '1672'


def test_anos_como_texto_o_decimal_se_normalizan():
    visual = cronologia()
    visual['items'][0].update(start='1643', end=1715.0)
    visual['items'][2]['start'] = ' 1733 '
    hitos = validate_response(respuesta(visual), FUENTES)['visualizations'][0]['items']
    assert (hitos[0]['start'], hitos[0]['end'], hitos[2]['start']) == (1643, 1715, 1733)


def test_saneado_remoto_conserva_fechas_carriles_y_columnas():
    """Con proveedores remotos se sanea la respuesta antes de validar; no debe borrar el contrato visual."""
    from docente_ai.generation.repair import sanitize
    linea, cuadro = cronologia(), comparativa()
    linea['items'][0]['color'] = 'azul'
    cuadro['estilo'] = 'compacto'
    limpio, retirados = sanitize(respuesta(linea, cuadro))
    datos = validate_response(limpio, FUENTES)
    linea_ok, cuadro_ok = datos['visualizations']
    assert linea_ok['items'][0]['start'] == 1643 and linea_ok['items'][0]['lane'] == 'contexto'
    assert cuadro_ok['columns'] == ['Ópera italiana', 'Tragédie en musique']
    assert cuadro_ok['items'][0]['values'] == ['Rápido y silábico', 'Declamado y medido']
    assert sorted(retirados) == ['visualizations[0].items[0].color', 'visualizations[1].estilo']


def test_ultimo_intento_cronologia_sin_anos_se_muestra_como_secuencia():
    from docente_ai.agents.pedagogy import validate
    from test_generation import TEXT
    from test_pedagogy import proposal

    contexto = {'duration_minutes': 30, 'topic': 'El pulso',
                'requirements': [{'id': 'R1', 'description': 'Explicar el pulso.'}],
                'unit': {'title': 'Ritmo', 'objectives': [], 'contents': [], 'criteria': []}}
    propuesta = proposal()
    propuesta['visualizations'] = [{
        'type': 'timeline', 'title': 'Hitos del pulso', 'caption': 'Orden de los hitos.',
        'evidence': [{'source_id': 'S1', 'quote': TEXT}],
        'items': [{'label': 'Primer hito', 'detail': 'Sin año.', 'lane': 'obra'},
                  {'label': 'Segundo hito', 'detail': 'Con año.', 'start': 1700}],
    }]
    fuentes = [{'source_id': 'S1', 'text': TEXT}]
    with pytest.raises(ValueError, match='necesita start'):
        validate(json.dumps(propuesta), fuentes, contexto, retry=True)
    datos = validate(json.dumps(propuesta), fuentes, contexto, retry=False)
    visual = datos['visualizations'][0]
    assert visual['type'] == 'sequence'
    assert all(set(item) == {'label', 'detail'} for item in visual['items'])
    assert any('se muestra como secuencia' in aviso for aviso in datos.get('warnings', []))
