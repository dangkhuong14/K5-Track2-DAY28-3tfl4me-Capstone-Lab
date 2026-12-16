import os, pathlib, sys

paths = [pathlib.Path(os.environ['REPO_ROOT']) / name for name in ('.env', '.llm.env')]
stamps = {}
values = set()

def refresh():
    global stamps
    current = {}
    for p in paths:
        try:
            stat = p.stat()
            current[p] = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        except FileNotFoundError:
            current[p] = None
    if current == stamps:
        return
    for p, stamp in current.items():
        if stamp is None:
            continue
        try:
            text = p.read_text(encoding='utf-8')
        except FileNotFoundError:
            continue
        for line in text.splitlines():
            key, sep, value = line.strip().partition('=')
            if sep and not key.startswith('#'):
                value = value.strip().strip(chr(34) + chr(39))
                if len(value) >= 4:
                    values.add(value)
    stamps = current

for line in sys.stdin:
    refresh()
    for value in sorted(values, key=len, reverse=True):
        line = line.replace(value, '***')
    sys.stdout.write(line)
