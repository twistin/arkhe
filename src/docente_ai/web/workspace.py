"""Carpeta de conocimiento y servicios de la interfaz local."""

from collections import deque
from docente_ai.generation.live import LiveExecution, current_execution, GenerationCancelled
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import os
import subprocess
import sys
from threading import RLock
import unicodedata
from uuid import uuid4
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import yaml

from docente_ai.agents.pedagogy import context_for
from docente_ai.config import SCHEMAS, load
from docente_ai.teaching.musicxml_entrada import limite_partitura_bytes
from docente_ai.llm.generation import OllamaGenerator
from docente_ai.generation.service import (
    ask, cleanup_stale_runs as _cleanup_stale_runs, edit_run as _edit_run,
    get_run as _get_run, list_runs, run_stats, review_run as _review_run,
)
from docente_ai.generation.settings import load_settings as generation_settings, PROVEEDORES_RESERVA
from docente_ai.secrets import set_secret, delete_secret, secret_configured
from docente_ai.llm.presets import PRESETS
from docente_ai.library.service import import_document, list_documents, show_document, authorize_document, update_document, read_connection
from docente_ai.rag.ollama import OllamaEmbedder
from docente_ai.rag.service import eligible, index_library, representation
from docente_ai.rag.settings import load_settings as rag_settings
from docente_ai.record.service import (
    add_feedback as _add_feedback, add_progress as _add_progress,
    add_record as _add_record, get_record as _get_record, list_records as _list_records,
)
from docente_ai.storage import import_config, read_config, connect, migrate
from docente_ai.teaching.calendar import sessions as calendar_sessions, week_range
from docente_ai.teaching.curriculum import show_curriculum
from docente_ai.teaching.eventos_centro import cargar_eventos

CATEGORIES = {'documental': '01 Fuentes', 'profesor': '02 Material docente'}
SUFFIXES = {'.pdf', '.docx', '.txt', '.md'}
MAX_BYTES = 300 * 1024 * 1024


def daily_agenda(config, day=None):
    """Return the scheduled sessions for one local teaching day."""
    timezone = config.get('timezone', 'Europe/Madrid')
    selected_day = day or datetime.now(ZoneInfo(timezone)).date()
    if not isinstance(selected_day, date):
        raise ValueError('La fecha de la agenda no es válida.')
    return {
        'date': selected_day.isoformat(),
        'timezone': timezone,
        'sessions': calendar_sessions(config, selected_day, selected_day),
    }


DIAS_SEMANA_ES = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
MESES_ES = [
    'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
    'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'
]
MESES_ABREV_ES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']


def weekly_planner(config, day=None, runs=None, records=None, eventos_centro=None):
    """Retorna la planificación semanal de clases vinculando propuestas, recursos y anotaciones."""
    timezone_str = config.get('timezone', 'Europe/Madrid')
    tz = ZoneInfo(timezone_str)
    if day is None:
        selected_day = datetime.now(tz).date()
    elif isinstance(day, str):
        selected_day = date.fromisoformat(day[:10])
    elif isinstance(day, date):
        selected_day = day
    else:
        raise ValueError('La fecha del planificador no es válida.')

    monday, sunday = week_range(selected_day)
    friday = monday + timedelta(days=4)

    sessions_week = calendar_sessions(config, monday, sunday)
    has_weekend = any(datetime.fromisoformat(s['start']).date() > friday for s in sessions_week)
    end_day = sunday if has_weekend else friday

    num_days = (end_day - monday).days + 1
    day_dates = [monday + timedelta(days=i) for i in range(num_days)]

    proposals_by_date_group = {}
    if runs:
        for r in runs:
            req = r.get('request') or {}
            ped = req.get('pedagogy') or {}
            s_date = req.get('session_date') or ped.get('session_date') or (ped.get('session') or {}).get('date')
            g_id = req.get('group') or (ped.get('group', {}).get('id') if isinstance(ped.get('group'), dict) else ped.get('group'))
            if s_date and g_id:
                key = (s_date, g_id)
                if key not in proposals_by_date_group:
                    res = r.get('result') or {}
                    music_reqs = res.get('music_requests') or []
                    did_comps = res.get('didactic_components') or []
                    proposals_by_date_group[key] = {
                        'id': r['id'],
                        'title': r.get('display_title') or r.get('title') or 'Propuesta',
                        'status': r.get('status', 'draft'),
                        'music_examples_count': len(music_reqs),
                        'components_count': len(did_comps),
                    }

    records_by_date_group = {}
    if records:
        for rec in records:
            s_date = rec.get('session_date')
            g_id = rec.get('group_id')
            if s_date and g_id:
                key = (s_date, g_id)
                if key not in records_by_date_group:
                    fb = rec.get('feedback') or {}
                    records_by_date_group[key] = {
                        'id': rec['id'],
                        'topic': rec.get('topic', ''),
                        'what_worked': fb.get('what_worked') or rec.get('what_worked') or '',
                        'what_failed': fb.get('what_failed') or rec.get('what_failed') or '',
                        'next_session_note': fb.get('next_session_note') or rec.get('next_session_note') or '',
                        'notes': rec.get('notes', ''),
                    }

    events_by_date = {}
    if eventos_centro:
        for ev in eventos_centro:
            ev_date = ev.get('inicio', '')[:10]
            if ev_date:
                events_by_date.setdefault(ev_date, []).append({
                    'id': ev.get('id', ''),
                    'titulo': ev.get('titulo', ''),
                    'prioridad': ev.get('prioridad', 'informativo'),
                    'categoria': ev.get('categoria', ''),
                    'hora': ev.get('inicio', '')[11:16] if len(ev.get('inicio', '')) >= 16 else '',
                })

    today = datetime.now(tz).date()

    days_data = []
    for d in day_dates:
        d_iso = d.isoformat()
        day_sessions = [s for s in sessions_week if datetime.fromisoformat(s['start']).date() == d]
        enriched_sessions = []
        for s in day_sessions:
            g_id = s.get('group_id')
            prop = proposals_by_date_group.get((d_iso, g_id))
            rec = records_by_date_group.get((d_iso, g_id))

            curr_unit = None
            try:
                c_info = show_curriculum(config, g_id, on_date=d)
                sug_ids = set(c_info.get('suggested_units') or [])
                for u in c_info.get('units') or []:
                    if u['id'] in sug_ids:
                        curr_unit = {'id': u['id'], 'title': u.get('title', '')}
                        break
            except Exception:
                pass

            s_copy = dict(s)
            s_copy['proposal'] = prop
            s_copy['record'] = rec
            s_copy['curriculum_unit'] = curr_unit
            enriched_sessions.append(s_copy)

        days_data.append({
            'date': d_iso,
            'weekday': d.isoweekday(),
            'weekday_name': DIAS_SEMANA_ES[d.weekday()],
            'day_label': f"{d.day} {MESES_ABREV_ES[d.month - 1]}",
            'is_today': d == today,
            'sessions': enriched_sessions,
            'events': events_by_date.get(d_iso, []),
        })

    week_label = f"Semana del {monday.day} de {MESES_ES[monday.month-1]} al {end_day.day} de {MESES_ES[end_day.month-1]} de {monday.year}"

    return {
        'selected_date': selected_day.isoformat(),
        'week_start': monday.isoformat(),
        'week_end': end_day.isoformat(),
        'week_label': week_label,
        'prev_week': (monday - timedelta(days=7)).isoformat(),
        'next_week': (monday + timedelta(days=7)).isoformat(),
        'days': days_data,
        'total_sessions': len(sessions_week),
    }


def label(value, name, maximum=200):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= maximum:
        raise ValueError(f'{name}: escribe entre 1 y {maximum} caracteres.')
    return value.strip()


def slug(name):
    result = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
    return re.sub('[^a-z0-9]+', '-', result).strip('-')[:65] or 'materia'


def normalizar_musicxml_notacion_griega(xml_content: str) -> str:
    """Si el MusicXML incluye notación griega como <lyric number="2">, la transforma
    en <direction placement="above"><direction-type><words>...</words></direction-type></direction>
    para que Verovio la ubique nativamente sobre las notas en cualquier sistema sin transformadas manuales."""
    if not xml_content or '<lyric' not in xml_content:
        return xml_content
    try:
        import xml.etree.ElementTree as ET
        root = ET.fromstring(xml_content)
    except Exception:
        return xml_content

    modificado = False
    for part in root.findall('part'):
        for measure in part.findall('measure'):
            children = list(measure)
            new_children = []
            for child in children:
                if child.tag == 'note':
                    l2 = None
                    for lyr in child.findall('lyric'):
                        if lyr.get('number') == '2':
                            l2 = lyr
                            break
                    if l2 is not None:
                        txt_node = l2.find('text')
                        greek_char = txt_node.text.strip() if txt_node is not None and txt_node.text else ''
                        child.remove(l2)
                        if greek_char:
                            dir_el = ET.Element('direction', {'placement': 'above'})
                            dt_el = ET.SubElement(dir_el, 'direction-type')
                            w_el = ET.SubElement(dt_el, 'words', {
                                'font-weight': 'bold',
                                'font-family': 'sans-serif',
                                'color': '#1e3a8a'
                            })
                            w_el.text = greek_char
                            new_children.append(dir_el)
                            modificado = True
                new_children.append(child)
            if modificado:
                measure.clear()
                measure.extend(new_children)

    if modificado:
        return ET.tostring(root, encoding='utf-8').decode('utf-8')
    return xml_content


class Workspace:
    def __init__(self, root, *, embedder_factory=OllamaEmbedder, ask_function=ask):
        self.root = Path(root).resolve()
        self.db = self.root / 'data/docente.sqlite3'
        self.knowledge = self.root / 'Conocimiento'
        self.embedder_factory = embedder_factory
        self.ask_function = ask_function
        self.lock = RLock()
        self.jobs = {}
        self.live_jobs = {}
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='docente-local')
        if not self.db.exists():
            config = self.root / 'config/teaching.yaml'
            data = load(config) if config.exists() else {'schema_version': 1, 'timezone': 'Europe/Madrid', **{key: [] for key in SCHEMAS}}
            import_config(self.db, data)
        with closing(connect(self.db)) as connection, connection:
            migrate(connection)
        self.cleanup_stale_runs()
        self.ensure_folders()

    def cleanup_stale_runs(self, max_age_seconds: int = 1800):
        return _cleanup_stale_runs(self.db, max_age_seconds)

    def close(self):
        self.pool.shutdown(wait=True)

    def ensure_folders(self):
        self.knowledge.mkdir(parents=True, exist_ok=True)
        (self.knowledge / '00 Entrada').mkdir(exist_ok=True)
        (self.knowledge / '03 Diario docente').mkdir(exist_ok=True)
        for category in CATEGORIES.values():
            folder = self.knowledge / category
            folder.mkdir(exist_ok=True)
            for subject in read_config(self.db)['subjects']:
                sub_folder = folder / subject['id']
                sub_folder.mkdir(exist_ok=True)
                for period in subject.get('periods', []):
                    (sub_folder / period['id']).mkdir(exist_ok=True)
        guide = self.knowledge / '_LEEME.md'
        if not guide.exists():
            guide.write_text('''# Tu biblioteca de conocimiento

00 Entrada: archivos pendientes de organizar.
01 Fuentes: libros, artículos y documentación.
02 Material docente: tus apuntes, ejercicios y explicaciones.
03 Diario docente: materiales y feedback de cada sesión, ordenados por fecha.

Las subcarpetas corresponden al identificador de cada materia.
Puedes copiar PDF, DOCX, TXT o Markdown. Los PDF escaneados requieren OCRmyPDF opcional en PATH y revisión del texto OCR. Máximo 100 MiB por archivo.
En la aplicación, pulsa «Revisar carpeta» para incorporar esos archivos.
Revisa la extracción y pulsa «Permitir al asistente» para autorizarlos e indexarlos.
Copiar un archivo aquí no lo autoriza automáticamente.

El catálogo conserva una copia de cada original en data/library. Cambiar un
archivo de esta carpeta requiere importar y autorizar su nueva versión.
Retirarlo de esta carpeta no lo excluye: usa «Excluir del asistente» en la app.

Los materiales generados se guardan aparte, en el historial de la aplicación.
No coloques generaciones de IA en esta carpeta como si fueran fuentes.
''', encoding='utf-8')

    def source_path(self, relative):
        if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
            raise ValueError('Selecciona un archivo de la carpeta Conocimiento.')
        path = (self.knowledge / relative).resolve()
        if not path.is_relative_to(self.knowledge.resolve()) or path.suffix.lower() not in SUFFIXES or not path.is_file():
            raise ValueError('Archivo no admitido o fuera de Conocimiento.')
        if path.stat().st_size > MAX_BYTES:
            raise ValueError('El archivo supera los 100 MiB.')
        return path

    def scan(self):
        with closing(read_connection(self.db)) as connection:
            versions = list(connection.execute('SELECT document_id,source_path,sha256 FROM document_versions ORDER BY rowid'))
        known = {v['source_path']: v for v in versions}
        subjects = {s['id'] for s in read_config(self.db)['subjects']}
        files = []
        for path in sorted(self.knowledge.rglob('*')):
            if not path.is_file() or path.name.startswith(('.', '_')) or path.suffix.lower() not in SUFFIXES:
                continue
            if len(files) >= 1000:
                return {'files': files, 'truncated': True}
            if not path.resolve().is_relative_to(self.knowledge.resolve()):
                continue
            relative = path.relative_to(self.knowledge)
            size = path.stat().st_size
            previous = known.get(str(path.resolve()))
            imported = False
            if size <= MAX_BYTES:
                with path.open('rb') as stream:
                    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
                imported = digest == previous['sha256'] if previous else any(v['sha256'] == digest for v in versions)
            parts = relative.parts
            category = next((k for k, v in CATEGORIES.items() if parts[0] == v), 'documental')
            files.append({'path': str(relative), 'name': path.name, 'size': size, 'imported': imported,
                          'document_id': previous['document_id'] if previous else None,
                          'category': category, 'subject': parts[1] if len(parts) > 2 and parts[1] in subjects else '',
                          'too_large': size > MAX_BYTES})
        return {'files': files, 'truncated': False}

    def add_source(self, data):
        path = self.source_path(data.get('path'))
        document_id = data.get('document_id')
        if document_id:
            existing = show_document(self.db, document_id)
            # New versions keep their existing categorization and metadata.
            return import_document(self.db, path, category=existing['category'], document_id=document_id)
        subject = data.get('subject')
        category = data.get('category')
        origin = data.get('origin')
        values = {'origin': origin} if origin else {}
        if not subject or not any(item['id'] == subject for item in read_config(self.db)['subjects']):
            raise ValueError('Elige una materia existente para esta fuente.')
        if category not in CATEGORIES:
            raise ValueError('Elige fuente documental o material propio.')
        target = path
        moved = False
        if path.parent == (self.knowledge / '00 Entrada').resolve():
            folder = self.knowledge / CATEGORIES[category] / subject
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / path.name
            count = 1
            while target.exists():
                target = folder / f'{path.stem} ({count}){path.suffix}'
                count += 1
            target.hardlink_to(path)
            moved = True
        try:
            result = import_document(self.db, target, category=category, values=values, subjects=[subject])
        except BaseException:
            if moved:
                target.unlink(missing_ok=True)
            raise
        if moved:
            path.unlink()
        return result

    def prepare_source(self, document_id):
        settings = rag_settings(self.root / 'config/rag.yaml')
        with self.embedder_factory(settings) as embedder:
            def progress(done, total):
                with self.lock:
                    for job in self.jobs.values():
                        if job['status'] == 'running':
                            job['progress'] = {'done': done, 'total': total}
            return index_library(self.db, settings, embedder, document_ids=[document_id], progress=progress)

    def documents(self):
        documents = list_documents(self.db)
        try:
            settings = rag_settings(self.root / 'config/rag.yaml')
            identity = representation(settings)
            model = settings.model
        except ValueError:
            identity, model = '', ''
        with closing(read_connection(self.db)) as connection:
            indexes = {r[0] for r in connection.execute('SELECT i.version_id FROM rag_indexes i JOIN embedding_profiles p ON p.id=i.profile_id WHERE p.settings=? AND p.model IN (?,?)',
                       (identity, model, model + ':latest'))}
            versions = {r['id']: r for r in connection.execute('SELECT id,format,source_path FROM document_versions')}
        for doc in documents:
            doc['indexed'] = doc['current_version_id'] in indexes
            v = versions.get(doc['current_version_id'])
            doc['format'] = v['format'] if v else 'archivo'
            source_path = v['source_path'] if v else ''
            period = ''
            if source_path:
                try:
                    rel = Path(source_path).resolve().relative_to(self.knowledge.resolve())
                    parts = rel.parts
                    if len(parts) >= 3:
                        period = parts[2]
                except Exception:
                    pass
            doc['period'] = period
        return documents

    def batch_update_document_origin(self, doc_ids: list[str], origin: str) -> int:
        """Actualiza el origen de múltiples documentos a la vez."""
        from docente_ai.library.service import update_document
        count = 0
        for did in doc_ids:
            try:
                update_document(self.db, did, values={'origin': origin})
                count += 1
            except Exception:
                pass
        return count

    def state(self):
        runs = list_runs(self.db, limit=100)
        from docente_ai.teaching.terms import normalize_topic
        # Titles and scope for the real history, without sending prompts or raw responses.
        with closing(read_connection(self.db)) as connection:
            cols = {col[1] for col in connection.execute('PRAGMA table_info(generation_runs)').fetchall()}
            has_display = 'display_title' in cols
            for item in runs:
                if has_display:
                    row = connection.execute('SELECT request_json,prompt_version,display_title,original_topic FROM generation_runs WHERE id=?', (item['id'],)).fetchone()
                    request = json.loads(row[0])
                    raw_q = row[3] or request.get('original_topic') or request.get('question', '')
                    disp_q = row[2] or request.get('display_title')
                else:
                    row = connection.execute('SELECT request_json,prompt_version FROM generation_runs WHERE id=?', (item['id'],)).fetchone()
                    request = json.loads(row[0])
                    raw_q = request.get('original_topic') or request.get('question', '')
                    disp_q = request.get('display_title')
                is_manual = bool(request.get('manual_title'))
                if not is_manual or not disp_q:
                    norm_q = normalize_topic(raw_q)
                    disp_q = (norm_q[:1].upper() + norm_q[1:]) if norm_q else raw_q

                item.update(request=request, title=disp_q, display_title=disp_q, original_topic=raw_q, raw_title=raw_q, subject=request.get('subject'), kind='proposal' if 'pedagogy' in request else 'answer')
        try:
            gen_cfg = generation_settings(self.root / 'config/generation.yaml')
            gen_provider = gen_cfg.provider
            gen_model = gen_cfg.model
            provider_info = self.provider_info(gen_cfg)
        except Exception:
            gen_provider, gen_model = 'ollama', ''
            provider_info = {'indicator': 'Proveedor sin configurar', 'is_remote': False, 'remote_confirmed': False}
        config = read_config(self.db)
        try:
            pedagogy_info = self.provider_info(generation_settings(self.root / 'config/pedagogy.yaml'))
        except (ValueError, OSError):
            pedagogy_info = provider_info
        records = []
        for group in config['groups']:
            records.extend(self._record_with_archive(_get_record(self.db, item['id']))
                           for item in _list_records(self.db, group['id'], limit=20))
        records.sort(key=lambda item: (item['session_date'], item['created_at']), reverse=True)
        eventos = cargar_eventos(self.root)
        planner = weekly_planner(config, day=None, runs=runs, records=records, eventos_centro=eventos)
        return {'config': config, 'documents': self.documents(), 'runs': runs,
                'subject_periods': {s['id']: [p['id'] for p in s.get('periods', [])] for s in config['subjects']},
                'agenda': daily_agenda(config),
                'planner': planner,
                'eventos_centro': eventos,
                'records': records,
                'knowledge_path': str(self.knowledge), 'jobs': self.job_list(),
                'generation_provider': gen_provider, 'generation_model': gen_model,
                'api_key_configured': secret_configured(gen_cfg.secret_name) if gen_provider in PRESETS and provider_info['is_remote'] else False,
                'provider_info': provider_info, 'pedagogy_provider_info': pedagogy_info, 'provider_presets': PRESETS,
                'proveedores_reserva': list(PROVEEDORES_RESERVA),
                'music_capabilities': self.music_capabilities(),
                'limites': {'partitura_bytes': limite_partitura_bytes()},
                'run_stats': run_stats(self.db, 100)}

    def weekly_planner(self, target_date=None):
        config = read_config(self.db)
        state_dict = self.state()
        return weekly_planner(
            config,
            day=target_date,
            runs=state_dict.get('runs', []),
            records=state_dict.get('records', []),
            eventos_centro=state_dict.get('eventos_centro', []),
        )

    def model_status(self):
        status = {'connected': False, 'models': [], 'ollama_models': [], 'embedding_models': [],
                  'generation': None, 'embeddings': None, 'provider': 'ollama', 'message': '',
                  'api_key_configured': False}
        try:
            generation = generation_settings(self.root / 'config/generation.yaml')
            rag = rag_settings(self.root / 'config/rag.yaml')
            status.update(generation=generation.model, embeddings=rag.model, provider=generation.provider,
                          api_key_configured=secret_configured(generation.secret_name) if generation.is_remote else False)

            # Consultar modelos de Ollama para embeddings y generación local
            local_models = []
            try:
                with httpx.Client(timeout=3, trust_env=False, follow_redirects=False) as client:
                    response = client.get(rag.host + '/api/tags')
                    if response.is_success:
                        local_models = [m['name'] for m in response.json().get('models', [])]
            except Exception:
                pass

            status['ollama_models'] = local_models
            embed_list = list(local_models)
            if rag.model and rag.model not in embed_list:
                embed_list.insert(0, rag.model)
            if not embed_list:
                embed_list = ['bge-m3']
            status['embedding_models'] = embed_list

            if generation.is_remote:
                status['models'] = list(PRESETS[generation.provider]['models']) or [generation.model]
                status['connected'] = status['api_key_configured']
                if not status['api_key_configured']:
                    status['message'] = 'Introduce la clave del proveedor para activar el generador.'
            else:
                gen_list = list(local_models)
                if generation.model and generation.model not in gen_list:
                    gen_list.insert(0, generation.model)
                status['models'] = gen_list
                status['connected'] = bool(local_models)
        except (ValueError, KeyError, TypeError, OSError):
            status['message'] = 'No se pudo conectar con el motor generativo o falta su configuración.'
            status['embedding_models'] = ['bge-m3']
        return status

    def save_subject(self, data):
        name = label(data.get('name'), 'Nombre')
        with self.lock:
            config = read_config(self.db)
            subject_id = data.get('id')
            if subject_id:
                subject = next((s for s in config['subjects'] if s['id'] == subject_id), None)
                if subject is None:
                    raise ValueError('Materia inexistente.')
                subject['name'] = name
            else:
                subject_id = slug(name)
                if any(s['id'] == subject_id for s in config['subjects']):
                    raise ValueError('Ya existe una materia con ese nombre.')
                subject = {'id': subject_id, 'name': name}
                config['subjects'].append(subject)
            if 'color' in data:
                subject.pop('color', None)
                if data['color']:
                    subject['color'] = data['color']
            if 'periods' in data:
                subject['periods'] = data['periods']
            import_config(self.db, config, replace=True)
            self.ensure_folders()
        return {'id': subject_id}

    def save_group(self, data):
        name, level = label(data.get('name'), 'Grupo'), label(data.get('level'), 'Nivel')
        center_name = label(data.get('center'), 'Centro')
        teacher_name = label(data.get('teacher'), 'Profesor')
        year = data.get('year')
        if type(year) is not int or not 2000 <= year <= 2100:
            raise ValueError('Curso académico inválido.')
        language = data.get('language', 'es')
        if language not in ('es', 'gl', 'ca', 'eu', 'en', 'pt'):
            raise ValueError('Idioma no admitido.')
        with self.lock:
            config = read_config(self.db)
            def entity(table, name):
                row = next((x for x in config[table] if x['name'] == name), None)
                if row:
                    return row['id']
                identifier = f'{table}-{uuid4().hex[:10]}'
                config[table].append({'id': identifier, 'name': name})
                return identifier
            center_id, teacher_id = entity('centers', center_name), entity('teachers', teacher_name)
            current_group = next((g for g in config['groups'] if g['id'] == data.get('id')), None)
            preferred_year = current_group['academic_year_id'] if current_group else None
            available_years = [y for y in config['academic_years'] if y['start_date'].startswith(str(year) + '-')]
            academic = next((y for y in available_years if y['id'] == preferred_year), available_years[0] if available_years else None)
            if not academic:
                academic = {'id': f'curso-{uuid4().hex[:10]}', 'name': f'{year}–{year+1}', 'start_date': f'{year}-09-01', 'end_date': f'{year+1}-08-31'}
                config['academic_years'].append(academic)
            identifier = data.get('id') or f'grupo-{uuid4().hex[:10]}'
            if data.get('id') and not any(g['id'] == identifier for g in config['groups']):
                raise ValueError('Grupo inexistente.')
            group = {'id': identifier, 'name': name, 'level': level, 'subject_id': data.get('subject'),
                     'center_id': center_id, 'teacher_id': teacher_id, 'academic_year_id': academic['id'], 'language': language}
            config['groups'] = [g for g in config['groups'] if g['id'] != identifier] + [group]
            import_config(self.db, config, replace=True)
        return group

    def require_provider_consent(self, mode):
        generation_settings(self.root / 'config' / ('pedagogy.yaml' if mode == 'pedagogy' else 'generation.yaml')).require_consent()

    def generate(self, data):
        question = label(data.get('question'), 'Tema o pregunta', 4000)
        if data.get('exam_type'):
            from docente_ai.generation.examenes import encargo_examen
            question = encargo_examen(question, data['exam_type'], data.get('exam_count', 5))
        category = data.get('category', 'all')
        def progress(message):
            execution = current_execution()
            if execution:
                execution.check()
                execution.emit('stage', message=message)
        kwargs = {'subject': data.get('subject'), 'category': category, 'progress': progress}
        mode = data.get('mode')
        if mode not in ('ask', 'pedagogy'):
            raise ValueError('Tipo de consulta inválido.')
        config_name = 'generation.yaml'
        selected_settings = generation_settings(self.root / 'config' / ('pedagogy.yaml' if mode == 'pedagogy' else config_name))
        selected_settings.require_consent()
        if mode == 'pedagogy':
            session_date = None
            if data.get('session_date'):
                try:
                    session_date = date.fromisoformat(data['session_date'])
                except (TypeError, ValueError):
                    raise ValueError('La fecha de la clase debe tener formato YYYY-MM-DD.') from None
            context = context_for(
                self.db, data.get('group'), data.get('duration'),
                unit_id=data.get('unit') or None,
                criteria=data.get('criteria', ''), session_date=session_date,
            )
            if data.get('requirements'):
                from docente_ai.rag.planning import asignar_ejecutor_requisito
                reqs_custom = []
                for idx, r in enumerate(data['requirements'], 1):
                    item = dict(r)
                    if 'id' not in item:
                        item['id'] = f"R{idx}"
                    reqs_custom.append(asignar_ejecutor_requisito(item))
                context['requirements'] = reqs_custom
            kwargs.update(subject=context['group']['subject_id'], pedagogy_context=context)
            config_name = 'pedagogy.yaml'
        result = self.ask_function(self.db, rag_settings(self.root / 'config/rag.yaml'),
                                   generation_settings(self.root / 'config' / config_name), question, **kwargs)
        return {'run_id': result['id'], 'status': result['status']}

    def preview_requirements(self, data: dict) -> dict:
        question = data.get('question') or ''
        criteria = data.get('criteria') or ''
        subject = data.get('subject') or ''
        if not subject and data.get('group') and self.db.is_file():
            try:
                cfg = read_config(self.db)
                grp = next((g for g in cfg.get('groups', []) if g.get('id') == data['group']), None)
                if grp:
                    subject = grp.get('subject_id') or ''
            except Exception:
                pass
        from docente_ai.rag.planning import extract_requirements
        from docente_ai.teaching.fulfillment import resolver_fulfillment_requisitos
        from docente_ai.teaching.fichas import listar_fichas_aplicables, is_ficha_verified
        reqs = data.get('requirements')
        err_msg = None
        sugs = []
        if not reqs:
            generator_factory = data.get('generator_factory')
            settings = data.get('settings')
            if settings is None:
                ped_path = self.root / 'config/pedagogy.yaml'
                gen_path = self.root / 'config/generation.yaml'
                cfg_path = ped_path if ped_path.exists() else gen_path
                if cfg_path.exists():
                    settings = generation_settings(cfg_path)
            if generator_factory is None and settings is not None:
                if settings.is_remote:
                    from docente_ai.llm.openai_compatible import OpenAICompatibleGenerator
                    generator_factory = OpenAICompatibleGenerator
                else:
                    from docente_ai.llm.generation import OllamaGenerator
                    generator_factory = OllamaGenerator
            reqs = extract_requirements(question, criteria, settings=settings, generator_factory=generator_factory)
            err_msg = getattr(reqs, 'error', None)
            sugs = getattr(reqs, 'sugerencias', [])
        hay_fuentes_biblioteca = False
        if self.db.is_file():
            try:
                with closing(read_connection(self.db)) as conn:
                    if conn.execute('PRAGMA user_version').fetchone()[0] >= 2:
                        categoria = data.get('category') if data.get('category') in ('all', 'documental', 'profesor') else 'all'
                        hay_fuentes_biblioteca = bool(eligible(conn, subject=subject or None, category=categoria))
            except Exception:
                hay_fuentes_biblioteca = False
        fulfillment, recursos = resolver_fulfillment_requisitos(
            reqs, self.db, evidence=None, root=self.root, topic=question, subject=subject,
            hay_fuentes_biblioteca=hay_fuentes_biblioteca,
        )
        fichas_raw = listar_fichas_aplicables(question, criteria, subject=subject, directory=self.root / 'config/fichas')
        fichas_info = [
            {
                'id': f.get('id'),
                'tema': f.get('tema') or f.get('id'),
                'periodo': f.get('periodo', ''),
                'verificado': is_ficha_verified(f),
            }
            for f in fichas_raw
        ]
        return {
            'requirements': list(reqs),
            'fulfillment': fulfillment,
            'fichas_aplicables': fichas_info,
            'error': err_msg,
            'error_detail': getattr(reqs, 'detalle_error', None),
            'sugerencias': sugs,
        }

    def review_run(self, run_id: str, data: dict) -> dict:
        action = data.get('action')
        notes = data.get('notes', '')
        result = _review_run(self.db, run_id, action=action, notes=notes)
        return {k: result[k] for k in ('id', 'status', 'created_at', 'request', 'result', 'evidence', 'warnings', 'error', 'review')}

    def edit_run(self, run_id: str, data: dict) -> dict:
        allowed_patch_keys = {'objectives', 'difficulty', 'activities', 'resources', 'observations'}
        patch = {k: v for k, v in data.items() if k in allowed_patch_keys}
        result = _edit_run(self.db, run_id, plan_patch=patch)
        return {k: result[k] for k in ('id', 'status', 'created_at', 'request', 'result', 'evidence', 'warnings', 'error', 'review', 'display_title', 'original_topic')}

    def update_run_title(self, run_id: str, title: str) -> dict:
        from docente_ai.generation.service import update_run_title as _update_run_title
        result = _update_run_title(self.db, run_id, title)
        return {k: result[k] for k in ('id', 'status', 'created_at', 'request', 'result', 'evidence', 'warnings', 'error', 'review', 'display_title', 'original_topic')}

    def update_run_subject(self, run_id: str, subject: str) -> dict:
        from docente_ai.generation.service import update_run_subject as _update_run_subject
        result = _update_run_subject(self.db, run_id, subject)
        return {k: result[k] for k in ('id', 'status', 'created_at', 'request', 'result', 'evidence', 'warnings', 'error', 'review', 'display_title', 'original_topic')}

    def delete_run(self, run_id: str) -> dict:

        from docente_ai.generation.service import delete_run as _delete_run
        return _delete_run(self.db, run_id)

    def adopt_score_candidate(self, run_id: str, request_id: str, data: dict) -> dict:
        from datetime import datetime, timezone
        from docente_ai.generation.service import adopt_score_candidate as _adopt
        rango = data.get('compases') or '1-8'
        voz = data.get('voz')
        cand_id = data.get('candidate_id')
        dest = data.get('directorio_destino')
        v_por = data.get('verificado_por') or 'profesor'
        v_en = data.get('verificado_en') or datetime.now(timezone.utc).isoformat()
        return _adopt(
            self.db, run_id, request_id, cand_id,
            rango_compases=rango, voz_resaltar=voz, directorio_destino=dest,
            verificado_por=v_por, verificado_en=v_en
        )

    def discard_score_candidate(self, run_id: str, request_id: str, data: dict) -> dict:
        from docente_ai.generation.service import discard_score_candidate as _discard
        cand_id = data.get('candidate_id')
        return _discard(self.db, run_id, request_id, cand_id)

    def search_open_score_repos(self, run_id: str, request_id: str, data: dict | None = None) -> dict:
        from docente_ai.generation.service import search_open_score_repos as _search
        return _search(self.db, run_id, request_id)

    def import_score_musicxml(self, run_id: str, request_id: str, data: dict) -> dict:
        from datetime import datetime, timezone
        from docente_ai.generation.service import import_score_musicxml as _import_xml
        from docente_ai.teaching.musicxml_entrada import musicxml_desde_peticion
        xml_content = musicxml_desde_peticion(data)
        fuente = data.get('fuente') or ''
        titulo = data.get('titulo')
        compositor = data.get('compositor')
        compases = data.get('compases') or '1-12'
        # El destino lo fija el servidor: nunca se acepta una ruta enviada por el cliente.
        dest = self.root / 'data/ejemplos'
        verificado = data.get('verificado', True)
        v_por = data.get('verificado_por') or 'profesor'
        v_en = data.get('verificado_en') or (datetime.now(timezone.utc).isoformat() if verificado else None)
        return _import_xml(
            self.db,
            run_id,
            request_id,
            xml_content,
            fuente,
            titulo=titulo,
            compositor=compositor,
            verificado=verificado,
            verificado_por=v_por,
            verificado_en=v_en,
            rango_compases=compases,
            directorio_destino=dest
        )

    def import_catalog_musicxml(self, data: dict) -> dict:
        from datetime import datetime, timezone
        from docente_ai.teaching.score_resolver import importar_transcripcion_musicxml
        from docente_ai.teaching.musicxml_entrada import musicxml_desde_peticion
        xml_content = musicxml_desde_peticion(data)
        fuente = data.get('fuente') or ''
        titulo = data.get('titulo') or data.get('work') or ''
        compositor = data.get('compositor') or data.get('composer') or ''
        compases = data.get('compases') or '1-12'
        # El destino lo fija el servidor: nunca se acepta una ruta enviada por el cliente.
        dest = self.root / 'data/ejemplos'
        verificado = data.get('verificado', True)
        v_por = data.get('verificado_por') or 'profesor'
        v_en = data.get('verificado_en') or (datetime.now(timezone.utc).isoformat() if verificado else None)
        req = {'work': titulo, 'composer': compositor}
        nuevo_ejemplo = importar_transcripcion_musicxml(
            req,
            xml_content,
            fuente=fuente,
            titulo=titulo,
            compositor=compositor,
            verificado=verificado,
            verificado_por=v_por,
            verificado_en=v_en,
            rango_compases=compases,
            directorio_destino=dest,
        )
        return {'status': 'ok', 'ejemplo': nuevo_ejemplo}

    def delete_source(self, document_id: str) -> dict:
        from docente_ai.library.service import delete_document as _delete_document
        return _delete_document(self.db, document_id)

    # ── Registro de impartición ──────────────────────────────────────────────

    def _record_folder(self, record: dict) -> Path:
        day = date.fromisoformat(record['session_date'])
        group = next((item for item in read_config(self.db)['groups']
                      if item['id'] == record['group_id']), None)
        group_name = group['name'] if group else record['group_id']
        return (self.knowledge / '03 Diario docente' / str(day.year) /
                f'{day.month:02d}' / day.isoformat() /
                f'{slug(group_name)}--{record["id"][3:11]}')

    def _record_with_archive(self, record: dict) -> dict:
        return {**record, 'archive_path': str(self._record_folder(record))}

    def _write_record_archive(self, record: dict) -> dict:
        folder = self._record_folder(record)
        folder.mkdir(parents=True, exist_ok=True)
        group = next((item for item in read_config(self.db)['groups']
                      if item['id'] == record['group_id']), {})
        feedback = record.get('feedback') or {}
        lines = [
            '# Registro docente', '',
            f"**Fecha:** {record['session_date']}",
            f"**Grupo:** {group.get('name', record['group_id'])}",
            f"**Duración real:** {record['duration_minutes']} minutos", '',
            '## Contenido impartido', '', record['topic'], '',
            '## Notas de la sesión', '', record.get('notes') or 'Sin notas adicionales.', '',
            '## Feedback del profesor', '',
            '### Qué funcionó', '', feedback.get('what_worked') or 'Pendiente de completar.', '',
            '### Qué conviene ajustar', '', feedback.get('what_failed') or 'Pendiente de completar.', '',
            '### Para la próxima sesión', '', feedback.get('next_session_note') or 'Pendiente de completar.', '',
        ]
        target = folder / 'registro-docente.md'
        temporary = target.with_suffix('.tmp')
        temporary.write_text('\n'.join(lines), encoding='utf-8')
        temporary.replace(target)
        if record.get('run_id'):
            run = _get_run(self.db, record['run_id'])
            (folder / 'guia-profesor.md').write_text(render(run), encoding='utf-8')
            try:
                (folder / 'material-alumnado.md').write_text(render_student(run), encoding='utf-8')
            except ValueError:
                pass
            (folder / 'anexo-fuentes.md').write_text(render_sources(run), encoding='utf-8')
        return self._record_with_archive(record)

    def add_record(self, data: dict) -> dict:
        from datetime import date
        group_id = data.get('group_id') or data.get('group')
        raw_date = data.get('session_date') or data.get('date')
        if not raw_date:
            raise ValueError('Indica la fecha de la sesión (session_date: YYYY-MM-DD).')
        session_date = date.fromisoformat(raw_date)
        duration = data.get('duration_minutes') or data.get('duration')
        if duration is None:
            raise ValueError('Indica la duración de la sesión en minutos.')
        topic = data.get('topic', '')
        record = _add_record(self.db, group_id, session_date, int(duration), topic,
                             run_id=data.get('run_id'), notes=data.get('notes', ''),
                             objectives_met=data.get('objectives_met'),
                             activities=data.get('activities'))
        if any(data.get(key, '').strip() for key in
               ('what_worked', 'what_failed', 'next_session_note')):
            record = _add_feedback(self.db, record['id'],
                                   what_worked=data.get('what_worked', ''),
                                   what_failed=data.get('what_failed', ''),
                                   next_session_note=data.get('next_session_note', ''))
        return self._write_record_archive(record)

    def get_record(self, record_id: str) -> dict:
        return self._record_with_archive(_get_record(self.db, record_id))

    def add_progress(self, record_id: str, data: dict) -> dict:
        unit_id = data.get('unit_id') or data.get('unit')
        if not unit_id:
            raise ValueError('Indica el ID de la unidad (unit_id).')
        return self._write_record_archive(
            _add_progress(self.db, record_id, unit_id, note=data.get('note', '')))

    def add_feedback(self, record_id: str, data: dict) -> dict:
        return self._write_record_archive(_add_feedback(
            self.db, record_id,
            what_worked=data.get('what_worked', ''),
            what_failed=data.get('what_failed', ''),
            next_session_note=data.get('next_session_note', '')))

    def list_records(self, group_id: str, limit: int = 10) -> list:
        return [self._record_with_archive(_get_record(self.db, item['id']))
                for item in _list_records(self.db, group_id, limit=limit)]

    def provider_info(self, settings):
        return {'name': PRESETS[settings.provider]['name'], 'provider': settings.provider,
                'indicator': settings.indicator, 'is_remote': settings.is_remote,
                'data_residency': settings.data_residency, 'base_url': settings.base_url,
                'response_format': settings.response_format, 'model': settings.model,
                'remote_confirmed': settings.remote_confirmed, 'consent_scope': settings.consent_scope,
                'reserva': self.reserva_info(settings)}

    def reserva_info(self, settings):
        """Describe el proveedor de reserva configurado (o None) con su destino y su consentimiento."""
        reserva = settings.reserva if settings.is_remote else None
        if reserva is None:
            return None
        return {'name': PRESETS[reserva.provider]['name'], 'provider': reserva.provider, 'model': reserva.model,
                'indicator': reserva.indicator, 'data_residency': reserva.data_residency,
                'response_format': reserva.response_format, 'base_url': reserva.base_url,
                'remote_confirmed': reserva.remote_confirmed, 'consent_scope': reserva.consent_scope,
                'api_key_configured': secret_configured(reserva.secret_name)}

    def confirm_provider(self, data):
        with self.lock:
            configs = {name: generation_settings(self.root / 'config' / name) for name in ('generation.yaml', 'pedagogy.yaml')}
            current = configs['pedagogy.yaml' if data.get('mode') == 'pedagogy' else 'generation.yaml']
            if data.get('target') == 'reserva':
                return self._confirmar_reserva(configs, current, data)
            if data.get('consent_scope') != current.consent_scope or data.get('confirmed') is not True:
                raise ValueError('La confirmación debe ser explícita y corresponder al proveedor actual.')
            if not current.is_remote:
                raise ValueError('La generación local no requiere confirmación de envío remoto.')
            for name, settings in configs.items():
                if settings.consent_scope == current.consent_scope:
                    path = self.root / 'config' / name
                    temporary = path.with_name('.' + name + '.' + uuid4().hex)
                    try:
                        temporary.write_text(yaml.safe_dump({'schema_version': 1, 'generation': asdict(replace(settings, remote_consent=current.consent_scope))}, allow_unicode=True, sort_keys=False))
                        os.replace(temporary, path)
                    finally:
                        temporary.unlink(missing_ok=True)
        return {'ok': True}

    def _confirmar_reserva(self, configs, current, data):
        reserva = current.reserva if current.is_remote else None
        if reserva is None:
            raise ValueError('No hay proveedor de reserva configurado.')
        if data.get('consent_scope') != reserva.consent_scope or data.get('confirmed') is not True:
            raise ValueError('La confirmación debe ser explícita y corresponder al proveedor de reserva actual.')
        for name, settings in configs.items():
            if settings.reserva is not None and settings.reserva.consent_scope == reserva.consent_scope:
                self._escribir_generacion(name, replace(settings, fallback_consent=reserva.consent_scope))
        return {'ok': True}

    def _escribir_generacion(self, name, settings):
        path = self.root / 'config' / name
        temporary = path.with_name('.' + name + '.' + uuid4().hex)
        try:
            temporary.write_text(yaml.safe_dump({'schema_version': 1, 'generation': asdict(settings)},
                                                allow_unicode=True, sort_keys=False))
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def delete_api_key(self):
        with self.lock:
            settings = generation_settings(self.root / 'config/generation.yaml')
            if not settings.is_remote:
                raise ValueError('Selecciona el proveedor remoto cuya clave deseas borrar.')
            delete_secret(settings.secret_name)
        return {'ok': True, 'api_key_configured': secret_configured(settings.secret_name)}

    def save_models(self, data):
        with self.lock:
            if any(j['status'] in ('queued', 'running') for j in self.jobs.values()):
                raise ValueError('Espera a que terminen las tareas antes de cambiar los modelos.')
            folder = self.root / 'config'
            gen_current = generation_settings(folder / 'generation.yaml')
            ped_current = generation_settings(folder / 'pedagogy.yaml')
            rag_current = rag_settings(folder / 'rag.yaml')

            provider = data.get('provider', gen_current.provider)
            gen_model = data.get('generation') or gen_current.model
            api_key = data.get('api_key', '')
            if not isinstance(api_key, str):
                raise ValueError('La clave debe ser texto.')
            rag_model = data.get('embeddings') or rag_current.model

            es_remoto = PRESETS.get(provider, {}).get('transport') == 'openai'
            changes = {'provider': provider, 'model': gen_model, 'base_url': data.get('base_url', '') if provider == 'custom' else '',
                       'data_residency': '', 'response_format': data.get('response_format', ''),
                       'num_ctx': 65536 if es_remoto else 6144}
            # Reserva: solo con un principal remoto; con generación local nada sale del equipo.
            fallback_provider = data.get('fallback_provider', gen_current.fallback_provider)
            fallback_model = data.get('fallback_model', gen_current.fallback_model) if fallback_provider else ''
            if not isinstance(fallback_provider, str) or not isinstance(fallback_model, str):
                raise ValueError('El proveedor y el modelo de reserva deben ser texto.')
            if not es_remoto:
                fallback_provider = fallback_model = ''
            changes.update(fallback_provider=fallback_provider, fallback_model=fallback_model.strip(),
                           fallback_consent=gen_current.fallback_consent if fallback_provider else '')
            fallback_api_key = data.get('fallback_api_key', '')
            if not isinstance(fallback_api_key, str):
                raise ValueError('La clave de reserva debe ser texto.')
            generation = replace(
                gen_current,
                **changes,
                max_output_tokens=(max(gen_current.max_output_tokens, 4096) if es_remoto else min(gen_current.max_output_tokens, 1536)),
            )
            pedagogy = replace(
                ped_current,
                **changes,
                max_output_tokens=(max(ped_current.max_output_tokens, 8192) if es_remoto else min(ped_current.max_output_tokens, 1536)),
            )
            if not generation.is_remote:
                with OllamaGenerator(generation):
                    pass

            rag = replace(rag_current, model=rag_model)
            if rag.model != rag_current.model:
                with self.embedder_factory(rag):
                    pass
            if data.get('delete_api_key'):
                delete_secret(generation.secret_name)
            elif api_key.strip():
                if not generation.is_remote:
                    raise ValueError('Las claves solo se guardan para proveedores remotos.')
                set_secret(generation.secret_name, api_key)
            if fallback_api_key.strip():
                if generation.reserva is None:
                    raise ValueError('Elige el proveedor de reserva antes de guardar su clave.')
                set_secret(generation.reserva.secret_name, fallback_api_key)
            files = {'generation.yaml': {'schema_version': 1, 'generation': asdict(generation)},
                     'pedagogy.yaml': {'schema_version': 1, 'generation': asdict(pedagogy)},
                     'rag.yaml': {'schema_version': 1, 'embeddings': asdict(rag)}}
            originals = {name: (folder/name).read_bytes() for name in files}
            changed = []
            try:
                for name, content in files.items():
                    path = folder/name
                    temporary = folder/('.' + name + '.' + uuid4().hex)
                    try:
                        temporary.write_text(yaml.safe_dump(content, allow_unicode=True, sort_keys=False))
                        os.replace(temporary, path)
                        changed.append(name)
                    finally:
                        temporary.unlink(missing_ok=True)
            except OSError:
                for name in changed:
                    (folder/name).write_bytes(originals[name])
                raise
        return {'ok': True}

    def submit(self, title, operation, *, key=None, cancellable=False):
        with self.lock:
            if key:
                for job in self.jobs.values():
                    if job.get('key') == key and job['status'] in ('queued', 'running'):
                        return {'job_id': job['id']}
            if sum(j['status'] in ('queued', 'running') for j in self.jobs.values()) >= 8:
                raise ValueError('Ya hay varias tareas pendientes. Espera a que termine una.')
            # Keep a bounded, refresh-safe set of job notifications; the result lives in SQLite.
            completed = [k for k, j in self.jobs.items() if j['status'] in ('done', 'failed', 'cancelled')]
            for old_id in completed[:-40]:
                del self.jobs[old_id]
                self.live_jobs.pop(old_id, None)
            identifier = uuid4().hex
            self.jobs[identifier] = {'id': identifier, 'key': key, 'title': title, 'status': 'queued',
                                     'result': None, 'error': None, 'cancellable': cancellable}
            live = {'events': deque(maxlen=1024), 'sequence': 0, 'text': '', 'attempt': 0}
            live['control'] = LiveExecution(lambda event, **data: self.publish_job(identifier, event, data))
            self.live_jobs[identifier] = live
        self.publish_job(identifier, 'stage', {'message': title})
        def work():
            execution = live['control']
            try:
                with execution.activate():
                    with self.lock:
                        self.jobs[identifier]['status'] = 'running'
                    result = operation()
                    execution.check()
                    with self.lock:
                        self.jobs[identifier].update(status='done', result=result)
            except GenerationCancelled:
                with self.lock:
                    self.jobs[identifier].update(status='cancelled', error='Consulta cancelada.',
                        result={'run_id': execution.run_id, 'status': 'cancelled'})
            except Exception as exc:
                with self.lock:
                    self.jobs[identifier].update(status='failed', error=str(exc))
            finally:
                with execution.lock:
                    execution.finished = True
                    execution.aborters.clear()
                with self.lock:
                    terminal = deepcopy(self.jobs[identifier])
                self.publish_job(identifier, 'terminal', terminal)
        future = self.pool.submit(work)
        with self.lock:
            live['future'] = future
        return {'job_id': identifier}

    def publish_job(self, identifier, event, data):
        with self.lock:
            live = self.live_jobs[identifier]
            if event != 'terminal' and self.jobs[identifier]['status'] in ('done', 'failed', 'cancelled'):
                return
            if event == 'stage':
                self.jobs[identifier]['title'] = data['message']
            if event == 'attempt':
                live['text'], live['attempt'] = '', data['attempt']
            if event == 'token':
                # Solo RAM: jamás se presenta como resultado validado ni se escribe en SQLite.
                live['text'] = (live['text'] + data['text'])[:100_000]
            if event == 'terminal': live['text'] = ''
            live['sequence'] += 1
            live['events'].append({'id': live['sequence'], 'event': event, 'data': deepcopy(data)})

    def job_events(self, identifier, after=0):
        with self.lock:
            if identifier not in self.jobs:
                return None
            live, job = self.live_jobs[identifier], self.jobs[identifier]
            if after > live['sequence'] or (live['events'] and after < live['events'][0]['id'] - 1):
                return [{'id': live['sequence'], 'event': 'snapshot', 'data': {
                    **deepcopy(job), 'text': live['text'], 'attempt': live['attempt']}}]
            events = [deepcopy(item) for item in live['events'] if item['id'] > after]
            if not events and job['status'] in ('done', 'failed', 'cancelled'):
                return [{'id': live['sequence'], 'event': 'terminal', 'data': deepcopy(job)}]
            return events

    def cancel_job(self, identifier):
        with self.lock:
            job = self.jobs.get(identifier)
            if job is None: return None
            if not job['cancellable']:
                raise ValueError('Esta tarea no admite cancelación.')
            control = self.live_jobs[identifier]['control']
        accepted = control.cancel()
        if accepted:
            future = self.live_jobs[identifier].get('future')
            if future and future.cancel():
                with control.lock:
                    control.finished = True
                with self.lock:
                    job.update(status='cancelled', error='Consulta cancelada.',
                               result={'run_id': None, 'status': 'cancelled'})
                    terminal = deepcopy(job)
                self.publish_job(identifier, 'terminal', terminal)
            else:
                self.publish_job(identifier, 'stage', {'message': 'Cancelando consulta…'})
        return {'accepted': accepted, 'status': 'cancelling' if accepted else job['status']}

    def job_list(self):
        with self.lock:
            return deepcopy(list(self.jobs.values()))

    def reveal(self):
        if sys.platform != 'darwin':
            raise ValueError(f'Abre esta carpeta en tu explorador: {self.knowledge}')
        subprocess.run(['open', str(self.knowledge)], check=True)
        return {'ok': True}

    def reveal_diary(self):
        folder = self.knowledge / '03 Diario docente'
        folder.mkdir(exist_ok=True)
        if sys.platform != 'darwin':
            raise ValueError(f'Abre esta carpeta en tu explorador: {folder}')
        subprocess.run(['open', str(folder)], check=True)
        return {'ok': True}

    def reveal_record(self, record_id: str):
        record = _get_record(self.db, record_id)
        folder = self._record_folder(record)
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform != 'darwin':
            raise ValueError(f'Abre esta carpeta en tu explorador: {folder}')
        subprocess.run(['open', str(folder)], check=True)
        return {'ok': True}

    def calendar_ics(self, *, group_id=None, reminder_minutes=15):
        from docente_ai.teaching.calendar import to_ical
        config = read_config(self.db)
        return to_ical(config, group_id=group_id, reminder_minutes=reminder_minutes)

    def music_capabilities(self) -> dict:
        from docente_ai.music import ntam_available, fluidsynth_available, get_ntam_info
        return {
            "fluidsynth": fluidsynth_available(),
            "ntam": ntam_available(),
            "ntam_info": get_ntam_info(),
        }

    def calculate_tetrachords(self, data: dict) -> dict:
        from docente_ai.music import generar_tetracordos
        base = data.get("base", "E4")
        direccion = data.get("direccion", "descendente")
        sistema = data.get("sistema", "temperado")
        return generar_tetracordos(base=base, direccion=direccion, sistema=sistema)

    def export_score_wav(self, score_id: str, soundfont: str | None = None) -> bytes:
        from docente_ai.music import fluidsynth_available, export_midi_to_wav, get_music21
        from docente_ai.teaching.ejemplos import get_ejemplo
        import tempfile

        # 0. Ejemplos de teoría microtonal: síntesis con frecuencias exactas en Hz
        if "teoria-tetracordo" in score_id.lower() or "tetracordo" in score_id.lower():
            from docente_ai.music.greek import sintetizar_tetracordos_wav
            ej = get_ejemplo(score_id, directory=self.root / "data/ejemplos") or get_ejemplo(
                score_id, directory=self.root / "config/ejemplos"
            ) or get_ejemplo(score_id)
            freqs = (ej or {}).get("frecuencias_hz")
            return sintetizar_tetracordos_wav(freqs)

        if not fluidsynth_available():
            raise ValueError("FluidSynth no está disponible en este sistema.")

        ej = get_ejemplo(score_id, directory=self.root / "data/ejemplos") or get_ejemplo(
            score_id, directory=self.root / "config/ejemplos"
        ) or get_ejemplo(score_id)
        if not ej or not ej.get("archivo_path"):
            raise ValueError(f"Ejemplo {score_id} no encontrado o sin archivo asociado.")

        if ej.get("exportable") is False or ej.get("licencia") == "licencia no especificada: uso docente con atribución":
            raise ValueError("Esta partitura tiene licencia no especificada y no puede exportarse fuera del material de clase.")

        archivo_path = Path(ej["archivo_path"])
        if not archivo_path.is_file():
            raise ValueError(f"Archivo de partitura no encontrado: {archivo_path}")

        m21 = get_music21()
        score = m21.converter.parse(str(archivo_path))

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_midi = Path(tmpdir) / "output.mid"
            tmp_wav = Path(tmpdir) / "output.wav"
            score.write("midi", fp=str(tmp_midi))
            export_midi_to_wav(tmp_midi, tmp_wav, soundfont_path=soundfont)
            if not tmp_wav.is_file():
                raise RuntimeError("Error al generar el archivo WAV con FluidSynth.")
            return tmp_wav.read_bytes()

    def get_allowed_score_roots(self) -> list[Path]:
        """Devuelve las rutas autorizadas del sistema para partituras seguras."""
        from docente_ai.music.lazy import get_music21
        roots: list[Path] = []
        # 1. Catálogo local data/ejemplos/ y config/ejemplos/
        for p in (self.root / "data/ejemplos", self.root / "config/ejemplos", Path("data/ejemplos"), Path("config/ejemplos")):
            if p.exists():
                roots.append(p.resolve())

        # 2. Carpeta de partituras del profesor
        for p in (self.knowledge / "Partituras", self.root / "config/partituras", Path("config/partituras")):
            if p.exists():
                roots.append(p.resolve())

        # 3. Caché de JRP y HfM Weimar
        for p in (
            self.root / "data/cache/partituras/jrp",
            self.root / "data/cache/jrp",
            self.root / "data/cache/partituras/hfm_weimar",
            self.root / "data/cache/hfm_weimar",
        ):
            roots.append(p.resolve())

        # 4. Corpus de music21
        try:
            m21 = get_music21()
            corpus_root = Path(m21.corpus.__file__).parent.resolve()
            roots.append(corpus_root)
        except Exception:
            pass

        return roots

    def resolve_score_path(self, score_id: str, run_id: str | None = None) -> Path:
        """Resuelve el identificador de un candidato o ejemplo a una ruta de archivo validada y segura."""
        if not isinstance(score_id, str) or not score_id.strip():
            raise ValueError("Se requiere el identificador del candidato o ejemplo del catálogo.")

        score_id = score_id.strip()
        allowed_roots = self.get_allowed_score_roots()

        resolved_path: Path | None = None

        # 0a. Repertorio real del catálogo (rep:<archivo del corpus>), validado contra el índice
        if score_id.startswith("rep:"):
            from docente_ai.music.repertorio import ruta_archivo
            ruta_rep = ruta_archivo(score_id)
            if ruta_rep is None:
                raise FileNotFoundError(f"Obra no presente en el catálogo de repertorio: {score_id}")
            resolved_path = ruta_rep

        # 0. Teoría calculable (ej. tetracordos griegos)
        if score_id == "teoria-tetracordos-tres-generos" or "tetracordos" in score_id.lower():
            from docente_ai.music.greek import asegurar_archivo_partitura_tres_generos
            fname = asegurar_archivo_partitura_tres_generos()
            for base_dir in (self.root / "data/ejemplos", self.root / "config/ejemplos", Path("data/ejemplos"), Path("config/ejemplos")):
                c = (base_dir / fname).resolve()
                if c.is_file():
                    resolved_path = c
                    break

        # 1. Catálogo de ejemplos locales (data/ejemplos/ y config/ejemplos/)
        if not resolved_path:
            from docente_ai.teaching.ejemplos import get_ejemplo
            ej = get_ejemplo(score_id, directory=self.root / "data/ejemplos") or get_ejemplo(
                score_id, directory=self.root / "config/ejemplos"
            )
            if ej and ej.get("archivo_path"):
                resolved_path = Path(ej["archivo_path"])
            else:
                for base_dir in (self.root / "data/ejemplos", self.root / "config/ejemplos"):
                    for ext in (".musicxml", ".xml", ".mei"):
                        cand_file = (base_dir / f"{score_id}{ext}").resolve()
                        if cand_file.is_file():
                            resolved_path = cand_file
                            break
                    if resolved_path:
                        break

        # 2. Propuesta específica por run_id si se especificó
        if not resolved_path and run_id:
            try:
                from docente_ai.generation.service import get_run
                run_data = get_run(self.db, run_id)
                resolved_reqs = run_data.get("result", {}).get("resolved_music_requests", [])
                for req in resolved_reqs:
                    for cand in req.get("candidatos", []):
                        if cand.get("id") == score_id and (cand.get("path") or cand.get("archivo")):
                            resolved_path = Path(cand.get("path") or cand.get("archivo"))
                            break
                    if resolved_path:
                        break
                    cand_ej = req.get("ejemplo")
                    if cand_ej and cand_ej.get("id") == score_id:
                        f_cand = cand_ej.get("archivo_path") or cand_ej.get("archivo")
                        if f_cand:
                            resolved_path = Path(f_cand)
                            break
            except Exception:
                pass

        # 3. Propuestas recientes en la base de datos
        if not resolved_path:
            try:
                from docente_ai.generation.service import list_runs, get_run
                for r_meta in list_runs(self.db, limit=20):
                    r_full = get_run(self.db, r_meta["id"])
                    resolved_reqs = (r_full.get("result") or {}).get("resolved_music_requests", [])
                    for req in resolved_reqs:
                        for cand in req.get("candidatos", []):
                            if cand.get("id") == score_id and cand.get("path"):
                                resolved_path = Path(cand["path"])
                                break
                        if resolved_path:
                            break
                    if resolved_path:
                        break
            except Exception:
                pass

        # 4. Carpeta de partituras del profesor (prefijo local- o nombre de archivo directo)
        if not resolved_path:
            clean_name = score_id[6:] if score_id.startswith("local-") else score_id
            for base_dir in (self.knowledge / "Partituras", self.root / "config/partituras"):
                candidate = (base_dir / clean_name).resolve()
                if candidate.is_file():
                    resolved_path = candidate
                    break

        # 5. Caché de JRP (prefijo jrp-, ID de ejemplo en ficha o nombre de archivo)
        if not resolved_path:
            clean_jrp = score_id[4:] if score_id.startswith("jrp-") else score_id
            for cache_dir in (self.root / "data/cache/partituras/jrp", self.root / "data/cache/jrp"):
                if cache_dir.is_dir():
                    for f in cache_dir.iterdir():
                        if f.is_file():
                            cand_id = f"jrp-{f.stem}".replace(".", "-")
                            cand_id_lower = cand_id.lower()
                            score_id_lower = score_id.lower()
                            clean_lower = clean_jrp.lower()
                            if (
                                cand_id == score_id
                                or cand_id_lower == score_id_lower
                                or f.stem.lower() == clean_lower
                                or f.name.lower() == clean_lower
                                or f.stem.lower().startswith(clean_lower)
                                or clean_lower in f.stem.lower()
                            ):
                                resolved_path = f.resolve()
                                break
                    if resolved_path:
                        break

            # Si aún no se resolvió, buscar si coincide con un ID en fichas
            if not resolved_path:
                try:
                    from docente_ai.teaching.fichas import load_all_fichas
                    for ficha in load_all_fichas():
                        for ej in ficha.get("ejemplos_musicales", []):
                            if ej.get("id") == score_id or ej.get("id", "").lower() == score_id.lower():
                                fname = Path(ej["archivo"]).name
                                for cache_dir in (self.root / "data/cache/partituras/jrp", self.root / "data/cache/jrp"):
                                    cand_file = cache_dir / fname
                                    if cand_file.is_file():
                                        resolved_path = cand_file.resolve()
                                        break
                                if resolved_path:
                                    break
                        if resolved_path:
                            break
                except Exception:
                    pass

        # 6. Caché de HfM Weimar (prefijo hfm-weimar- o hfm-)
        if not resolved_path:
            clean_hfm = score_id
            for prefix in ("hfm-weimar-", "hfm-"):
                if clean_hfm.startswith(prefix):
                    clean_hfm = clean_hfm[len(prefix):]
                    break
            for cache_dir in (
                self.root / "data/cache/partituras/hfm_weimar",
                self.root / "data/cache/hfm_weimar",
            ):
                if cache_dir.is_dir():
                    for f in cache_dir.iterdir():
                        if f.is_file():
                            cand_id = f"hfm-weimar-{f.stem}".replace(".", "-").replace(" ", "-")
                            cand_id_short = f"hfm-{f.stem}".replace(".", "-").replace(" ", "-")
                            if (
                                cand_id == score_id
                                or cand_id_short == score_id
                                or f.stem == clean_hfm
                                or f.name == clean_hfm
                                or f.stem == score_id
                            ):
                                resolved_path = f.resolve()
                                break
                    if resolved_path:
                        break

        # 7. Corpus de music21 (prefijo m21- o identificador de corpus)
        if not resolved_path:
            try:
                from docente_ai.music.lazy import get_music21
                m21 = get_music21()
                clean_m21 = score_id[4:] if score_id.startswith("m21-") else score_id
                for p in m21.corpus.getCorePaths():
                    cand_id = f"m21-{p.stem}".replace(" ", "-").replace(".", "-")
                    if cand_id == score_id or p.stem == clean_m21 or p.stem == score_id:
                        resolved_path = p.resolve()
                        break
            except Exception:
                pass

        # 8. Partitura calculada de teoría musical (tetracordos en los tres géneros)
        if not resolved_path:
            if "teoria-tetracordo" in score_id.lower() or "tetracordo" in score_id.lower():
                try:
                    from docente_ai.music.greek import asegurar_archivo_partitura_tres_generos
                    fname = asegurar_archivo_partitura_tres_generos()
                    for cand in (self.root / "data/ejemplos" / fname, self.root / "config/ejemplos" / fname):
                        if cand.is_file():
                            resolved_path = cand.resolve()
                            break
                except Exception:
                    pass

        if not resolved_path:
            # Si se proporcionó una ruta que existe en el sistema de archivos
            try_direct = (self.root / score_id).resolve()
            if try_direct.is_file():
                resolved_path = try_direct

        if not resolved_path or not resolved_path.is_file():
            raise FileNotFoundError(f"Partitura no encontrada para el identificador: {score_id}")

        # Comprobación de seguridad: la ruta real tras resolver symlinks debe ser relativa a allowed_roots
        real_path = resolved_path.resolve()
        is_safe = any(real_path.is_relative_to(root) for root in allowed_roots)
        if not is_safe:
            raise PermissionError(
                f"Acceso denegado: el archivo {real_path} no está dentro de los directorios de partituras permitidos."
            )

        return real_path

    def render_score_svg(
        self,
        file_path: str,
        start_measure: int = 1,
        end_measure: int = 8,
        highlight_voice: str | None = None,
    ) -> str:
        """Renderiza un SVG usando Verovio y recortando al rango de compases indicado.

        Para archivos Humdrum (.krn) y MEI (.mei), carga el archivo directamente en Verovio
        y recorta con su propia selección de compases (tk.select con measureRange), conservando
        los nombres originales de las voces y omitiendo cualquier conversión por music21.
        Para MusicXML, elimina indicaciones metronómicas antes de renderizar.
        """
        import re
        import tempfile
        import verovio

        p = Path(file_path)
        if not p.is_file():
            raise FileNotFoundError(f"Partitura no encontrada: {file_path}")

        data_dir = Path(verovio.__file__).parent / "data"
        tk = verovio.toolkit(False)
        if data_dir.is_dir():
            tk.setResourcePath(str(data_dir))

        tk.setOptions({
            "pageWidth": 1800,
            "pageHeight": max(25000, end_measure * 2200),
            "scale": 38,
            "adjustPageHeight": True,
            "breaks": "auto",
        })

        ext = p.suffix.lower()
        if ext in (".krn", ".mei"):
            if not tk.loadFile(str(p)):
                raise ValueError(f"Verovio no pudo cargar la partitura: {file_path}")
            tk.select({"measureRange": f"{start_measure}-{end_measure}"})
            tk.redoLayout()
        else:
            from docente_ai.music import get_music21, slice_measures

            m21 = get_music21()
            try:
                score = m21.converter.parse(str(p))
                if isinstance(score, m21.stream.Opus):
                    score = score.mergeScores()
            except Exception as exc:
                raise ValueError(f"No se pudo cargar la partitura para análisis: {exc}") from exc

            recorte = slice_measures(score, start_measure, end_measure)
            from docente_ai.music.repertorio import letra_no_fiable
            if letra_no_fiable(p):
                for nota in recorte.recurse().notes:
                    nota.lyrics = []
            for el in list(recorte.recurse().getElementsByClass("MetronomeMark")):
                if el.activeSite:
                    el.activeSite.remove(el)
            for el in list(recorte.recurse().getElementsByClass("TempoIndication")):
                if el.activeSite:
                    el.activeSite.remove(el)

            with tempfile.TemporaryDirectory() as tmpdir:
                xml_path = Path(tmpdir) / "slice.musicxml"
                recorte.write("musicxml", fp=str(xml_path))
                xml_content = xml_path.read_text(encoding="utf-8")
                xml_content = re.sub(r"<metronome>[\s\S]*?</metronome>", "", xml_content)
                xml_content = re.sub(r'<sound[^>]*tempo="[^"]*"[^>]*/>', "", xml_content)

                xml_content = normalizar_musicxml_notacion_griega(xml_content)

            tk.loadData(xml_content)

        if tk.getPageCount() < 1:
            return ""

        svg = tk.renderToSVG(1)

        # Eliminar cualquier indicación metronómica residual que pudiera existir en el SVG
        svg = re.sub(
            r'<g [^>]*class="tempo"[^>]*>[\s\S]*?(?:=\s*\d+|\b\d+\s*=\s*\d+)[\s\S]*?</g>',
            "",
            svg,
        )

        hl_target = (highlight_voice or "tenor").strip().lower() if highlight_voice else "tenor"
        target_staff_n = None
        sin_resaltado = hl_target in ("ninguna", "none", "")

        try:
            if sin_resaltado:
                raise LookupError
            mei = tk.getMEI()
            for m in re.finditer(r'<staffDef[^>]+n="([^"]+)"[^>]*>([\s\S]*?)</staffDef>', mei):
                st_n = m.group(1)
                labels = re.findall(r"<label[^>]*>([\s\S]*?)</label>", m.group(2))
                lbl_str = " ".join(labels).lower()
                if re.search(r"(?<!contra)\b" + re.escape(hl_target) + r"\b", lbl_str):
                    target_staff_n = st_n
                    break
        except Exception:
            pass

        if not target_staff_n and ext == ".krn" and not sin_resaltado:
            try:
                krn_txt = p.read_text(encoding="utf-8", errors="ignore")
                m_st = re.search(
                    r'\*staff(\d+)[^\n]*\n[^\n]*\*I\"[^\n]*(?<!contra)\b' + re.escape(hl_target) + r'\b',
                    krn_txt,
                    re.IGNORECASE,
                )
                if m_st:
                    target_staff_n = m_st.group(1)
            except Exception:
                pass

        if not target_staff_n and hl_target == "tenor" and not sin_resaltado:
            target_staff_n = "3"

        if target_staff_n:
            idx_staff = int(target_staff_n) - 1

            def mark_staves(match):
                block = match.group(0)
                staves = list(re.finditer(r'<g (id="[^"]+") class="staff"', block))
                if len(staves) > idx_staff:
                    target = staves[idx_staff]
                    span = target.span()
                    repl = target.group(0).replace('class="staff"', 'class="staff cantus-firmus-highlight"')
                    block = block[: span[0]] + repl + block[span[1] :]
                return block

            svg = re.sub(
                r'<g [^>]*class="[^"]*measure[^"]*"[\s\S]*?(?=(?:<g [^>]*class="[^"]*measure[^"]*"|</g>\s*</svg>))',
                mark_staves,
                svg,
            )

            css = (
                '<style type="text/css">\n'
                '  g.staff.cantus-firmus-highlight {\n'
                '    color: #d97706 !important;\n'
                '  }\n'
                '  g.staff.cantus-firmus-highlight path.staffLine {\n'
                '    stroke: #d97706 !important;\n'
                '    stroke-width: 14 !important;\n'
                '  }\n'
                '  g.staff.cantus-firmus-highlight use,\n'
                '  g.staff.cantus-firmus-highlight path:not(.staffLine) {\n'
                '    fill: #f59e0b !important;\n'
                '    stroke: #f59e0b !important;\n'
                '  }\n'
                '  g.staff.cantus-firmus-highlight text {\n'
                '    fill: #d97706 !important;\n'
                '  }\n'
                '</style>\n'
            )
            if "</desc>" in svg:
                svg = svg.replace("</desc>", "</desc>\n" + css)
            elif "<defs>" in svg:
                svg = svg.replace("<defs>", css + "<defs>")
            else:
                svg = re.sub(r"(<svg[^>]*>)", r"\1\n" + css, svg, count=1)

        # Si la partitura incluye indicaciones direction sobre las notas (como notación griega histórica),
        # aplicar estilo tipográfico destacado nativo sin translate fijo
        greek_dir_css = (
            '<style type="text/css">\n'
            '  g.dir text, g.dir tspan {\n'
            '    font-family: var(--sans, sans-serif) !important;\n'
            '    font-weight: 700 !important;\n'
            '    fill: #1e3a8a !important;\n'
            '  }\n'
            '</style>\n'
        )
        if "</desc>" in svg:
            svg = svg.replace("</desc>", "</desc>\n" + greek_dir_css)
        elif "<defs>" in svg:
            svg = svg.replace("<defs>", greek_dir_css + "<defs>")
        else:
            svg = re.sub(r"(<svg[^>]*>)", r"\1\n" + greek_dir_css, svg, count=1)

        return svg

    def render_score_midi(self, file_path: str, start_measure: int = 1, end_measure: int = 8) -> str:
        """Genera el MIDI base64 real mediante Verovio para el rango de compases elegido."""
        import tempfile
        import verovio

        p = Path(file_path)
        if not p.is_file():
            raise FileNotFoundError(f"Partitura no encontrada: {file_path}")

        data_dir = Path(verovio.__file__).parent / "data"
        tk = verovio.toolkit(False)
        if data_dir.is_dir():
            tk.setResourcePath(str(data_dir))

        ext = p.suffix.lower()
        if ext in (".krn", ".mei"):
            if not tk.loadFile(str(p)):
                raise ValueError(f"Verovio no pudo cargar la partitura: {file_path}")
            tk.select({"measureRange": f"{start_measure}-{end_measure}"})
            return tk.renderToMIDI()

        from docente_ai.music import get_music21, slice_measures

        m21 = get_music21()
        try:
            score = m21.converter.parse(str(p))
            if isinstance(score, m21.stream.Opus):
                score = score.mergeScores()
        except Exception as exc:
            raise ValueError(f"No se pudo cargar la partitura para análisis: {exc}") from exc

        recorte = slice_measures(score, start_measure, end_measure)
        with tempfile.TemporaryDirectory() as tmpdir:
            xml_path = Path(tmpdir) / "slice.musicxml"
            recorte.write("musicxml", fp=str(xml_path))
            xml_content = xml_path.read_text(encoding="utf-8")

        tk.loadData(xml_content)
        return tk.renderToMIDI()

    def render_score_pianoroll(
        self,
        file_path: str,
        start_measure: int = 1,
        end_measure: int = 8,
        highlight_voice: str | None = None,
    ) -> str:
        """Renderiza un Piano Roll SVG real recortado al rango de compases indicado."""
        from docente_ai.music import render_pianoroll_svg
        p = Path(file_path)
        if not p.is_file():
            raise FileNotFoundError(f"Partitura no encontrada: {file_path}")
        return render_pianoroll_svg(
            p,
            start_measure=start_measure,
            end_measure=end_measure,
            highlight_voice=highlight_voice,
        )

    def descargar_ejemplos_ficha(self, ficha_id_o_run_id: str) -> dict[str, Any]:
        """Descarga o recupera de caché los ejemplos musicales del JRP definidos en una ficha."""
        from docente_ai.teaching.fichas import get_ficha, get_ficha_for_run
        from docente_ai.teaching.score_parser import parse_score_file
        import httpx

        ficha = None
        run_obj = None
        if ficha_id_o_run_id.startswith("run_") or (len(ficha_id_o_run_id) == 36 and "-" in ficha_id_o_run_id):
            try:
                run_obj = _get_run(self.db, ficha_id_o_run_id)
                ficha = (run_obj.get("ficha") if run_obj else None) or (get_ficha_for_run(run_obj) if run_obj else None)
            except Exception:
                pass
        if not ficha:
            ficha = get_ficha(ficha_id_o_run_id)
        if not ficha:
            raise ValueError(f"Ficha o propuesta no encontrada: {ficha_id_o_run_id}")

        ejemplos_def = ficha.get("ejemplos_musicales", [])
        if not ejemplos_def:
            return {"ejemplos": [], "total": 0}

        dest_dir = self.root / "data/cache/partituras/jrp"
        dest_dir.mkdir(parents=True, exist_ok=True)

        descargados = []
        for item in ejemplos_def:
            fname = Path(item["archivo"]).name
            target = dest_dir / fname
            if not target.is_file():
                repo_cache = Path("data/cache/partituras/jrp") / fname
                if repo_cache.is_file():
                    target.write_bytes(repo_cache.read_bytes())
                else:
                    try:
                        with httpx.Client(timeout=10.0) as client:
                            resp = client.get(item["url"])
                            if resp.status_code == 200:
                                target.write_bytes(resp.content)
                    except Exception:
                        pass

            meta = {}
            if target.is_file():
                try:
                    meta = parse_score_file(target)
                except Exception:
                    meta = {}

            ej_info = {
                "id": item["id"],
                "cand_id": f"jrp-{target.stem}".replace(".", "-"),
                "titulo": item.get("titulo") or meta.get("titulo") or target.stem,
                "compositor": item.get("compositor") or meta.get("compositor", ""),
                "categoria": item.get("categoria", ""),
                "seccion_caja": item.get("seccion_caja", ""),
                "archivo": str(target.relative_to(self.root)),
                "path": str(target.relative_to(self.root)),
                "url": item.get("url", ""),
                "licencia": item.get("licencia", "CC BY-NC 4.0"),
                "atribucion": item.get("atribucion", "Josquin Research Project (CC BY-NC 4.0)"),
                "verificado": False,
                "compases_defecto": item.get("compases_defecto", [1, 12]),
                "voz_destacada": item.get("voz_destacada", ""),
                "voces": meta.get("voces", []),
                "compases": meta.get("compases", 12),
            }
            descargados.append(ej_info)

        return {"ejemplos": descargados, "total": len(descargados), "ficha_id": ficha.get("id")}


