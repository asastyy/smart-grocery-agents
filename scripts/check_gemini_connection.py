"""Check the configured Gemini model with one API request and no fallback."""
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/openai/'


def check_connection():
    from openai import OpenAI

    api_key = os.getenv('LLM_API_KEY', '').strip()
    model = os.getenv('LLM_MODEL', '').strip()
    base_url = os.getenv('LLM_BASE_URL', '').strip() or GEMINI_URL
    if not api_key or not model.startswith('gemini-'):
        raise ValueError('Configure the Gemini API key and model')
    if base_url.rstrip('/') != GEMINI_URL.rstrip('/'):
        raise ValueError('This checker requires the official Gemini endpoint')
    with OpenAI(api_key=api_key, base_url=base_url, timeout=20.0, max_retries=0) as client:
        response = client.chat.completions.create(
            model=model,
            messages=[{'role': 'user', 'content': 'Reply with OK.'}],
        )
    if not response.choices or not response.choices[0].message.content:
        raise ValueError('The model returned no text')
    return {'provider': 'Gemini', 'model': model, 'api_calls': 1,
            'response_received': True, 'fallback': False}


def main():
    # Explicit process/server configuration takes precedence over a local file.
    load_dotenv(Path(__file__).resolve().parents[1] / '.env', override=False)
    try:
        report = check_connection()
    except Exception as exc:
        # Provider error messages may contain private data; expose only the type/code.
        print(json.dumps({'response_received': False, 'error_type': type(exc).__name__,
                          'status_code': getattr(exc, 'status_code', None)}))
        return 1
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    sys.exit(main())
