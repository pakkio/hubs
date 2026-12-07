#!/usr/bin/env python3
"""Imposta la chiave API di Sketchfab di Hubs, senza rigenerare hcce.yaml."""
import getpass, json, os, re, subprocess, sys, urllib.request, yaml

os.chdir('/root/hubs-cloud/community-edition')
docs = [d for d in yaml.safe_load_all(open('hcce.yaml')) if d]
hit = [d for d in docs if d.get('kind') == 'Secret' and 'SKETCHFAB_API_KEY' in (d.get('stringData') or {})]
if len(hit) != 1:
    sys.exit('Struttura di hcce.yaml inattesa: non modificato.')

key = getpass.getpass('API token di Sketchfab (non viene mostrato): ').strip()
if not re.fullmatch(r'[A-Za-z0-9]+', key):
    sys.exit('Formato inatteso. Nulla modificato.')
req = urllib.request.Request('https://api.sketchfab.com/v3/search?type=models&downloadable=true&q=chair',
                             headers={'Authorization': 'Token ' + key})
try:
    urllib.request.urlopen(req, timeout=20).close()
except OSError as e:
    sys.exit(f'Sketchfab non ha accettato la chiave ({e}). Nulla modificato.')

hit[0]['stringData']['SKETCHFAB_API_KEY'] = key
yaml.safe_dump_all(docs, open('hcce.yaml', 'w'), sort_keys=False, width=100000)
v = open('input-values.yaml').read()
v = re.sub(r'(?m)^SKETCHFAB_API_KEY:.*$', lambda m: 'SKETCHFAB_API_KEY: ' + json.dumps(key), v)
open('input-values.yaml', 'w').write(v)

env = dict(os.environ, KUBECONFIG='/etc/rancher/k3s/k3s.yaml')
for cmd in (['apply', '-f', 'hcce.yaml'],
            ['rollout', 'restart', '-n', 'hcce', 'deploy/reticulum'],
            ['rollout', 'status', '-n', 'hcce', 'deploy/reticulum', '--timeout=180s']):
    print('...', cmd[0], cmd[1], '(puo\' richiedere un paio di minuti, non interrompere)', flush=True)
    subprocess.run(['kubectl', *cmd], env=env, check=True, stdout=subprocess.DEVNULL)
print('Fatto. Ricarica la stanza e riprova la ricerca Sketchfab.')
