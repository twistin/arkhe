"""Contrato de clases CSS, incluidos prefijos calculados."""
import importlib.util
from pathlib import Path

especificacion = importlib.util.spec_from_file_location('auditoria_css', Path(__file__).parents[1] / 'scripts/auditar_clases_css.py')
auditoria = importlib.util.module_from_spec(especificacion)
especificacion.loader.exec_module(auditoria)


def test_clases_con_estilo_o_gancho_justificado():
    assert not auditoria.auditar(), auditoria.auditar()
    assert all(motivo.strip() for motivo in auditoria.GANCHOS.values())


def test_clases_literales_y_dinamicas():
    assert {'uno', 'dos', 'tres', 'priority-*', 'source-visual-*'} <= auditoria.clases_usadas('''
      <div class="uno dos source-visual-${type}">
      nodo.className = 'tres'; nodo.classList.toggle('priority-${prioridad}', activo);
    ''')
