"""Da el rol PILOTO a quien se presenta en el canal de presentaciones.

1) La primera vez se lo da a todos los que ya estaban en el servidor.
2) Después, solo a los nuevos que publican su presentación.
No guarda ni muestra nombres: el repositorio es público.
"""
import datetime as dt
import time

EPOCA = 1420070400000          # inicio de los identificadores de Discord
ADMIN, GESTIONAR_ROLES = 1 << 3, 1 << 28
# Permisos que este rol nunca debería llevar, porque se reparte solo:
# expulsar, banear, administrador, gestionar canales/servidor/mensajes/roles/webhooks, mencionar a todos, aislar
PELIGROSOS = sum(1 << b for b in (1, 2, 3, 4, 5, 13, 17, 28, 29, 40))
MAX_POR_VEZ = 100              # para no pasarse del tiempo de cada revisión


def _id_de(fecha):
    return (int(fecha.timestamp() * 1000) - EPOCA) << 22


def _miembros(discord, servidor):
    todos, ultimo = {}, "0"
    while True:
        tanda = discord._api("GET", f"/guilds/{servidor}/members?limit=1000&after={ultimo}")
        for m in tanda:
            todos[m["user"]["id"]] = m
        if len(tanda) < 1000:
            return todos
        ultimo = max((m["user"]["id"] for m in tanda), key=int)


def _presentaciones(discord, servidor, canal, desde):
    """[(id de la publicación, id del autor)] posteriores a `desde`, de vieja a nueva."""
    salida = {}
    if canal["type"] == 15:    # foro: cada presentación es una publicación
        hilos = [h for h in discord._api("GET", f"/guilds/{servidor}/threads/active")["threads"]
                 if h.get("parent_id") == canal["id"]]
        hilos += discord._api("GET", f"/channels/{canal['id']}/threads/archived/public?limit=50")["threads"]
        for h in hilos:
            salida[int(h["id"])] = h["owner_id"]
    else:                      # canal de texto: cada presentación es un mensaje
        marca = desde
        while True:
            tanda = discord._api("GET", f"/channels/{canal['id']}/messages?limit=100&after={marca}")
            for m in tanda:
                # solo mensajes escritos por personas (el aviso "X se ha unido" no cuenta)
                if m.get("type") in (0, 19) and not m["author"].get("bot") and not m.get("webhook_id"):
                    salida[int(m["id"])] = m["author"]["id"]
            if len(tanda) < 100:
                break
            marca = max(int(m["id"]) for m in tanda)
    return sorted((i, a) for i, a in salida.items() if i > desde)


def revisar(discord, cfg, estado, log, normalizar):
    c = cfg.get("bienvenida") or {}
    if not c.get("activo") or not discord.token:
        return
    servidor = discord.servidor()
    nombre_rol = c.get("rol", "PILOTO")
    roles = discord._api("GET", f"/guilds/{servidor}/roles")
    iguales = [r for r in roles if normalizar(r["name"]) == normalizar(nombre_rol)]
    if len(iguales) != 1:
        log(f"Bienvenida: hay {len(iguales)} roles llamados {nombre_rol} y tiene que haber uno. Espero.")
        return
    rol = iguales[0]
    if int(rol["permissions"]) & PELIGROSOS:
        log(f"Bienvenida: ! {nombre_rol} tiene permisos de moderación o administración. No lo reparto.")
        return

    yo = discord._api("GET", "/users/@me")["id"]
    mis_roles = set(discord._api("GET", f"/guilds/{servidor}/members/{yo}")["roles"]) | {servidor}
    mios = [r for r in roles if r["id"] in mis_roles]
    permisos = 0
    for r in mios:
        permisos |= int(r["permissions"])
    faltan = []
    if not permisos & (GESTIONAR_ROLES | ADMIN):
        faltan.append("activar 'Gestionar roles' en el rol del bot")
    if max(r["position"] for r in mios) <= rol["position"]:
        faltan.append(f"poner el rol del bot por encima de {nombre_rol}")
    try:
        miembros = _miembros(discord, servidor)
    except RuntimeError as e:
        if "Discord 403" not in str(e):
            raise
        faltan.append("activar 'Server Members Intent'")

    buscado = normalizar(c.get("canal", "presentate")).strip()
    canales = [x for x in discord._api("GET", f"/guilds/{servidor}/channels")
               if x["type"] in (0, 15) and buscado in normalizar(x["name"])]
    if len(canales) != 1:
        faltan.append(f"que haya un solo canal con '{buscado}' en el nombre (hay {len(canales)})")
    else:
        canal = canales[0]
        try:
            _presentaciones(discord, servidor, canal, _id_de(dt.datetime.now(dt.timezone.utc)))
            log(f"Bienvenida: leo {canal['name']} ({'foro' if canal['type'] == 15 else 'canal de texto'})")
        except RuntimeError as e:
            if "Discord 403" not in str(e):
                raise
            faltan.append(f"dejar que el bot vea {canal['name']} y lea su historial")
    if faltan:
        log("Bienvenida: falta " + "; ".join(faltan))
        return

    def dar(uid):
        discord._api("PUT", f"/guilds/{servidor}/members/{uid}/roles/{rol['id']}")
        miembros[uid]["roles"].append(rol["id"])
        time.sleep(float(c.get("pausa", 1.0)))

    memo = estado.setdefault("bienvenida", {})
    if "corte" not in memo:
        ahora = dt.datetime.now(dt.timezone.utc)
        memo.update(corte=ahora.isoformat(), leido=str(_id_de(ahora)), actuales_hecho=False)
    dados = 0
    if not memo["actuales_hecho"]:
        corte = dt.datetime.fromisoformat(memo["corte"])
        quedan = [u for u, m in miembros.items() if not m["user"].get("bot")
                  and rol["id"] not in m["roles"]
                  and dt.datetime.fromisoformat(m["joined_at"]) <= corte]
        for uid in quedan[:MAX_POR_VEZ]:
            dar(uid)
            dados += 1
        memo["actuales_hecho"] = len(quedan) <= MAX_POR_VEZ
        log(f"Bienvenida: {nombre_rol} para {dados} que ya estaban · quedan {len(quedan) - dados}")

    nuevos = 0
    for pub, autor in _presentaciones(discord, servidor, canal, int(memo["leido"])):
        if dados + nuevos >= MAX_POR_VEZ:
            break
        m = miembros.get(autor)
        if m and not m["user"].get("bot") and rol["id"] not in m["roles"]:
            dar(autor)
            nuevos += 1
        memo["leido"] = str(pub)   # solo avanza si ha ido bien
    personas = [m for m in miembros.values() if not m["user"].get("bot")]
    con = sum(rol["id"] in m["roles"] for m in personas)
    log(f"Bienvenida: {nuevos} presentaciones nuevas · {con} de {len(personas)} personas tienen {nombre_rol}")


def auditar(discord, cfg, log, normalizar):
    """Solo lee: dice qué canales vería un recién llegado y un piloto, ahora y después de cerrar."""
    c = cfg.get("bienvenida") or {}
    if not c.get("auditar") or not discord.token:
        return
    ver = 1 << 10
    s = discord.servidor()
    roles = {r["id"]: r for r in discord._api("GET", f"/guilds/{s}/roles")}
    por = lambda n: next((r["id"] for r in roles.values() if normalizar(r["name"]) == normalizar(n)), None)  # noqa: E731
    pil, inv = por(c.get("rol", "PILOTO")), por(c.get("rol_nuevo", "invitado"))
    canales = [x for x in discord._api("GET", f"/guilds/{s}/channels") if x["type"] != 4]
    ahora = {i: int(r["permissions"]) for i, r in roles.items()}
    tras = dict(ahora)
    for i in (s, inv):
        if i:
            tras[i] &= ~ver
    if pil:
        tras[pil] |= ver

    def ve(canal, suyos, base, uid=None):
        suyos = set(suyos) | {s}
        p = 0
        for i in suyos:
            p |= base.get(i, 0)
        if p & ADMIN:
            return True
        ow = {o["id"]: o for o in canal.get("permission_overwrites", [])}
        if s in ow:
            p = p & ~int(ow[s]["deny"]) | int(ow[s]["allow"])
        no = si = 0
        for i in suyos - {s}:
            if i in ow:
                no |= int(ow[i]["deny"])
                si |= int(ow[i]["allow"])
        p = p & ~no | si
        if uid in ow:
            p = p & ~int(ow[uid]["deny"]) | int(ow[uid]["allow"])
        return bool(p & ver)

    nom = lambda l: ", ".join(x["name"] for x in l) or "ninguno"  # noqa: E731
    log(f"Auditoría: Ver canales → everyone {bool(ahora[s] & ver)} · invitado "
        f"{bool(ahora.get(inv, 0) & ver) if inv else 'no existe'} · piloto {bool(ahora.get(pil, 0) & ver)}")
    nuevo, piloto = {inv} - {None}, {inv, pil} - {None}
    log(f"Auditoría: un nuevo ve ahora {sum(ve(x, nuevo, ahora) for x in canales)} de {len(canales)} canales")
    log("Auditoría: un nuevo vería tras cerrar: " + nom([x for x in canales if ve(x, nuevo, tras)]))
    log("Auditoría: un piloto perdería: " + nom(
        [x for x in canales if ve(x, piloto, ahora) and not ve(x, piloto, tras)]))
    cats = {x["id"]: x["name"] for x in discord._api("GET", f"/guilds/{s}/channels") if x["type"] == 4}
    for x in canales:
        ows = []
        for o in x.get("permission_overwrites", []):
            if o["type"] == 1:
                quien = "(usuario)"
            else:
                quien = roles.get(o["id"], {}).get("name", "?")
            a, d = int(o["allow"]), int(o["deny"])
            t = ("+ver" if a & ver else "-ver" if d & ver else "") + \
                ("+esc" if a & (1 << 11) else "-esc" if d & (1 << 11) else "")
            if t:
                ows.append(f"{quien}:{t}")
        log(f"Detalle: {cats.get(x.get('parent_id'), '-')} / {x['name']} t{x['type']} nuevo="
            f"{int(ve(x, nuevo, ahora))}{int(ve(x, nuevo, tras))} | {' '.join(ows)}")
    yo = discord._api("GET", "/users/@me")["id"]
    mis = discord._api("GET", f"/guilds/{s}/members/{yo}")["roles"]
    log(f"Detalle: posiciones invitado={roles[inv]['position'] if inv else 0} piloto={roles[pil]['position']}"
        f" bot={max([roles[i]['position'] for i in mis] or [0])}")
    for m in _miembros(discord, s).values():
        if m["user"].get("bot"):
            antes = [x for x in canales if ve(x, m["roles"], ahora, m["user"]["id"])]
            quita = [x for x in antes if not ve(x, m["roles"], tras, m["user"]["id"])]
            if quita:
                log(f"Auditoría: el bot {m['user']['username']} dejaría de ver {len(quita)} de {len(antes)} canales")
