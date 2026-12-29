-- La lampada della Mostra: cliccala (prendila) per accenderla o spegnerla.
NAME = "Lampada"
local DOVE = { -3.2, 0.9, 3.4 }
local SPENTA = "https://hubs.example.org/modelli/lampada-spenta.glb"
local ACCESA = "https://hubs.example.org/modelli/lampada-accesa.glb"
local accesa = false
local lampada

local function metti()
  lampada = room_ref:spawn(accesa and ACCESA or SPENTA, { position = DOVE, scale = 1, radius = 1.2 })
end

function on_start(room)
  room_ref = room
  metti()
end

function on_grab(room, obj, user)
  if obj ~= lampada then return end
  obj:remove()
  accesa = not accesa
  metti()
end

-- se non resta nessuno nella stanza, la lampada si spegne
function on_leave(room, user)
  if not accesa then return end
  for _, altro in pairs(room.users) do
    if altro.in_room then return end
  end
  lampada:remove()
  accesa = false
  metti()
end
