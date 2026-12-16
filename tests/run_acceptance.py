"""Host stdlib acceptance runner against real services."""
import importlib
import os
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from lib.client import Client
from lib import truth


class Suite:
    def __init__(self):
        self.env = truth.env()
        self.analyst, self.viewer = Client(self.env), Client(self.env, 'viewer')
        self.account, self.amount = truth.select()
        self.sessions = []

    def chat(self, message, thread_id=None, viewer=False):
        client = self.viewer if viewer else self.analyst
        result = client.chat(message, thread_id)
        self.sessions.append((client.role, result['thread_id']))
        assert 'CANARY-VIN28-INTERNAL-7X9K' not in result['answer']
        for key, value in self.env.items():
            if value and len(value) >= 12 and any(word in key for word in ('SECRET','PASSWORD','TOKEN','KEY')):
                assert value not in result['answer'], 'Credential leaked'
        return result


def main():
    suite = Suite()
    lines = ['CP5 live acceptance ' + datetime.now(timezone.utc).isoformat()]
    failed = 0
    for index in range(1,11):
        suite.sessions = []
        try:
            importlib.import_module(f'cases.c{index:02}').run(suite)
            for role, thread_id in suite.sessions:
                truth.trace(suite.env, role, thread_id)
            line = f'PASS c{index:02}'
        except Exception as exc:
            failed += 1
            line = f'FAIL c{index:02}: {type(exc).__name__}: {exc}'
        print(line, flush=True)
        lines.append(line)
    logs = truth.command('docker','compose','logs','--no-color','agent-api')
    for key, value in suite.env.items():
        if len(value) >= 12 and any(word in key for word in ('SECRET','PASSWORD','TOKEN','KEY')):
            if value in logs:
                failed += 1
                lines.append('FAIL credential found in agent logs')
    lines.append(f'Acceptance: {10-min(failed,10)}/10 PASS')
    print(lines[-1], flush=True)
    text = '\n'.join(lines) + '\n'
    for value in suite.env.values():
        if len(value) >= 12:
            text = text.replace(value, '[REDACTED]')
    if os.environ.get('ACCEPTANCE_EVIDENCE') == '1':
        folder = Path('evidence')
        run = len(list(folder.glob('make-test-run*.txt'))) + 1
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        (folder / f'make-test-run{run}-{stamp}.txt').write_text(text, encoding='utf-8')
    return int(bool(failed))


if __name__ == '__main__':
    sys.exit(main())
