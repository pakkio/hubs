# Hubs

[![License: MPL 2.0](https://img.shields.io/badge/License-MPL%202.0-brightgreen.svg)](https://opensource.org/licenses/MPL-2.0)

The client-side code for Hubs, an online 3D collaboration platform that works for desktop, mobile, and VR platforms.

## Getting Started

If you would like to run Hubs on your own servers, check out [Hubs Community Edition](https://github.com/Hubs-Foundation/hubs-cloud/tree/master/community-edition).

If you would like to deploy a custom client to your existing Hubs Cloud instance please refer to [this guide](https://docs.hubsfoundation.org/hubs-cloud-custom-clients.html).

If you would like to contribute to the main fork of the Hubs client please see the [contributor guide](./CONTRIBUTING.md).

If you just want to check out how Hubs works and make your own modifications continue on to our Quick Start Guide.

### Quick Start

[Install NodeJS](https://nodejs.org) if you haven't already. We use 16.16.0 on our build servers. If you work on multiple javascript projects it may be useful to use something like [NVM](https://github.com/nvm-sh/nvm) to manage multiple versions of node for you.

Run the following commands:

```bash
git clone https://github.com/Hubs-Foundation/hubs.git
cd hubs
# nvm use v16.16.0 # if using NVM
npm ci
npm run dev
```

The backend dev server is configured with CORS to only accept connections from "hubs.local:8080", so you will need to access it from that host. To do this, you likely want to add "hubs.local" and "hubs-proxy.local" to the [local "hosts" file](https://phoenixnap.com/kb/how-to-edit-hosts-file-in-windows-mac-or-linux) on your computer:

```
127.0.0.1	hubs.local
127.0.0.1	hubs-proxy.local
```

Then visit https://hubs.local:8080 (note: HTTPS is required, you'll need to accept the warning for the self-signed SSL certificate)

> Note: When running the Hubs client locally, you will still connect to the development versions of the [reticulum](https://github.com/Hubs-Foundation/reticulum) server. This server does not allow being accessed outside of localhost. If you want to host your own Hubs servers, please check out [Hubs Community Edition](https://github.com/Hubs-Foundation/hubs-cloud/tree/master/community-edition).

## Lua scripting and debugging

This fork lets you bring a room to life with Lua scripts: greet visitors, answer the chat, create objects and react
when someone touches them. A script appears in the room as a bot. It runs on the server, in a container with no
network. (Python works too, with the same events. Server setup is in [hubs-ce/INSTALL.md](hubs-ce/INSTALL.md).)

### Your first script

1. Sign in, then open `https://<your-hubs>/script`. The page's labels are in Italian.
2. Choose **Lua** and your room, paste the script below and press **Salva e chiedi approvazione** (save and ask for approval).
3. An admin reads it and presses **Approva ed esegui** (approve and run). It starts within a few seconds.

```lua
NAME = "Guide"
visits = 0

function on_enter(room, user)
  visits = visits + 1
  room:say("Welcome, " .. user.name .. "! Visit number " .. visits)
end

function on_chat(room, user, text)
  if text == "!hello" then room:say("Hello!") end
end
```

Editing a script stops it until it is approved again. **Ferma** stops it and **Elimina** deletes it.
Variables are lost whenever the script restarts.

### Events

Define only the functions you need. Define them as globals, without `local`.

| Function | Called when |
| --- | --- |
| `on_start(room)` | the script has connected to the room |
| `on_join(room, user)` | someone arrives, even in the lobby only |
| `on_enter(room, user)` | someone enters the room |
| `on_leave(room, user)` | someone leaves |
| `on_chat(room, user, text)` | someone writes in the chat |
| `on_timer(room)` | every `EVERY` seconds (default 3600, minimum 10) |
| `on_tick(room, seconds)` | every `TICK` seconds (minimum 0.2) while someone is in the room; `seconds` counts from the connection |
| `on_grab(room, obj, user)` | someone picks up one of the script's objects |
| `on_approach(room, obj, user)` | someone comes within the object's `radius` (horizontal distance) |

People already in the room when the script starts do not trigger `on_join` or `on_enter`.
There is no click event: use `on_grab` to detect a touch.

### What you can use

```lua
NAME = "Guide"     -- bot name
EVERY = 60         -- for on_timer
TICK = 0.5         -- for on_tick

room:say("text")                 -- chat message
room.users                       -- table: id -> user
user.id, user.name, user.in_room
user.position                    -- {x, y, z}, or nil if not known yet

local obj = room:spawn("https://example.org/model.glb", {
  position = {0, 1.5, -2}, rotation = {0, 90, 0},   -- metres, degrees
  scale = 1, radius = 1.5 })
obj:set{ position = {1, 1.5, -2} }                  -- also rotation, scale
obj:release()                    -- take it back after someone grabbed it
obj:remove()
obj.position, obj.held_by        -- held_by is a user, or nil
```

`print(...)` writes to the script's log, shown under the script on the page.

### Example: a lamp that reacts

```lua
NAME = "Lamp"
touches = 0

function on_start(room)
  lamp = room:spawn("https://example.org/lamp.glb", { position = {0, 1.2, -2} })
end

function on_grab(room, obj, user)
  touches = touches + 1
  print("touched by", user.name, touches)
  if touches == 3 then room:say("The door is open!") end
  obj:release()
end
```

Replace the address with a public `https` link to your own model or picture.

### Script on an existing object

If you can manage the room, the object's menu has a **Script** button (this needs the client built from this fork).
The script gets its own copy of the object in `room.object`, so delete the original after approval.

```lua
function on_grab(room, obj, user)
  room:say(user.name .. " touched the object")
  obj:release()
end
```

### Debugging

Press **Debug** under a script. Admins can debug any script; authors can debug one once that exact version is approved.

The script runs against a simulated room: nothing reaches the real one. Write the events to simulate, one per line,
then press **Esegui debug**. `on_start` always runs first.

```
enter
chat !hello
grab
```

Available events: `join`, `enter`, `leave`, `chat <text>`, `timer`, `tick`, `grab`, `approach`.

The run is recorded line by line, and you then move through the recording:

- **Passo** steps back or forward; **Inizio** returns to the first step.
- Click a line number to set a breakpoint, then jump with **Interruzione**.
- **Pila delle chiamate** is the backtrace: `#0` is the current function, followed by its callers.
- **Locali** and **Globali** show the variables as they are when the highlighted line is about to run.
- The box below shows `print` output, messages and objects the script would have sent, and errors.

An error shows its traceback:

```
script:2: attempt to index a nil value (local 'n')
stack traceback:
	script:2: in upvalue 'double'
	script:5: in upvalue 'sum'
	script:9: in function 'on_enter'
```

Read it from the top: line 2 failed, because `n` was `nil`; the lines below show how the script got there.

The simulation is simpler than a real room. There is one user, `Prova`, standing still; `grab` and `approach` use
one of the script's objects; `timer` and `tick` happen only when you list them; and limits on addresses and objects
are not checked. A run stops after 1000 steps or 20 seconds. You cannot pause or change a running script.

### Limits and common mistakes

- 10 scripts per user, 30 running at once, 20,000 characters each.
- Each script gets 96 MB of memory, a fifth of a CPU and no network.
- Up to 10 objects, created from `https` addresses, with a scale from 0.01 to 20.
- At most 5 chat messages every 10 seconds, 500 characters each; extra messages are dropped.
- Use `room:say` and `obj:set` with a colon, not a dot.
- Lua tables start at 1: `position[1]` is x, `position[2]` is height, `position[3]` is z.
- Check `user.position` for `nil` before using it.
- A script that stopped stays stopped until it is approved again.

## Contributing

Read our [contributor guide](./CONTRIBUTING.md) to learn how you can submit bug reports, feature requests, and pull requests.

We're also looking for help with localization. The Hubs redesign has a lot of new text and we need help from people like you to translate it. Follow the [localization docs](./src/assets/locales/README.md) to get started.

A Git hook will run before each commit, to lint and test the code.
Fix the issues it complains about, then the hook will allow your commit.
The checks are also run in Continuous Integration, so you'll be requested to fix a Pull Request that fails these checks — the Git hook just gives you faster feedback.
In unusual situations, you can suppress the checks by adding the flag `-n` to your commit command.

To run the checks *before* you commit, run `npm run test`.

Contributors are expected to abide by the project's [Code of Conduct](./CODE_OF_CONDUCT.md) and to be respectful of the project and people working on it.

## Additional Resources

* [Reticulum](https://github.com/Hubs-Foundation/reticulum) - Phoenix-based backend for managing state and presence.
* [Networked A-Frame](https://github.com/Hubs-Foundation/networked-aframe).
* [Hubs-Ops](https://github.com/Hubs-Foundation/hubs-ops) - Infrastructure as code + management tools for running necessary backend services on AWS.

## License

Hubs is licensed with the [Mozilla Public License 2.0](./LICENSE)

