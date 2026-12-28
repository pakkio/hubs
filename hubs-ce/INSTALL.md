# Hubs Community Edition on a single server, behind an existing Caddy

Notes from an installation on Ubuntu 26.04 with k3s, using
[Hubs-Foundation/hubs-cloud](https://github.com/Hubs-Foundation/hubs-cloud) at commit `499b74a`.
Replace `hubs.example.org` with your domain.

## Layout

    browser -- 443 --> Caddy --> 10.43.200.200:443 (haproxy in k3s)

Caddy keeps ports 80 and 443. The Hubs load balancer becomes an internal address.

DNS: `hubs`, `assets.hubs`, `stream.hubs` and `cors.hubs` must point to the server.

## 1. k3s

Install with `--disable=traefik --disable=servicelb`.

## 2. Configuration

In `community-edition/input-values.yaml` set the domain, admin email and SMTP values.
Generate your own `NODE_COOKIE`, `GUARDIAN_KEY`, `PHX_KEY` and `DB_PASS`
(`openssl rand -hex 32`), and set `PERSISTENT_VOLUME_STORAGE_CLASS: "manual"`.
Never commit this file or the generated `hcce.yaml`. Then run `npm ci && npm run gen-hcce`.

## 3. Changes to the generated hcce.yaml

Redo these after every `gen-hcce`.

1. Service `lb`: `type: ClusterIP`, `clusterIP: 10.43.200.200`, remove `externalTrafficPolicy`,
   keep only ports 80 and 443.
2. Reticulum config: `janus_port = 443` instead of `4443`, so media signalling goes through Caddy.
   This is not documented upstream.
3. Email sender (`from = ...`): use an address your SMTP account may send as.
4. Ubuntu 26.04: containerd's default AppArmor profile blocks signals inside containers
   (database, proxy and `gosu` do not start). Install `server/hcce-default` in `/etc/apparmor.d/`,
   load it with `apparmor_parser -r`, and add to every Deployment:

        securityContext:
          appArmorProfile: {type: Localhost, localhostProfile: hcce-default}

5. Spoke: the default "crater" template loads a model from retired servers. Override that file
   with a ConfigMap containing a template without external models. The tutorial project and the
   built-in kits remain broken.

Apply with `npm run apply`. Do not run `npm run gen-ssl`: Caddy handles the certificates.

## 4. Caddy

Add `server/hubs.caddy` and `import hubs.caddy` in the Caddyfile, validate, then reload.

## 5. Network

WebRTC needs TCP 5349 and UDP 35000-60000. Expose nothing else beyond your web ports:
the cluster's own ports should not be reachable from the internet.

## Email

Any SMTP service with STARTTLS on port 587 works. `server/set-gmail-password.py` and
`server/set-sketchfab-token.py` change those secrets without regenerating the configuration.

For tests without email, `server/mail-catcher.py` (with `server/hubs-mail.service`) stores messages
locally and `server/show-signin-link.py` prints the sign-in link. It needs a certificate and key
in `/opt/hubs-mail/`, and `SMTP_SERVER=10.42.0.1`, `SMTP_PORT=2525`.

## Name and password login (instead of email)

Hubs only signs users in by emailed link. `auth/server.js` adds `/accesso` (sign-in) and
`/accesso?nuovo` (sign-up with a shared invite code). It receives the Hubs sign-in email itself over internal SMTP,
completes the sign-in and stores the session in the browser. No mail leaves the server.

1. Copy `server.js` and a Node 24 binary (`node`) to `/opt/hubs-auth/`.
2. Put a self-signed certificate for `10.42.0.1` in `/etc/hubs-auth/` as `cert.pem` and `key.pem`.
3. Set `HUBS_URL` in `auth/hubs-auth.service`, install it and enable it. `auth/users.py invite` shows the
   invite code (creating it if needed); `invite new` replaces it.
4. In Hubs set `SMTP_SERVER=10.42.0.1`, `SMTP_PORT=2525` (user and password: any value).
5. Use the Caddy routes in `server/hubs.caddy`.
6. `auth/users.py set NAME --admin` links a login to the `ADM_EMAIL` account.
7. `auth/users.py promote NAME...` and `demote NAME...` give or remove admin rights on users'
   own accounts.

Limits: anyone who has the invite code can register, there is no self-service password reset,
and the email sign-in dialog inside rooms does not work.

## Default rooms

1. `python3 scenes/portraits.py` downloads the portraits (public domain, Wikimedia Commons).
2. `python3 scenes/build.py` creates the GLB files, thumbnails and manifest in `scenes/out/`.
3. Set `ADMIN_EMAIL` in `scenes/import.exs`, copy it and the contents of `out/` to
   `/tmp/hubscenes` in the `reticulum` container, then run it with `bin/ret rpc`.

## Python bots (written by the server administrator)

Hubs has no server scripting. `bots/runner.py` joins rooms as a participant: it reads and sends chat,
sees who enters, and creates and animates objects. The script API is described at the top of the file.

1. Install `python3-websockets`; copy `runner.py` to `/opt/hubs-bots/`.
2. Put one `.py` file per bot in `/etc/hubs-bots/` (start from `bots/guida.py`, setting `ROOM`).
3. Set `HUBS_URL` in `bots/hubs-bots.service`, install and enable it. Restart it after editing a bot.

There is no click event: `on_grab` is the way to detect a touch (call `obj.release()` afterwards).

## Scripts written by users

`/script` lets signed-in users write a Python or Lua script for rooms they created. An admin reads and approves it;
it then runs in a Docker container without network. Needs Docker and the bot runner above.

1. `useradd --system --no-create-home --shell /usr/sbin/nologin hubsscript`
2. `install -d -m 750 -o root -g hubsscript /var/lib/hubs-scripts /var/lib/hubs-scripts/logs` and
   `install -d -m 700 -o hubsscript -g hubsscript /var/lib/hubs-scripts/scripts`
3. Copy `user-scripts/*.py` and `shim.lua` to `/opt/hubs-scripts/`, run `docker pull python:3.13-alpine`
   and `docker build -t hubs-lua:1 user-scripts/lua`.
4. Set `HUBS_URL` in both service files, install and enable them.
5. Use the `/script` route in `server/hubs.caddy`.

The editor highlights Lua and Python. **Debug** runs a script in the same kind of container against a simulated room
(nothing reaches the real one), then lets you step back and forth through the recorded lines, with variables, output
and breakpoints. Admins can debug any script; authors only the exact version that is approved. Limits: 1000 steps,
20 seconds, 2 debug runs at once. After updating, copy the files as in step 3 and restart both services.

`/stanze` lists rooms with filters by word and creator, sorted by date or name (admins see all rooms, others their own
and the public ones). Copy `user-scripts/hubs-rooms.service` and `hubs-rooms.timer` to `/etc/systemd/system/` and run
`systemctl enable --now hubs-rooms.timer`. Its **Mie scene** button opens `/mie-scene`, the list of your scenes. The room toolbar has **Room script** and **My scenes** buttons next to Chat.
Accounts without a display name appear as numbers: name them in `/etc/hubs-room-names.json` (`{"account_id": "name"}`).

Limits: 10 scripts per user, 30 running at once. Containers reduce the risk of running other
people's code but do not remove it: read every script before approving.

## Example escape room

`bots/escape.py`: touch a lamp to reveal a number, type it in chat to open a door.
`python3 scenes/escape_models.py` writes the three models to `/var/www/hubs-modelli/` (create it first),
served by the `/modelli/` route in `server/hubs.caddy`. Set `ROOM` and the exit link in the bot.
Doors do not block avatars: for a real barrier, use separate rooms.

## Script button on objects

This fork adds a **Script** button to the object menu (for those who can manage the room). It opens
`/script` for that object; the approved script runs with its own copy of it, so delete the original.
Uploaded files are copied to `/var/www/hubs-oggetti/` (owner `hubsscript`, served at `/oggetti/`)
so that they do not expire.

To use the button, build the client from this repository and use it in place of the official image:

    docker build -f RetPageOriginDockerfile -t hubs-custom:1 .
    docker save hubs-custom:1 | k3s ctr -n k8s.io images import -
    k3s kubectl -n hcce set image deploy/hubs hubs=docker.io/library/hubs-custom:1

## Spoke kits

The architecture kit, rock kit and sound pack of the official Spoke point to retired servers.

1. `python3 scenes/kit.py /var/www/hubs-kit` creates 40 architecture pieces, 10 rocks and 12 sounds
   (needs Pillow). The `/kit/` route in `server/hubs.caddy` serves them.
2. `docker build --build-arg HOST=hubs.example.org -t spoke-custom:1 spoke` points Spoke to them and
   hides Bing and Tenor. Import and use the image as above (`deploy/spoke`).

## Poly Pizza tab in Spoke

The patched Spoke has a Poly Pizza tab with live search. `poly-pizza/pizza.py` keeps the API key on the
server and caches the models in use (2 GB at most), so the browser never sees the key.

1. Get a key from [poly.pizza](https://poly.pizza) and save it in `/etc/hubs-pizza/key` (mode 600, never commit it).
2. Copy `pizza.py` to `/opt/hubs-pizza/`, install and enable `hubs-pizza.service`.
3. Use the `/pizza/` route in `server/hubs.caddy` and build Spoke as above.

Model names show author and licence: CC-BY models require crediting the author.

## More providers in Spoke

The patched Spoke also has tabs for Poly Haven, Wikimedia Commons (images, video), Openverse, Pixabay
(photos, video), Freesound and GIPHY. `media/media.py` serves them through your own domain, because
Spoke only accepts files from it; GIFs from GIPHY are not stored and go through the Hubs CORS proxy.

1. Save your keys in `/etc/hubs-media/{pixabay,freesound,giphy}` (mode 600, never commit them).
2. Copy `media.py` to `/opt/hubs-media/`, set `CORS_HOST` in `hubs-media.service`, install and enable it.
3. Use the `/media/` route in `server/hubs.caddy` and build Spoke as above.

Wikimedia may refuse downloads from clients that give no contact address in the User-Agent (`UA` in
`media.py`). Poly Haven and each other service have their own terms: check them before commercial use.

## Not covered

Backups. Save the database and the Reticulum storage volume separately.
