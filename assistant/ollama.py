import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


OLLAMA_BASE_URL = os.environ.get('OLLAMA_BASE_URL', 'http://127.0.0.1:11434').rstrip('/')
OLLAMA_TIMEOUT = 180


class OllamaServiceError(Exception):
    """Raised when the local Ollama API cannot provide a usable response."""


def _request(path, payload=None):
    data = None if payload is None else json.dumps(payload).encode('utf-8')
    request = Request(
        f'{OLLAMA_BASE_URL}{path}',
        data=data,
        headers={'Content-Type': 'application/json'},
        method='GET' if payload is None else 'POST',
    )
    try:
        with urlopen(request, timeout=OLLAMA_TIMEOUT) as response:
            result = json.loads(response.read().decode('utf-8'))
    except HTTPError as exc:
        details = exc.read().decode('utf-8', errors='replace')[:500]
        raise OllamaServiceError(
            f'Ollama returned HTTP {exc.code}: {details or exc.reason}'
        ) from exc
    except TimeoutError as exc:
        raise OllamaServiceError(
            f'Ollama did not respond within {OLLAMA_TIMEOUT} seconds.'
        ) from exc
    except (URLError, OSError) as exc:
        raise OllamaServiceError(
            'Could not connect to Ollama. Start Ollama and check its address '
            f'({OLLAMA_BASE_URL}).'
        ) from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise OllamaServiceError('Ollama returned an unreadable response.') from exc
    if not isinstance(result, dict):
        raise OllamaServiceError('Ollama returned an unexpected response.')
    return result


def list_models():
    result = _request('/api/tags')
    models = result.get('models')
    if not isinstance(models, list):
        raise OllamaServiceError('Ollama did not return its installed model list.')
    return [
        model['name']
        for model in models
        if isinstance(model, dict) and isinstance(model.get('name'), str)
    ]


def chat(model, messages, *, format=None):
    payload = {'model': model, 'messages': messages, 'stream': False}
    if format is not None:
        payload['format'] = format
    result = _request(
        '/api/chat',
        payload,
    )
    message = result.get('message')
    if not isinstance(message, dict) or not isinstance(message.get('content'), str):
        raise OllamaServiceError('Ollama returned an empty or invalid chat response.')
    return message['content'].strip()
