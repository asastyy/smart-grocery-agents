"""Separate Python 3.12 process. stdout contains public product data only."""
import asyncio
from datetime import timedelta
import hashlib
from importlib.metadata import version
import json
import os
import re
import sys


async def run(request):
    # Validate again at the process boundary. Never accept arbitrary MCP tools.
    name, args = request['name'], request['arguments']
    if name == 'lavka_status':
        assert args == {}
    elif name == 'search_products':
        assert set(args) <= {'query', 'limit'} and isinstance(args.get('query'), str) and 1 <= len(args['query'].strip()) <= 100
        assert type(args.get('limit', 5)) is int and 1 <= args.get('limit', 5) <= 5
    elif name == 'get_product':
        assert set(args) == {'product'} and isinstance(args['product'], str) and re.fullmatch(r'[a-zA-Z0-9_-]{1,160}', args['product'])
    else:
        raise ValueError('Blocked operation')
    assert sys.version_info >= (3, 12)
    assert version('yandex-lavka-mcp') == '0.1.6'
    assert version('mcp') == '1.30.0'
    assert os.environ.get('YANDEX_LAVKA_MCP_CONFIG_DIR')
    from yandex_lavka_mcp.config import load_config
    config = load_config()
    # Disallow a private config from redirecting account cookies to another host.
    assert config.base_url in (None, '', 'https://lavka.yandex.ru') and not config.endpoints
    assert config.context.get('currencySign', '₽') == '₽'
    context_id = hashlib.sha256(json.dumps({'location': config.location.to_dict(), 'context': config.context}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    configured = config.is_authenticated() and config.location.is_set()
    if name == 'lavka_status':
        # Version 0.1.6 only checks configured values. This is NOT authentication proof.
        return {'ok': True, 'context_id': context_id, 'data': {
            'session_configured': config.is_authenticated(), 'location_set': config.location.is_set(),
            'authentication_verified': False}}
    if not configured:
        return {'ok': False, 'error': 'session_or_location_missing'}
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    env = {'YANDEX_LAVKA_MCP_TRANSPORT': 'stdio',
           'YANDEX_LAVKA_MCP_CONFIG_DIR': os.environ['YANDEX_LAVKA_MCP_CONFIG_DIR'],
           'YANDEX_LAVKA_MCP_CONFIG_JSON': json.dumps(config.to_dict()),
           'PYTHONIOENCODING': 'utf-8', 'PYTHONDONTWRITEBYTECODE': '1'}
    params = StdioServerParameters(command=sys.executable,
        args=['-c', 'from yandex_lavka_mcp.server import run; run()'], env=env)
    with open(os.devnull, 'w') as errors:
        async with stdio_client(params, errlog=errors) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=25)) as session:
                await session.initialize()
                result = await session.call_tool(name, args)
                if result.isError:
                    return {'ok': False, 'error': 'mcp_error'}
                data = result.structuredContent
                if data is None:
                    texts = [part.text for part in result.content if part.type == 'text']
                    data = json.loads(texts[0]) if len(texts) == 1 else None
                if not isinstance(data, dict) or data.get('ok') is not True:
                    return {'ok': False, 'error': 'tool_failed'}
                return {'ok': True, 'context_id': context_id, 'data': data}


def main():
    try:
        payload = sys.stdin.read(8193)
        if len(payload) > 8192:
            raise ValueError('Request too large')
        result = asyncio.run(run(json.loads(payload)))
    except Exception:
        result = {'ok': False, 'error': 'bridge_unavailable'}
    sys.stdout.write(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
