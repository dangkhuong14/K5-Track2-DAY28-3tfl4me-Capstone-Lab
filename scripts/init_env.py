import base64, pathlib, re, subprocess
def random_hex(size=16):
    return subprocess.check_output(['openssl', 'rand', '-hex', str(size)], text=True).strip()
p = pathlib.Path('.env')
template = pathlib.Path('.env.example').read_text(encoding='utf-8')
text = p.read_text(encoding='utf-8') if p.exists() else template
external = {'LLM_API_KEY', 'LLM_MODEL', 'LLM_API_BASE', 'LLM_INPUT_COST_PER_TOKEN', 'LLM_OUTPUT_COST_PER_TOKEN'}
for key in re.findall(r'^([A-Z][A-Z0-9_]*)=', template, re.M):
    pattern = r'^' + re.escape(key) + r'=(.*)$'
    matches = list(re.finditer(pattern, text, re.M))
    if any(m.group(1).strip().strip(chr(34)+chr(39)) for m in matches): continue
    if key in external: value = ''
    elif key == 'MINIO_ROOT_USER': value = 'minioadmin'
    elif key == 'AIRFLOW_FERNET_KEY': value = base64.urlsafe_b64encode(bytes.fromhex(random_hex(32))).decode()
    elif key == 'LANGFUSE_ENCRYPTION_KEY': value = random_hex(32)
    else:
        prefix = 'pk-lf-' if key == 'LANGFUSE_PUBLIC_KEY' else 'sk-lf-' if key == 'LANGFUSE_SECRET_KEY' else 'sk-' if key.startswith('VK_') or key == 'LITELLM_MASTER_KEY' else ''
        value = prefix + random_hex()
    if matches: text = re.sub(pattern, lambda _: key+'='+value, text, flags=re.M)
    else: text = text.rstrip(chr(10))+chr(10)+key+'='+value+chr(10)
if not p.exists() or p.read_text(encoding='utf-8') != text: p.write_text(text, encoding='utf-8')
for env_key, filename in (('QDRANT_API_KEY', 'qdrant_api_key'), ('LITELLM_MASTER_KEY', 'litellm_master_key')):
    value = re.search(r'^' + env_key + r'=(.*)$', text, re.M).group(1).strip().strip(chr(34)+chr(39))
    secret = pathlib.Path('.work/secrets/' + filename)
    secret.parent.mkdir(parents=True, exist_ok=True)
    secret.write_text(value+chr(10), encoding='utf-8')
