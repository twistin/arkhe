"""Presets declarativos: destino, residencia y capacidades de generación."""

PRESETS = {
    'ollama': {'name': 'Ollama', 'transport': 'ollama', 'streaming': True, 'base_url': '', 'data_residency': 'local',
               'secret_name': '', 'response_format': 'json_schema', 'models': {}},
    'deepseek': {'name': 'DeepSeek', 'transport': 'openai', 'streaming': True, 'base_url': 'https://api.deepseek.com',
                 'data_residency': 'fuera-ue', 'secret_name': 'deepseek_api_key', 'response_format': 'json_object',
                 'models': {'deepseek-flash': 'json_object', 'deepseek-v4-pro': 'json_object'}},
    'mistral': {'name': 'Mistral', 'transport': 'openai', 'streaming': True, 'base_url': 'https://api.eu.mistral.ai/v1',
                'data_residency': 'ue', 'secret_name': 'mistral_api_key', 'response_format': 'json_schema',
                'models': {'mistral-small-latest': 'json_schema', 'mistral-large-latest': 'json_schema'}},
    'gemini': {'name': 'Gemini', 'transport': 'openai', 'streaming': False,
               'base_url': 'https://generativelanguage.googleapis.com/v1beta/openai',
               'data_residency': 'desconocida', 'secret_name': 'gemini_api_key', 'response_format': 'json_object',
               'models': {'gemini-3.8-flash': 'json_object', 'gemini-3.6-flash': 'json_object', 'gemini-3.5-flash': 'json_object'}},
    'custom': {'name': 'Endpoint personalizado', 'transport': 'openai', 'streaming': False, 'base_url': '',
               'data_residency': 'desconocida', 'secret_name': 'custom_api_key', 'response_format': 'none', 'models': {}},
}

RESIDENCY_LABELS = {'local': 'local', 'ue': 'UE', 'fuera-ue': 'fuera de la UE', 'desconocida': 'residencia desconocida'}
