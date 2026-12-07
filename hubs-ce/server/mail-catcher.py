#!/usr/bin/env python3
"""Finto server SMTP: salva le email di Hubs in /root/hubs-ce-mail, non spedisce nulla."""
import asyncio, os, ssl, time

CTX = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
CTX.load_cert_chain('/opt/hubs-mail/cert.pem', '/opt/hubs-mail/key.pem')

async def handle(r, w):
    async def say(line):
        w.write((line + '\r\n').encode()); await w.drain()
    tls = False
    try:
        await say('220 catcher ESMTP')
        while line := await asyncio.wait_for(r.readline(), 60):
            cmd = line.decode(errors='replace').strip().upper()
            if cmd.startswith(('EHLO', 'HELO')):
                await say('250 catcher' if tls else '250-catcher\r\n250 STARTTLS')
            elif cmd == 'STARTTLS' and not tls:
                await say('220 go ahead'); await w.start_tls(CTX); tls = True
            elif cmd == 'DATA':
                await say('354 end with .')
                body, size = [], 0
                while (l := await asyncio.wait_for(r.readline(), 60)) not in (b'.\r\n', b''):
                    size += len(l)
                    if size > 1_000_000: return
                    body.append(l[1:] if l.startswith(b'..') else l)
                fd = os.open(f'/root/hubs-ce-mail/{time.time_ns()}.eml', os.O_WRONLY | os.O_CREAT, 0o600)
                with os.fdopen(fd, 'wb') as f: f.write(b''.join(body))
                print('email salvata', flush=True)
                await say('250 saved')
            elif cmd == 'QUIT':
                await say('221 bye'); break
            else:
                await say('250 ok')
    except Exception as e:
        print('errore:', type(e).__name__, e, flush=True)
    finally:
        w.close()

async def main():
    async with await asyncio.start_server(handle, '10.42.0.1', 2525) as s:
        await s.serve_forever()

asyncio.run(main())
