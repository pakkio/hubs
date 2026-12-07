#!/usr/bin/env python3
"""Mostra destinatario e link dell'ultima email catturata."""
import email, email.policy, glob, re

files = sorted(glob.glob('/root/hubs-ce-mail/*.eml'))
if not files:
    raise SystemExit('Nessuna email ancora.')
m = email.message_from_binary_file(open(files[-1], 'rb'), policy=email.policy.default)
print('A:', m['To'], '\nData:', m['Date'], '\nOggetto:', m['Subject'])
text = ''.join(p.get_content() for p in m.walk() if p.get_content_maintype() == 'text')
for link in sorted(set(re.findall(r'https://[^\s"<>]+', text))):
    print(link.replace('&amp;', '&'))
