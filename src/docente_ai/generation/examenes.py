"""Encargos de exámenes documentales para revisión docente."""

MODALIDADES = {
    'desarrollo': 'preguntas de desarrollo, con criterios de corrección y una respuesta orientativa amplia',
    'corta': 'preguntas de respuesta corta, con una respuesta esperada breve y precisa',
    'test': 'preguntas tipo test, cada una con cuatro opciones A, B, C y D y exactamente una correcta; evita opciones ambiguas',
}


def encargo_examen(tema, modalidad, cantidad):
    if modalidad not in MODALIDADES:
        raise ValueError('Elige desarrollo, respuesta corta o test.')
    if isinstance(cantidad, bool) or not isinstance(cantidad, (str, int)):
        raise ValueError('El número de preguntas debe estar entre 1 y 10.')
    try:
        numero = int(cantidad)
    except (ValueError, TypeError):
        raise ValueError('El número de preguntas debe estar entre 1 y 10.') from None
    if not 1 <= numero <= 10:
        raise ValueError('El número de preguntas debe estar entre 1 y 10.')
    return (
        f'Prepara un borrador de examen sobre: {tema}\n'
        f'Modalidad: {MODALIDADES[modalidad]}. Número de preguntas: {numero}.\n'
        'Organiza el texto en dos secciones: «Examen para el alumnado», con las preguntas '
        'numeradas sin revelar soluciones, y «Solucionario para el profesor», con respuestas '
        'y criterios de corrección numerados de forma correspondiente. '
        'Usa exclusivamente las fuentes autorizadas y vincula las respuestas a sus citas. '
        'Las preguntas son propuestas de IA, no citas del autor. No inventes respaldo documental. '
        'Si las fuentes no bastan, indícalo y no completes preguntas sin respaldo. '
        'Respeta el contrato JSON de respuesta; presenta ambas secciones dentro de los textos '
        'de claims, con evidence válida. El profesor debe revisar el examen antes de distribuirlo.'
    )
