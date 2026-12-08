# Bot di esempio nella Sala Generale. Dopo una modifica: systemctl restart hubs-bots
import datetime

ROOM = "abc1234"
NAME = "Guida"
TICK = 0.2

# un oggetto: qui un'immagine di dadi; va bene anche un modello .glb
DADO = "https://upload.wikimedia.org/wikipedia/commons/4/47/PNG_transparency_demonstration_1.png"
CASA = (0, 1.4, 0)
oggetti = {}


async def on_start(room):
    oggetti["dado"] = await room.spawn(DADO, position=CASA, scale=0.6)


async def on_tick(room, t):
    # il dado ruota su se stesso finche' nessuno lo prende
    await oggetti["dado"].set(rotation=(0, (t * 30) % 360, 0))


async def on_grab(room, obj, user):
    await room.say(f"{user.name} ha preso il dado. Scrivi !torna per rimetterlo a posto.")


async def on_approach(room, obj, user):
    await room.say(f"{user.name}, quello e\' il dado: puoi prenderlo.")


async def on_enter(room, user):
    await room.say(f"Benvenuto, {user.name}! Scrivi !aiuto per i comandi.")


async def on_chat(room, user, text):
    comando = text.strip().lower()
    if comando == "!aiuto":
        await room.say("Comandi: !ora, !chi, !torna")
    elif comando == "!torna":
        dado = oggetti["dado"]
        dado.position = CASA
        await dado.release()
    elif comando == "!ora":
        await room.say(datetime.datetime.now().strftime("Sono le %H:%M (ora del server)"))
    elif comando == "!chi":
        nomi = ", ".join(u.name for u in room.users.values()) or "nessuno"
        await room.say(f"Presenti: {nomi}")
