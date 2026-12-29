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
  -- la traccia si ferma al codice dell'utente
  if not ok then send({ log = tostring(err):gsub("\n\t%[C%]: in function 'xpcall'.*", ""):sub(1, 800) }) end
  return ok
end

local MAX_STEPS, steps = 1000, 0

local function short(v)
  if type(v) == "string" then return string.format("%q", v:sub(1, 100)) end
  if v == room then return "room" end
  if type(v) == "table" then
    if getmetatable(v) == Obj then return "Obj#" .. tostring(v.id) end
    local parts = {}
    for k, x in pairs(v) do
      if #parts == 8 then parts[#parts + 1] = "..." break end
      parts[#parts + 1] = tostring(k) .. "=" .. (type(x) == "table" and "{...}" or tostring(x))
    end
    return ("{" .. table.concat(parts, ", ") .. "}"):sub(1, 120)
  end
  return tostring(v):sub(1, 120)
end

-- variabili del frame al livello dato (contato dentro questa funzione)
local function locals(level)
  local here = {}
  for i = 1, 20 do
    local name, value = debug.getlocal(level, i)
    if not name then break end
    if name:sub(1, 1) ~= "(" then here[name] = short(value) end
  end
  -- le "local" del file usate dalla funzione (upvalue)
  local func = debug.getinfo(level, "f").func
  for i = 1, 30 do
    local name, value = debug.getupvalue(func, i)
    if not name then break end
    if name ~= "_ENV" and here[name] == nil then here[name] = short(value) end
  end
  return here
end

-- esegue lo script in una stanza finta, registrando ogni riga con le sue variabili
local function debugger(code, target, events)
  local known, count = {}, 0
  for k in pairs(_G) do known[k] = true end
  local function hook(_, line)
    local info = debug.getinfo(2, "Sn")
    if info.source ~= "=script" then return end
    steps = steps + 1
    if steps > MAX_STEPS then
      send({ log = "interrotto dopo " .. MAX_STEPS .. " passi" })
      os.exit(0)
    end
    local here, globals = locals(3), {}
    count = 0
    for k, v in pairs(_G) do
      if not known[k] and type(v) ~= "function" and count < 20 then globals[tostring(k):sub(1, 40)], count = short(v), count + 1 end
    end
    local stack = {}
    for level = 2, 40 do
      local f = debug.getinfo(level, "Slnf")
      if not f or #stack == 15 then break end
      if f.source == "=script" then
        local name = f.name or (f.what == "main" and "script")
        -- le funzioni chiamate dal gestore non hanno un nome: lo si cerca tra le globali
        for k, v in pairs(_G) do
          if not name and v == f.func then name = tostring(k) end
        end
        stack[#stack + 1] = { where = name or "?", line = f.currentline, locals = #stack > 0 and locals(level + 1) or nil }
      end
    end
    send({ step = { stack = stack, line = line, where = stack[1] and stack[1].where or "script", locals = here, globals = globals } })
  end

  local chunk, err = load(code, "=script", "t")
  if not chunk then return send({ log = err:sub(1, 800) }) end
  local who = { id = "u1", name = "Prova", in_room = true, position = { 0, 1.6, 0 } }
  room.users = { u1 = who }
  debug.sethook(hook, "l")
  if not run(chunk) then return end
  if target and target ~= null then
    room.object = room:spawn(target.src, { position = target.position, rotation = target.rotation, scale = target.scale })
  end
  local all = { { event = "on_start" } }
  for _, e in ipairs(events) do all[#all + 1] = e end
  for _, e in ipairs(all) do
    local name, fn = e.event, _G[e.event]
    if type(fn) ~= "function" then
      if name ~= "on_start" then send({ log = name .. ": non definita" }) end
    else
      local args = {}
      if name == "on_join" or name == "on_enter" or name == "on_leave" then args = { who }
      elseif name == "on_chat" then args = { who, e.text or "" }
      elseif name == "on_tick" then args = { 1.0 }
      elseif name == "on_grab" or name == "on_approach" then
        local _, obj = next(room.objects)
        if obj then
          obj.held_by = name == "on_grab" and who or nil
          args = { obj, who }
        else
          args = nil
          send({ log = name .. ": nessun oggetto nella stanza" })
        end
      end
      if args then
        send({ log = "> " .. name })
        run(fn, room, table.unpack(args))
      end
    end
  end
end

local first = json.decode(input:read("l"))
if first.debug then return debugger(first.code, first.object, first.debug) end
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
