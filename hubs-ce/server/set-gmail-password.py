#!/usr/bin/env python3
"""Cambia la password per le app di Gmail usata da Hubs, senza rigenerare hcce.yaml."""
import getpass, json, os, re, smtplib, ssl, subprocess, sys, yaml

os.chdir('/root/hubs-cloud/community-edition')
docs = [d for d in yaml.safe_load_all(open('hcce.yaml')) if d]
hit = [d for d in docs if d.get('kind') == 'Secret' and 'SMTP_PASS' in (d.get('stringData') or {})]
if len(hit) != 1:
    sys.exit('Struttura di hcce.yaml inattesa: non modificato.')
cfg = hit[0]['stringData']

pw = getpass.getpass('Nuova password per le app (non viene mostrata): ').replace(' ', '')
if len(pw) != 16:
    sys.exit(f'Una password per le app ha 16 lettere, ne ho ricevute {len(pw)}. Nulla modificato.')
try:
    with smtplib.SMTP('smtp.gmail.com', 587, timeout=20) as s:
        s.starttls(context=ssl.create_default_context())
        s.login(cfg['SMTP_USER'], pw)
except (smtplib.SMTPException, OSError) as e:
    sys.exit(f'Gmail non ha accettato il login ({type(e).__name__}). Nulla modificato.')

cfg['SMTP_PASS'] = pw
yaml.safe_dump_all(docs, open('hcce.yaml', 'w'), sort_keys=False, width=100000)
v = open('input-values.yaml').read()
v = re.sub(r'(?m)^SMTP_PASS:.*$', lambda m: 'SMTP_PASS: ' + json.dumps(pw), v)
open('input-values.yaml', 'w').write(v)

env = dict(os.environ, KUBECONFIG='/etc/rancher/k3s/k3s.yaml')
for cmd in (['apply', '-f', 'hcce.yaml'],
            ['rollout', 'restart', '-n', 'hcce', 'deploy/reticulum'],
            ['rollout', 'status', '-n', 'hcce', 'deploy/reticulum', '--timeout=180s']):
    subprocess.run(['kubectl', *cmd], env=env, check=True)
print('Fatto.')
