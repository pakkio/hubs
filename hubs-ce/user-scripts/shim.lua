-- Gira DENTRO il contenitore: esegue lo script Lua e parla col gestore via stdin/stdout.
local json = require "cjson"
local out, input, null = io.stdout, io.stdin, json.null

local function send(msg) out:write(json.encode(msg), "\n"); out:flush() end

print = function(...)
  local parts = {}
  for i = 1, select("#", ...) do parts[#parts + 1] = tostring((select(i, ...))) end
  send({ log = table.concat(parts, " "):sub(1, 500) })
end
io.write = print

local function user(d)
  return { id = d.id, name = d.name, in_room = d.in_room, position = d.position ~= null and d.position or nil }
end

local Obj = {}
Obj.__index = Obj

function Obj:set(t)
  self.position, self.rotation, self.scale = t.position or self.position, t.rotation or self.rotation, t.scale or self.scale
  send({ cmd = "set", id = self.id, position = t.position or null, rotation = t.rotation or null, scale = t.scale or null })
end

function Obj:release()
  self.held_by = nil
  send({ cmd = "release", id = self.id, position = self.position })
end

local room = { users = {}, objects = {} }
local keys = 0

function Obj:remove()
  room.objects[self.id] = nil
  send({ cmd = "remove", id = self.id })
end

function room:say(text) send({ cmd = "say", text = tostring(text):sub(1, 500) }) end

function room:spawn(url, t)
  t = t or {}
  keys = keys + 1
  local o = setmetatable({ id = keys, position = t.position or { 0, 1.5, 0 }, rotation = t.rotation or { 0, 0, 0 },
                           scale = t.scale or 1 }, Obj)
  room.objects[o.id] = o
  send({ cmd = "spawn", id = o.id, url = url, position = o.position, rotation = o.rotation, scale = o.scale,
         radius = t.radius or 1.5 })
  return o
end

local function run(fn, ...)
  local ok, err = xpcall(fn, debug.traceback, ...)
  if not ok then send({ log = tostring(err):sub(1, 800) }) end
  return ok
end

local first = json.decode(input:read("l"))
local chunk, err = load(first.code, "=script", "t")
if not chunk then return send({ log = err:sub(1, 800) }) end
if not run(chunk) then return end

local target = first.object
if target and target ~= null then   -- script di un oggetto: lo si crea e lo si mette in room.object
  local user_start = on_start
  on_start = function(r)
    r.object = r:spawn(target.src, { position = target.position, rotation = target.rotation, scale = target.scale })
    if user_start then user_start(r) end
  end
end

local callbacks = {}
for _, name in ipairs({ "on_start", "on_join", "on_enter", "on_leave", "on_chat", "on_timer", "on_tick", "on_grab", "on_approach" }) do
  if type(_G[name]) == "function" then callbacks[#callbacks + 1] = name end
end
send({ hello = { callbacks = callbacks, NAME = tostring(NAME or "Bot"):sub(1, 30),
                 EVERY = tonumber(EVERY), TICK = tonumber(TICK) } })

for line in input:lines() do
  local m = json.decode(line)
  room.users = {}
  for _, d in ipairs(m.users) do room.users[d.id] = user(d) end
  for key, d in pairs(m.objects) do
    local o = room.objects[tonumber(key)]
    if o then
      o.position = d.position
      o.held_by = d.held_by ~= null and room.users[d.held_by] or nil
    end
  end
  local args = {}
  for i, a in ipairs(m.args) do
    if a[1] == "user" then args[i] = user(a[2])
    elseif a[1] == "obj" then args[i] = room.objects[a[2]]
    else args[i] = a[2] end
  end
  if _G[m.event] then run(_G[m.event], room, table.unpack(args, 1, #m.args)) end
end
