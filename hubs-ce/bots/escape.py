# Escape room di prova: lampada -> numero -> porta. Dopo una modifica: systemctl restart hubs-bots
import time

ROOM = "abc1234"
NAME = "Custode"
BASE = "https://hubs.example.org/modelli/"
SPENTA, ACCESA, PORTA = BASE + "lampada-spenta.glb", BASE + "lampada-accesa.glb", BASE + "porta.glb"
POS_LAMPADA = (-1.2, 1.4, 3.0)
CHIUSA = ((1.2, 1.1, 3.0), (0, 0, 0))
APERTA = ((0.65, 1.1, 2.45), (0, 90, 0))      # ruota sul cardine sinistro
CODICE = "1492"
USCITA = "https://hubs.example.org/xyz7890/next-room"


async def lampada(room, accesa):
    room.accesa = accesa
    if room.lampada:
        await room.lampada.remove()
    room.lampada = await room.spawn(ACCESA if accesa else SPENTA, position=POS_LAMPADA, scale=1.4)


async def porta(room, aperta):
    room.aperta = aperta
    posizione, rotazione = APERTA if aperta else CHIUSA
    room.porta.position, room.porta.rotation = posizione, rotazione
    await room.porta.release()


async def on_start(room):
    room.lampada, room.aperta, room.ultimo = None, False, 0
    room.porta = await room.spawn(PORTA, position=CHIUSA[0], scale=4.4)
    await lampada(room, False)


async def on_enter(room, user):
    await room.say(f"{user.name}, la porta e' chiusa. Cerca la luce. (!reset ricomincia)")


async def on_grab(room, obj, user):
    if obj.id == room.porta.id:
        await porta(room, room.aperta)        # la porta resta al suo posto
        if not room.aperta:
            await room.say("Chiusa a chiave. Serve un numero: scrivilo in chat.")
    elif time.monotonic() - room.ultimo > 1:
        room.ultimo = time.monotonic()
        await lampada(room, not room.accesa)
        if room.accesa:
            await room.say(f"Alla luce compare un numero: {CODICE}")


async def on_chat(room, user, text):
    testo = text.strip().lower()
    if testo == CODICE and not room.aperta:
        await porta(room, True)
        await room.say(f"{user.name} ha aperto la porta! Uscita: {USCITA}")
    elif testo == "!reset":
        await porta(room, False)
        await lampada(room, False)
        await room.say("Tutto da capo.")
