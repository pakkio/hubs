#!/usr/bin/env python3
"""Utenti di /accesso:  set NOME [--admin] | del NOME | list | invite ETICHETTA... | invites | revoke CODICE | promote NOME... | demote NOME..."""
import getpass, hashlib, json, os, re, secrets, subprocess, sys, yaml

F = '/var/lib/hubs-auth/users.json'
users = json.load(open(F)) if os.path.exists(F) else {}
args = sys.argv[1:]
if args == ['list']:
    for n, u in users.items(): print(n, '(admin)' if u.get('admin') else '')
    sys.exit()
INVITES = os.path.join(os.path.dirname(F), 'invites.json')

def change(path, update):
    '''Modifica un file del servizio a servizio fermo, lasciandolo di proprieta' del servizio.'''
    subprocess.run(['systemctl', 'stop', 'hubs-auth'], check=True)
    try:
        data = json.load(open(path)) if os.path.exists(path) else {}
        update(data)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f: json.dump(data, f)
        owner = os.stat(os.path.dirname(path))
        os.chown(path, owner.st_uid, owner.st_gid)
    finally:
        subprocess.run(['systemctl', 'start', 'hubs-auth'], check=True)

if args[:1] == ['invite'] and len(args) > 1:
    new = {}
    for label in args[1:]:
        code = '-'.join(''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(4)) for _ in range(3))
        new[code] = {'per': label, 'usato_da': None}
    change(INVITES, lambda d: d.update(new))
    for code, v in new.items(): print(code, v['per'])
    sys.exit()
if args == ['invites']:
    for code, v in (json.load(open(INVITES)) if os.path.exists(INVITES) else {}).items():
        print(code, v['per'], '-> usato da ' + v['usato_da'] if v['usato_da'] else '(libero)')
    sys.exit()
if args[:1] == ['revoke'] and len(args) == 2:
    code, found = args[1].upper(), []
    change(INVITES, lambda d: found.append(d.pop(code, None)))
    sys.exit('Codice annullato.' if found[0] else 'Codice inesistente.')
if args[:1] in (['promote'], ['demote']):
    flag = args[0] == 'promote'
    names = [n.lower() for n in args[1:]]
    missing = [n for n in names if n not in users]
    if not names or missing:
        sys.exit('Utenti inesistenti: ' + ', '.join(missing) if missing else __doc__)
    for n in names:
        if not re.fullmatch(r'[a-z0-9._-]{3,32}', n) or users[n]['email'] not in (f'{n}@users.invalid',):
            sys.exit(f'{n}: e\' collegato all\'account principale, resta admin. Nulla modificato.')
    emails = ', '.join(f'"{users[n]["email"]}"' for n in names)
    code = (f'for e <- [{emails}] do Ret.Account.account_for_email(e, true) '
            f'|> Ecto.Changeset.change(is_admin: {str(flag).lower()}) |> Ret.Repo.update!() end; IO.puts("ok")')
    sh = ('A=$(tr "\\0" "\\n" < /proc/$(pgrep beam.smp | head -1)/cmdline); '
          'export NODE_NAME=$(echo "$A" | grep "^ret@" | cut -d@ -f2) NODE_COOKIE=$(echo "$A" | grep -A1 "^-setcookie" | tail -1); '
          'bin/ret rpc "$1"')
    r = subprocess.run(['kubectl', 'exec', '-n', 'hcce', 'deploy/reticulum', '-c', 'reticulum', '--', 'sh', '-c', sh, '_', code],
                       env=dict(os.environ, KUBECONFIG='/etc/rancher/k3s/k3s.yaml'), capture_output=True, text=True, timeout=90)
    if r.returncode or r.stdout.strip() != 'ok':
        sys.exit('Database non aggiornato: ' + (r.stderr or r.stdout)[-300:])
    subprocess.run(['systemctl', 'stop', 'hubs-auth'], check=True)
    try:
        users = json.load(open(F))
        for n in names: users[n]['admin'] = flag
        with open(F, 'w') as f: json.dump(users, f)
    finally:
        subprocess.run(['systemctl', 'start', 'hubs-auth'], check=True)
    print(('Ora admin: ' if flag else 'Non piu\' admin: ') + ', '.join(names))
    sys.exit()
if len(args) < 2 or args[0] not in ('set', 'del'):
    sys.exit(__doc__)
name = args[1].lower()
if not re.fullmatch(r'[a-z0-9._-]{3,32}', name):
    sys.exit('Nome: 3-32 caratteri tra a-z 0-9 . _ -')
if args[0] == 'del':
    if users.pop(name, None) is None: sys.exit('Utente inesistente.')
else:
    admin = '--admin' in args
    pw = getpass.getpass('Password (non viene mostrata): ')
    if len(pw) < 8: sys.exit('Almeno 8 caratteri.')
    if pw != getpass.getpass('Ripeti: '): sys.exit('Le password non coincidono.')
    if name in pw.lower(): print('Attenzione: la password contiene il nome utente ed e\' facile da indovinare.')
    salt = secrets.token_bytes(16)
    old = users.get(name, {})
    email = old.get('email', f'{name}@users.invalid')
    if admin:
        email = yaml.safe_load(open('/root/hubs-cloud/community-edition/input-values.yaml'))['ADM_EMAIL']
    users[name] = {'salt': salt.hex(), 'hash': hashlib.scrypt(pw.encode(), salt=salt, n=16384, r=8, p=1, dklen=64).hex(),
                   'email': email, 'admin': admin or old.get('admin', False)}
# si ferma il servizio, si rilegge il file (qualcuno puo' essersi registrato) e si riscrive
entry = users.get(name)
subprocess.run(['systemctl', 'stop', 'hubs-auth'], check=True)
try:
    users = json.load(open(F)) if os.path.exists(F) else {}
    if args[0] == 'del': users.pop(name, None)
    else: users[name] = entry
    fd = os.open(F, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f: json.dump(users, f)
finally:
    subprocess.run(['systemctl', 'start', 'hubs-auth'], check=True)
print('Fatto.')
