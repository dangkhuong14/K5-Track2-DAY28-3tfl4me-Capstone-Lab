"""Render YAML using JSON syntax; credentials stay in the process environment."""
import json
import os
from pathlib import Path
from urllib.parse import quote

PROVIDERS = {
    'OPENROUTER_API_KEY': 'openrouter/openai/gpt-4o-mini',
    'OPENAI_API_KEY': 'openai/gpt-4o-mini',
    'ANTHROPIC_API_KEY': 'anthropic/claude-haiku-4-5',
    'GEMINI_API_KEY': 'gemini/gemini-2.5-flash',
    'DEEPSEEK_API_KEY': 'deepseek/deepseek-chat',
}


def render(template_path='/etc/litellm/config.template.yaml', output_path='/tmp/config.yaml'):
    provider = next((key for key in PROVIDERS if os.environ.get(key, '').strip()), None)
    key_name = 'LLM_API_KEY' if os.environ.get('LLM_API_KEY', '').strip() else provider
    model = os.environ.get('LLM_MODEL', '').strip() or PROVIDERS.get(provider, '')
    native_key = any(name.endswith('_API_KEY') and name != 'QDRANT_API_KEY' and value.strip()
                     for name, value in os.environ.items())
    if not key_name and not native_key:
        raise ValueError('Thiếu khóa API LLM: hãy cấu hình .llm.env với LLM_API_KEY hoặc khóa nhà cung cấp.')
    if not model:
        raise ValueError('Thiếu LLM_MODEL khi dùng khóa API không có mô hình mặc định.')
    if key_name == provider and provider:
        prefix = PROVIDERS[provider].split('/')[0] + '/'
        if not model.startswith(prefix):
            model = prefix + model
    if key_name:
        os.environ['DAY28_LLM_KEY'] = os.environ[key_name]
    os.environ['DAY28_LLM_MODEL'] = model
    os.environ['DATABASE_URL'] = 'postgresql://litellm:' + quote(os.environ['LITELLM_DB_PASSWORD'], safe='') + '@postgres:5432/litellm'
    config = json.loads(Path(template_path).read_text(encoding='utf-8'))
    for alias, server in config.get('mcp_servers', {}).items():
        if server.get('transport') != 'http' or not server.get('url', '').endswith('/mcp'):
            raise ValueError('Invalid MCP HTTP server: ' + alias)
    llm = config['model_list'][0]
    params = llm['litellm_params']
    params['model'] = 'os.environ/DAY28_LLM_MODEL'
    if key_name:
        params['api_key'] = 'os.environ/DAY28_LLM_KEY'
    if os.environ.get('LLM_API_BASE', '').strip():
        params['api_base'] = 'os.environ/LLM_API_BASE'
    for field in ('input_cost_per_token', 'output_cost_per_token'):
        value = os.environ.get('LLM_' + field.upper(), '').strip()
        if value:
            cost = float(value)
            if not 0 <= cost < float('inf'):
                raise ValueError('Chi phí token phải là số hữu hạn không âm.')
            llm['model_info'][field] = cost
    headers = json.loads(os.environ.get('LLM_EXTRA_HEADERS_JSON') or '{}')
    if not isinstance(headers, dict) or any(not isinstance(v, str) for v in headers.values()):
        raise ValueError('LLM_EXTRA_HEADERS_JSON phải là object với giá trị chuỗi.')
    if headers:
        params['extra_headers'] = {}
        for index, (name, value) in enumerate(headers.items()):
            env_name = f'DAY28_LLM_HEADER_{index}'
            os.environ[env_name] = value
            params['extra_headers'][name] = 'os.environ/' + env_name
    Path(output_path).write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    try:
        render()
    except (ValueError, KeyError) as exc:
        print('Lỗi cấu hình LiteLLM: kiểm tra khóa API, model và các tùy chọn trong .llm.env.', flush=True)
        if isinstance(exc, ValueError) and str(exc).startswith(('Thiếu ', 'Chi phí ', 'LLM_EXTRA_HEADERS_JSON phải')):
            print(str(exc), flush=True)
        raise SystemExit(1)
    os.execvp('litellm', ['litellm', '--config', '/tmp/config.yaml', '--host', '0.0.0.0', '--port', '4000'])
