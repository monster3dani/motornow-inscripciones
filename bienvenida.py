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


def _presentaciones(discord, servidor, canal, desde, textos=None):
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
                    if textos is not None:
                        textos[int(m["id"])] = m.get("content") or ""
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

    # Palabra clave contra los bots de spam. Solo se exige si el bot puede leer los mensajes.
    palabra = normalizar(c.get("palabra", "")) if c.get("palabra") else ""
    if palabra and canal["type"] == 15:
        log("Bienvenida: la palabra clave solo funciona en canales de texto; no la pido")
        palabra = ""
    if palabra and not int(discord._api("GET", "/applications/@me").get("flags") or 0) & (3 << 18):
        log("Bienvenida: palabra clave apagada hasta activar 'Message Content Intent'")
        palabra = ""

    nuevos = sin_palabra = 0
    textos, pendientes = {}, {}
    for pub, autor in _presentaciones(discord, servidor, canal, int(memo["leido"]), textos):
        if dados + nuevos >= MAX_POR_VEZ:
            break
        m = miembros.get(autor)
        if m and not m["user"].get("bot") and rol["id"] not in m["roles"]:
            if palabra and palabra not in normalizar(textos.get(pub, "")):
                sin_palabra += 1
                pendientes[autor] = pub
            else:
                dar(autor)
                nuevos += 1
                pendientes.pop(autor, None)
        memo["leido"] = str(pub)   # solo avanza si ha ido bien
    for autor, pub in list(pendientes.items())[:5]:   # un solo aviso por persona y revisión
        try:
            discord._api("POST", f"/channels/{canal['id']}/messages", {
                "content": c.get("aviso_palabra") or "Te falta la palabra clave. Está en el canal de bienvenida.",
                "message_reference": {"message_id": str(pub), "fail_if_not_exists": False},
                "allowed_mentions": {"parse": [], "replied_user": True}})
        except RuntimeError as e:
            log(f"Bienvenida: no pude avisar de la palabra clave ({e})")
    if sin_palabra:
        log(f"Bienvenida: {sin_palabra} mensajes sin la palabra clave")
    personas = [m for m in miembros.values() if not m["user"].get("bot")]
    con = sum(rol["id"] in m["roles"] for m in personas)
    log(f"Bienvenida: {nuevos} presentaciones nuevas · {con} de {len(personas)} personas tienen {nombre_rol}")



def auditar(discord, cfg, log, normalizar):
    """Solo lee, y no escribe nombres de canales. Comprueba el estado de la entrada."""
    c = cfg.get("bienvenida") or {}
    if not c.get("auditar") or not discord.token:
        return
    ver, esc, hist = 1 << 10, 1 << 11, 1 << 16
    s = discord.servidor()
    roles = {r["id"]: r for r in discord._api("GET", f"/guilds/{s}/roles")}
    canales = [x for x in discord._api("GET", f"/guilds/{s}/channels") if x["type"] != 4]
    base = int(roles[s]["permissions"])

    def puede(x, p):
        for o in x.get("permission_overwrites", []):
            if o["id"] == s:
                p = p & ~int(o["deny"]) | int(o["allow"])
        return p

    for i, n in enumerate(("bienvenido", "presentate", "normativa"), 1):
        for x in canales:
            t = normalizar(x["name"]).strip()
            if t == n or (n != "bienvenido" and n in t):
                p = puede(x, base)
                log(f"Entrada {i}: ver {bool(p & ver)} · escribir {bool(p & esc)} · historial {bool(p & hist)}")
    sin = [puede(x, base & ~ver) for x in canales]
    log(f"Entrada: sin rol se ven {sum(bool(puede(x, base) & ver) for x in canales)} de {len(canales)} canales; "
        f"si everyone no tuviera Ver canales, {sum(bool(p & ver) for p in sin)}, "
        f"y se podría escribir en {sum(bool(p & ver and p & esc) for p in sin)}")
    pil = next((i for i, r in roles.items() if normalizar(r["name"]) == normalizar(c.get("rol", "PILOTO"))), None)
    miembros = _miembros(discord, s)

    def ve(x, suyos, uid=None):
        p = base
        for i in suyos:
            p |= int(roles[i]["permissions"])
        if p & ADMIN:
            return True
        p = puede(x, p)
        ow = {o["id"]: o for o in x.get("permission_overwrites", [])}
        no = si = 0
        for i in suyos:
            if i in ow:
                no |= int(ow[i]["deny"])
                si |= int(ow[i]["allow"])
        p = p & ~no | si
        if uid in ow:
            p = p & ~int(ow[uid]["deny"]) | int(ow[uid]["allow"])
        return bool(p & ver)

    if pil:
        log(f"Entrada: ahora ve sin rol {sum(ve(x, []) for x in canales)} · con PILOTO "
            f"{sum(ve(x, [pil]) for x in canales)} de {len(canales)} canales")
    for m in miembros.values():
        if m["user"].get("bot"):
            n = sum(ve(x, m["roles"], m["user"]["id"]) for x in canales)
            if n < len(canales):
                log(f"Entrada: el bot {m['user']['username']} ve {n} de {len(canales)}")
    yo = discord._api("GET", "/users/@me")["id"]
    mis = miembros[yo]["roles"]
    log(f"Entrada: posiciones del bot {sorted(roles[i]['position'] for i in mis)}")
    personas = [m for m in miembros.values() if not m["user"].get("bot")]
    for n in ("invitado", "PILOTO"):
        for r in roles.values():
            if normalizar(r["name"]) == normalizar(n):
                p = int(r["permissions"])
                log(f"Entrada: {n} posición {r['position']} · ver {bool(p & ver)} · permisos delicados "
                    f"{[b for b in range(53) if p & PELIGROSOS & 1 << b]} · lo tienen "
                    f"{sum(r['id'] in m['roles'] for m in personas)} de {len(personas)} · el bot {r['id'] in mis}")
    for m in miembros.values():
        if m["user"].get("bot") and "mee6" in m["user"]["username"].lower():
            suyos = sorted((roles[i] for i in m["roles"]), key=lambda r: -r["position"])
            log("Entrada: MEE6 " + ", ".join(
                f"[{r['name']} pos {r['position']} admin {bool(int(r['permissions']) & ADMIN)} "
                f"gestiona {bool(int(r['permissions']) & GESTIONAR_ROLES)}]" for r in suyos))


def ocultar(discord, cfg, estado, log, normalizar):
    """Una sola vez: quita a everyone 'Ver canal' en todo menos en los canales de entrada."""
    c = cfg.get("bienvenida") or {}
    visibles = c.get("solo_visibles")
    memo = estado.setdefault("bienvenida", {})
    if not visibles or not discord.token or memo.get("ocultados") is not None:
        return
    ver = 1 << 10
    s = discord.servidor()
    roles = {r["id"]: r for r in discord._api("GET", f"/guilds/{s}/roles")}
    pil = [r for r in roles.values() if normalizar(r["name"]) == normalizar(c.get("rol", "PILOTO"))]
    if int(roles[s]["permissions"]) & ver or len(pil) != 1 or not int(pil[0]["permissions"]) & ver:
        log("Ocultar: antes hay que quitar 'Ver canales' a everyone y dárselo a PILOTO. No toco nada.")
        return
    pil = pil[0]["id"]
    canales = [x for x in discord._api("GET", f"/guilds/{s}/channels") if x["type"] != 4]
    quedan = [x for x in canales if normalizar(x["name"]).strip() in visibles]
    if len(quedan) != len(visibles):
        log(f"Ocultar: encuentro {len(quedan)} canales de entrada y esperaba {len(visibles)}. No toco nada.")
        return
    tocar = []
    for x in canales:
        ow = {o["id"]: o for o in x.get("permission_overwrites", [])}
        if x in quedan or s not in ow or not int(ow[s]["allow"]) & ver:
            continue
        if pil in ow and int(ow[pil]["deny"]) & ver:
            continue
        tocar.append((x, ow[s]))
    if len(tocar) > 15:
        log(f"Ocultar: serían {len(tocar)} canales, más de lo previsto. No toco nada.")
        return
    copia, fallos = {}, 0
    for x, o in tocar:
        try:
            discord._api("PUT", f"/channels/{x['id']}/permissions/{s}",
                         {"type": 0, "allow": str(int(o["allow"]) & ~ver), "deny": o["deny"]})
            copia[x["id"]] = [o["allow"], o["deny"]]
            time.sleep(float(c.get("pausa", 1.0)))
        except RuntimeError as e:
            fallos += 1
            log(f"Ocultar: ! {x['name']}: {e}")
    memo["ocultados"] = copia
    log(f"Ocultar: {len(copia)} canales cambiados, {fallos} sin poder cambiar")
