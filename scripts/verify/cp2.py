"""Verify actual CDC records; write only controlled, secret-scanned evidence."""
import csv
import json
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

COMPOSE = ['docker', 'compose']
lines = []

def run(args, **kwargs):
    return subprocess.check_output(args, text=True, encoding='utf-8', **kwargs)

def passed(message):
    lines.append('PASS: '+message)
    print(lines[-1], flush=True)

def sql(statement):
    return run(COMPOSE+['exec','-T','postgres','psql','-X','-v','ON_ERROR_STOP=1',
                       '-U','postgres','-d','capstone','-Atc',statement]).strip()

def api(path):
    with urllib.request.urlopen('http://127.0.0.1:28115/connectors/vin-day28-cdc/'+path, timeout=10) as r:
        return json.load(r)

def secrets():
    values = []
    for name in ['.env', '.llm.env']:
        if Path(name).exists():
            for line in Path(name).read_text(encoding='utf-8').splitlines():
                if '=' in line and not line.lstrip().startswith('#'):
                    key, value = line.split('=',1)
                    value = value.strip().strip('\"\'')
                    if value:
                        values.append((key.strip(),value))
    return values

def consumer(topic, *extra):
    return COMPOSE+['exec','-T','kafka','/opt/kafka/bin/kafka-console-consumer.sh',
                    '--bootstrap-server','kafka:9092','--topic',topic,*extra]

run(['make','datacheck'])
passed('deterministic generator checksums match')
counts = {}
for table, minimum in [('crm.accounts',200),('erp.orders',2000),('erp.credit_requests',300)]:
    count = int(sql('SELECT count(*) FROM '+table))
    with Path('data/seed',table.split('.')[1]+'.csv').open(encoding='utf-8',newline='') as f:
        expected = sum(1 for _ in csv.DictReader(f))
    assert count == expected and count >= minimum
    counts['vin.'+table] = count
    passed(f'{table}: CSV = PostgreSQL = {count}')

status = api('status')
assert status['connector']['state']=='RUNNING'
assert status['tasks'] and all(t['state']=='RUNNING' for t in status['tasks'])
passed('vin-day28-cdc connector and tasks RUNNING')
config = api('config')
assert config['database.password']=='${env:CDC_PASSWORD}'
raw = json.dumps(config,ensure_ascii=False)
password = dict(secrets())['CDC_PASSWORD']
assert password not in raw
passed('connector config retains env placeholder; raw CDC_PASSWORD absent')
topics = run(COMPOSE+['exec','-T','kafka','/opt/kafka/bin/kafka-topics.sh',
                     '--bootstrap-server','kafka:9092','--list']).splitlines()
for topic,count in counts.items():
    assert topic in topics
    # Read snapshot envelopes, rather than treating offsets as message counts.
    output = run(consumer(topic,'--from-beginning','--max-messages',str(count),
                          '--timeout-ms','30000'),timeout=45,stderr=subprocess.DEVNULL)
    records = [json.loads(line) for line in output.splitlines() if line.strip()]
    snapshots = sum(r.get('op')=='r' for r in records)
    assert snapshots >= count, (topic,snapshots,count)
    passed(f'{topic}: snapshot messages {snapshots} >= rows {count}')

account, original = sql("SELECT id,credit_vnd FROM crm.accounts WHERE credit_vnd+1000000 <= CASE segment WHEN 'sme' THEN 400000000 WHEN 'mid' THEN 2000000000 ELSE 10000000000 END ORDER BY id LIMIT 1").split('|')
updated = int(original)+1000000
# Start at the current end offset, excluding all historic updates.
offsets = run(COMPOSE+['exec','-T','kafka','/opt/kafka/bin/kafka-get-offsets.sh',
                      '--bootstrap-server','kafka:9092','--topic','vin.crm.accounts'])
offset = offsets.strip().split(':')[-1]
process = subprocess.Popen(consumer('vin.crm.accounts','--partition','0','--offset',offset,
                                   '--timeout-ms','15000'),stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL,text=True,encoding='utf-8')
found = threading.Event()
def read_events():
    for line in process.stdout:
        try:
            event=json.loads(line)
            after=event.get('after') or {}
            if event.get('op')=='u' and after.get('id')==account and after.get('credit_vnd')==updated:
                found.set()
                return
        except (ValueError,AttributeError):
            continue
reader=threading.Thread(target=read_events,daemon=True)
reader.start()
try:
    start=time.monotonic()
    sql(f"UPDATE crm.accounts SET credit_vnd={updated} WHERE id='{account}'")
    assert found.wait(max(0,10-(time.monotonic()-start))), 'CDC update not received within 10s'
    passed(f'CDC op=u {account} credit_vnd={updated} received in {time.monotonic()-start:.2f}s')
finally:
    sql(f"UPDATE crm.accounts SET credit_vnd={original} WHERE id='{account}'")
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill(); process.wait()
    process.stdout.close()
assert sql(f"SELECT credit_vnd FROM crm.accounts WHERE id='{account}'")==original
passed('original account credit restored')
before=run(COMPOSE+['ps','-q','--status','running']).splitlines()
run(['make','up','PROFILES=core,data'],stderr=subprocess.STDOUT)
after=run(COMPOSE+['ps','-q','--status','running']).splitlines()
assert sorted(before)==sorted(after)
passed('second make up PROFILES=core,data succeeded; running container IDs unchanged')
job=json.loads(run(COMPOSE+['ps','--all','--format','json','register-cdc']))
if isinstance(job,list):
    job=job[0]
assert job['State']=='exited' and job['ExitCode']==0
passed('register-cdc exited 0')
text='\n'.join(lines)+'\n'
for key,value in secrets():
    assert value not in text, 'Evidence contains an environment value: '+key
passed('evidence contains zero values from .env and .llm.env')
Path('evidence').mkdir(exist_ok=True)
Path('evidence/cp2-cdc.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8',newline='\n')
