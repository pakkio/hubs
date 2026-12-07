#!/usr/bin/env python3
"""Utenti di /accesso:  set NOME [--admin] | del NOME | list | invite [new]"""
import getpass, hashlib, json, os, re, secrets, subprocess, sys, yaml

F = '/var/lib/hubs-auth/users.json'
users = json.load(open(F)) if os.path.exists(F) else {}
args = sys.argv[1:]
if args == ['list']:
    for n, u in users.items(): print(n, '(admin)' if u.get('admin') else '')
    sys.exit()
if args[:1] == ['invite']:
    I = '/etc/hubs-auth/invite'
    if args[1:] == ['new'] or not os.path.exists(I):
        code = '-'.join(''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(4)) for _ in range(3))
        with os.fdopen(os.open(I, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f: f.write(code + '\n')
        subprocess.run(['systemctl', 'restart', 'hubs-auth'], check=True)
    print(open(I).read().strip())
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
    email = f'{name}@users.invalid'
    if admin:
        email = yaml.safe_load(open('/root/hubs-cloud/community-edition/input-values.yaml'))['ADM_EMAIL']
    users[name] = {'salt': salt.hex(), 'hash': hashlib.scrypt(pw.encode(), salt=salt, n=16384, r=8, p=1, dklen=64).hex(),
                   'email': email, 'admin': admin}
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
