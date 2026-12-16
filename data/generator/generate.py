import argparse
import csv
import hashlib
import random
from pathlib import Path
from datetime import datetime, timedelta, timezone
CAPS = {'sme':400, 'mid':2000, 'enterprise':10000}
REGIONS = ['HN','DB','TB','BTB','NTB','TN','DNB','DCL']
ANCHOR = datetime(2026,12,16,tzinfo=timezone.utc)
def generate(seed, out):
    rng=random.Random(seed)
    out.mkdir(parents=True,exist_ok=True)
    def stamp(days):
        return (ANCHOR-timedelta(days=days)).isoformat()
    accounts=[]
    for i in range(240):
        seg=list(CAPS)[i%3]
        name=rng.choice(['An Phát','Bình Minh','Đại Việt','Minh Long','Việt Hưng'])
        accounts.append([f'C-{1001+i}',f'Công ty TNHH Thương mại {name} {i+1}',REGIONS[i%8],seg,
                         'active' if i%5 else rng.choice(['paused','pending']),
                         rng.randint(50,CAPS[seg]//2)*1000000,stamp(rng.randrange(7))])
    orders=[]
    for i in range(2400):
        a=accounts[i%240]
        orders.append([f'O-{10001+i}',a[0],rng.randint(1,CAPS[a[3]]//4)*1000000,
                       'paid' if i<1440 else rng.choice(['draft','confirmed','paid']),
                       stamp(i//240 if i<1440 else rng.randrange(7,91))])
    requests=[]
    for i in range(360):
        a=rng.choice(accounts)
        requests.append([f'R-{10001+i}',a[0],rng.randint(1,CAPS[a[3]])*1000000,
                         'Bổ sung vốn lưu động cho đơn hàng',rng.choice(['submitted','approved','rejected']),
                         f'seed-{seed}-request-{i+1}',stamp(rng.randrange(30))])
    sums=[]
    for name,fields,rows in [
        ('accounts','id display_name region segment status credit_vnd updated_at',accounts),
        ('orders','id account_id amount_vnd status updated_at',orders),
        ('credit_requests','id account_id requested_vnd reason status idempotency_key updated_at',requests)]:
        p=out/(name+'.csv')
        with p.open('w',encoding='utf-8',newline='') as f:
            w=csv.writer(f,lineterminator='\n'); w.writerow(fields.split()); w.writerows(rows)
        sums.append(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name)
    (out/'SHA256SUMS').write_text('\n'.join(sums)+'\n',encoding='utf-8',newline='\n')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--seed',type=int,default=42)
    p.add_argument('--out',type=Path,default=Path('data/seed'))
    a=p.parse_args(); generate(a.seed,a.out)
