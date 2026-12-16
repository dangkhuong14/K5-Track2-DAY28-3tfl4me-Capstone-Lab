"""Scan tracked files, evidence, submission, and docker compose logs for secret leaks."""
import pathlib
import re
import subprocess
import sys
from datetime import datetime, timezone

NON_SECRET_KEYS = {
    'LLM_MODEL',
    'LLM_API_BASE',
    'LLM_INPUT_COST_PER_TOKEN',
    'LLM_OUTPUT_COST_PER_TOKEN',
}

SUBMISSION_PATTERN = re.compile(
    r"sk-or-|BEGIN (RSA|PRIVATE)|password\s*=\s*['\"][^$]",
    re.IGNORECASE,
)

# Files that legitimately document the SUBMISSION.md grep pattern itself
REGEX_ALLOWLIST = {
    'SUBMISSION.md',
    'scripts/scan_secrets.py',
    'scripts/scan-secrets.sh',
}

BINARY_SUFFIXES = {'.png', '.jpg', '.jpeg', '.gif', '.svg', '.ico', '.pdf', '.pyc', '.whl', '.tar', '.gz', '.zip'}


def ts():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def log(level, msg):
    print(f'[{ts()}] [{level}] {msg}', flush=True)


def run(*args, check=True):
    res = subprocess.run(args, text=True, encoding='utf-8', errors='replace', capture_output=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(args)}\n{res.stderr}")
    return res


def load_secrets(root: pathlib.Path):
    secrets = {}
    for name in ('.env', '.llm.env'):
        p = root / name
        if not p.exists():
            continue
        for line in p.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, _, val = line.partition('=')
            key = key.strip()
            val = val.strip().strip('"\'')
            if key in NON_SECRET_KEYS or len(val) < 12:
                continue
            secrets[key] = val
    return secrets


def main():
    root = pathlib.Path('.').resolve()
    failures = 0

    tracked = [line for line in run('git', 'ls-files').stdout.splitlines() if line.strip()]

    # 1. Verify .env and .llm.env are NOT tracked
    env_pat = re.compile(r'(^|/)\.(env|llm\.env)$')
    tracked_envs = [f for f in tracked if env_pat.search(f)]
    if tracked_envs:
        failures += 1
        log('FAIL', f'Tracked secret env files detected: {tracked_envs}')
    else:
        log('PASS', f'No .env or .llm.env tracked in git ({len(tracked)} tracked files checked)')

    # 2. SUBMISSION.md regex scan across tracked files
    regex_hits = []
    for rel in tracked:
        if rel in REGEX_ALLOWLIST:
            continue
        p = root / rel
        if not p.is_file() or p.suffix.lower() in BINARY_SUFFIXES:
            continue
        try:
            text = p.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if SUBMISSION_PATTERN.search(line):
                regex_hits.append(f'{rel}:{lineno}')
    if regex_hits:
        failures += 1
        log('FAIL', f'SUBMISSION.md secret regex matched: {regex_hits[:20]}')
    else:
        log('PASS', 'SUBMISSION.md secret regex scan: 0 matches across tracked files')

    # 3. Secret value scan (len >= 12 from .env & .llm.env) across tracked files, evidence/, submission/
    secrets = load_secrets(root)
    log('INFO', f'Loaded {len(secrets)} secret values (len >= 12) from .env/.llm.env for leak check')

    scan_paths = set(tracked)
    for folder in ('evidence', 'submission'):
        d = root / folder
        if d.is_dir():
            for p in d.rglob('*'):
                if p.is_file():
                    scan_paths.add(p.relative_to(root).as_posix())

    file_leaks = []
    for rel in sorted(scan_paths):
        p = root / rel
        if not p.is_file() or p.suffix.lower() in BINARY_SUFFIXES:
            continue
        try:
            text = p.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        for key, val in secrets.items():
            if val in text:
                file_leaks.append(f'{rel} (key={key})')
    if file_leaks:
        failures += 1
        log('FAIL', f'Secret value leaks in repo/evidence/submission: {file_leaks[:20]}')
    else:
        log('PASS', f'Zero secret values in {len(scan_paths)} tracked/evidence/submission files')

    # 4. Secret value scan across docker compose logs --no-color
    ps_res = run('docker', 'compose', '--profile', '*', 'ps', '-q', check=False)
    if ps_res.returncode == 0 and ps_res.stdout.strip():
        logs_res = run('docker', 'compose', '--profile', '*', 'logs', '--no-color', check=False)
        logs_text = (logs_res.stdout or '') + '\n' + (logs_res.stderr or '')
        log_leaks = [key for key, val in secrets.items() if val in logs_text]
        if log_leaks:
            failures += 1
            log('FAIL', f'Secret value leaks in docker compose logs: {sorted(log_leaks)}')
        else:
            log('PASS', f'Zero secret values in docker compose logs ({len(logs_text)} chars scanned)')
    else:
        log('INFO', 'No active compose containers; skipped docker compose logs scan')

    if failures:
        log('FAIL', f'Secret scan failed with {failures} check(s)')
        return 1
    log('PASS', 'Secret scan passed with 0 leaks')
    return 0


if __name__ == '__main__':
    sys.exit(main())
