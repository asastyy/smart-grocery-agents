"""Optional read-only stdio MCP bridge, isolated from application credentials."""
import json
import os
from pathlib import Path
import re
import subprocess

from smart_grocery.tools.grocery_provider import ProviderUnavailable

READ_TOOLS = frozenset({'lavka_status', 'search_products', 'get_product'})
RUNNER = Path(__file__).resolve().with_name('lavka_runner.py')


def validate_call(name, arguments):
    if name not in READ_TOOLS:
        raise ValueError('Lavka operation is outside the read-only allowlist')
    if not isinstance(arguments, dict):
        raise ValueError('Invalid Lavka arguments')
    if name == 'lavka_status' and arguments:
        raise ValueError('Status takes no arguments')
    if name == 'search_products':
        query, limit = arguments.get('query'), arguments.get('limit', 5)
        if set(arguments) - {'query', 'limit'} or not isinstance(query, str) or not 1 <= len(query.strip()) <= 100:
            raise ValueError('Invalid Lavka search')
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 5:
            raise ValueError('Lavka search limit must be 1..5')
    if name == 'get_product':
        product = arguments.get('product')
        if set(arguments) != {'product'} or not isinstance(product, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,160}', product):
            raise ValueError('Only a product ID from search is accepted')


class LavkaMCPClient:
    """No SDK dependency in the main app. Python 3.12 bridge owns the SDK."""
    def __init__(self, *, python=None, config_dir=None, enabled=None):
        self.python = python if python is not None else os.getenv('LAVKA_MCP_PYTHON', '')
        self.config_dir = config_dir if config_dir is not None else os.getenv('LAVKA_MCP_CONFIG_DIR', '')
        self.enabled = enabled if enabled is not None else os.getenv('LAVKA_EXPERIMENTAL_ENABLED', 'false').lower() == 'true'
        self.context_id = None

    def configuration_status(self):
        # Check paths only. Do not read cookies, browser storage or global MCP config.
        if not self.enabled:
            return 'disabled'
        if not self.python or not Path(self.python).is_absolute() or not Path(self.python).is_file():
            return 'python_not_configured'
        if not self.config_dir or not Path(self.config_dir).is_absolute() or not (Path(self.config_dir) / 'config.json').is_file():
            return 'session_not_configured'
        return 'configured_not_verified'

    def revision(self):
        if self.configuration_status() != 'configured_not_verified':
            return self.configuration_status()
        try:
            stat = (Path(self.config_dir) / 'config.json').stat()
            return str((stat.st_mtime_ns, stat.st_size))
        except OSError:
            return 'session_unavailable'

    def call_tool(self, name, arguments):
        validate_call(name, arguments)
        if self.configuration_status() != 'configured_not_verified':
            raise ProviderUnavailable('lavka_not_configured')
        env = {key: os.environ[key] for key in ('PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'TMPDIR') if key in os.environ}
        env.update({'PYTHONIOENCODING': 'utf-8', 'PYTHONDONTWRITEBYTECODE': '1',
                    'YANDEX_LAVKA_MCP_TRANSPORT': 'stdio', 'YANDEX_LAVKA_MCP_CONFIG_DIR': self.config_dir})
        try:
            result = subprocess.run([self.python, str(RUNNER)],
                input=json.dumps({'name': name, 'arguments': arguments}), text=True,
                capture_output=True, timeout=45, env=env, cwd=self.config_dir, check=False)
            if result.returncode or len(result.stdout) > 2_000_000:
                raise ProviderUnavailable('lavka_bridge_failed')
            response = json.loads(result.stdout)
            if not isinstance(response, dict) or response.get('ok') is not True:
                raise ProviderUnavailable('lavka_unavailable')
            context_id = response.get('context_id')
            if not isinstance(context_id, str) or not re.fullmatch(r'[a-f0-9]{64}', context_id):
                raise ProviderUnavailable('lavka_context_missing')
            if self.context_id is not None and self.context_id != context_id:
                raise ProviderUnavailable('lavka_delivery_context_changed')
            self.context_id = context_id
            return response['data']
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            # Child errors may contain session data. Never log or surface their bodies.
            raise ProviderUnavailable('lavka_bridge_failed') from None

    def close(self):
        self.context_id = None
