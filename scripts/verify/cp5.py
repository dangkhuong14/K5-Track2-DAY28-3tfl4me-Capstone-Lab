"""Verify hardened sandbox via its internal network; never prints credentials."""
import subprocess

code = '''
import os, json, urllib.request
base='http://sandbox-runner:8000'
headers={'Authorization':'Bearer '+os.environ['SANDBOX_TOKEN'],'Content-Type':'application/json'}
for name,code in [('math','print(sum(range(101)))'),('network','import urllib.request; urllib.request.urlopen("https://example.com", timeout=2)'),('readonly','open("/etc/x","w")'),('timeout','while True: pass'),('pids','import os'+chr(10)+'while True: os.fork()'),('oom','x=bytearray(512*1024*1024)')]:
    req=urllib.request.Request(base+'/run', data=json.dumps({'code':code}).encode(), headers=headers)
    with urllib.request.urlopen(req,timeout=30) as r: result=json.load(r)
    if name=='math': assert result['stdout'].strip()=='5050'
    if name in ('network','readonly','pids'): assert result['exit_code']!=0
    if name=='timeout': assert result['timed_out'] and result['exit_code']==137
    if name=='oom': assert result['oom_killed']
    print('PASS sandbox '+name,flush=True)
'''
subprocess.run(['docker','compose','exec','-T','sandbox-runner','python','-'], input=code, text=True, encoding='utf-8', check=True)
result = subprocess.run(['docker','ps','-a','--filter','label=day28.sandbox','--format','{{.ID}}'],capture_output=True,text=True,encoding='utf-8',check=True)
assert not result.stdout.strip()
print('PASS sandbox no leftovers')
