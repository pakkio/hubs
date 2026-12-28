#!/usr/bin/env python3
"""Scrive l'elenco delle stanze per la pagina /stanze. Gira come root da un timer: la pagina web non tocca il database."""
import grp, json, os, subprocess

OUT = '/var/lib/hubs-scripts/rooms.json'
NAMES = '/etc/hubs-room-names.json'            # facoltativo: {"account_id": "nome"}
KUBECTL = ['k3s', 'kubectl', '-n', 'hcce']
SQL = """set default_transaction_read_only=on;
select coalesce(json_agg(json_build_object('sid', h.hub_sid, 'slug', h.slug, 'name', coalesce(h.name, h.hub_sid),
  'description', coalesce(h.description, ''), 'created', h.inserted_at, 'owner', h.created_by_account_id::text,
  'creator', i.name, 'public', h.allow_promotion)), '[]')
from ret0.hubs h left join ret0.identities i on i.account_id = h.created_by_account_id
where h.entry_mode <> 'deny';"""

pods = subprocess.run(KUBECTL + ['get', 'pods', '-o', 'name'], capture_output=True, text=True, check=True, timeout=30).stdout.split()
pod = next(p for p in pods if 'pgsql' in p)
out = subprocess.run(KUBECTL + ['exec', pod, '--', 'psql', '-U', 'postgres', '-d', 'retdb', '-qAt', '-v', 'ON_ERROR_STOP=1', '-c', SQL],
                     capture_output=True, text=True, check=True, timeout=30).stdout
rooms = json.loads(out)
if os.path.exists(NAMES):
    with open(NAMES) as f:
        names = json.load(f)
    for r in rooms:
        r['creator'] = names.get(r['owner']) or r['creator']
fd = os.open(OUT + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o640)
os.fchown(fd, 0, grp.getgrnam('hubsscript').gr_gid)
with os.fdopen(fd, 'w') as f:
    json.dump(rooms, f)
os.replace(OUT + '.tmp', OUT)
