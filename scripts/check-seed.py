"""Compare CSV and PostgreSQL counts; validate init COPY in a rollback."""
import csv
import subprocess
from pathlib import Path

def sql(statement):
    return subprocess.check_output(
        ['docker', 'compose', 'exec', '-T', 'postgres', 'psql', '-X',
         '-v', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', 'capstone', '-Atc', statement],
        text=True, encoding='utf-8')

for table in ['crm.accounts', 'erp.orders', 'erp.credit_requests']:
    with Path('data/seed', table.split('.')[1]+'.csv').open(encoding='utf-8', newline='') as f:
        count = sum(1 for _ in csv.DictReader(f))
    assert int(sql('SELECT count(*) FROM '+table).strip()) == count
    print(f'PASS: {table} CSV = PostgreSQL = {count}')
sql('BEGIN; TRUNCATE erp.credit_requests, erp.orders, crm.accounts CASCADE; '+
    Path('infra/postgres/initdb/20-load-seed.sql').read_text(encoding='utf-8')+' ROLLBACK;')
print('PASS: init COPY syntax and /seed mount (transaction rolled back)')
