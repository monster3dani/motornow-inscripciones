#!/usr/bin/env python3
"""
Vigilante de inscripciones MotorNow
-----------------------------------
Mira los campeonatos del servidor ACSM y publica en Discord cada piloto
que se inscribe (y, si se quiere, cada baja).

- Descubre solo los campeonatos desde la página /championships.
- Elige el canal de Discord según el nombre del campeonato (config.json).
- Recuerda lo ya publicado en estado.json para no repetir.

No necesita instalar nada: solo Python 3.
"""
import datetime as dt
import html
import json
import os
import re
import ssl
import unicodedata  # noqa: F401
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

import bienvenida

AQUI = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(AQUI, "config.json")
ESTADO = os.path.join(AQUI, "estado.json")
UA = "MotorNow-Inscripciones/1.0 (+https://motornow.net)"
UUID_RE = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- red
def descargar(url, intentos=3):
    ctx = ssl.create_default_context()
    if os.environ.get("SIN_VERIFICAR_SSL") == "1":
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    ultimo = None
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            ultimo = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"No se pudo leer {url}: {ultimo}")


def enviar_discord(webhook, payload, fichero=None):
    if fichero:
        datos, tipo = multipart(payload, fichero)
    else:
        datos, tipo = json.dumps(payload).encode("utf-8"), "application/json"
    for _ in range(5):
        req = urllib.request.Request(
            webhook, data=datos, method="POST",
            headers={"Content-Type": tipo, "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30):
                time.sleep(1.2)  # Discord: no ir demasiado rápido
                return True
        except urllib.error.HTTPError as e:
            if e.code == 429:  # demasiadas peticiones, esperar lo que pida
                try:
                    espera = float(json.loads(e.read()).get("retry_after", 2))
                except Exception:  # noqa: BLE001
                    espera = 2
                time.sleep(espera + 0.5)
                continue
            log(f"  ! Discord respondió {e.code}: {e.read()[:200]!r}")
            return False
        except Exception as e:  # noqa: BLE001
            log(f"  ! Error enviando a Discord: {e}")
            time.sleep(3)
    return False


# ---------------------------------------------------------------- lectura de la página
class LectorCampeonato(HTMLParser):
    """Saca de la página del campeonato: título, si la inscripción está abierta,
    y las tablas de la pestaña Entrants y Registrations."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.titulo = ""
        self.inscripcion_abierta = False
        self.tablas = {"entrants": [], "registrations": []}
        self.cabeceras = {"entrants": [], "registrations": []}
        self.libres = {"entrants": None, "registrations": None}
        self._pila_div = []          # id de cada div abierto
        self._en_h1 = False
        self._seccion = None
        self._en_th = False
        self._en_td = False
        self._fila = None
        self._celda = ""
        self._colspan = False

    def _seccion_actual(self):
        for d in reversed(self._pila_div):
            if d in ("entrants", "registrations"):
                return d
        return None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "div":
            self._pila_div.append(a.get("id") or "")
        elif tag == "h1" and not self.titulo:
            self._en_h1 = True
        elif tag == "a" and re.search(r"/sign-up", a.get("href") or ""):
            self.inscripcion_abierta = True
        elif tag == "tr":
            self._seccion = self._seccion_actual()
            self._fila = [] if self._seccion else None
        elif tag == "th" and self._seccion:
            self._en_th, self._celda = True, ""
        elif tag == "td" and self._fila is not None:
            self._en_td, self._celda = True, ""
            self._colspan = "colspan" in a

    def handle_endtag(self, tag):
        if tag == "div" and self._pila_div:
            self._pila_div.pop()
        elif tag == "h1":
            self._en_h1 = False
        elif tag == "th" and self._en_th:
            self._en_th = False
            self.cabeceras[self._seccion].append(limpiar(self._celda))
        elif tag == "td" and self._en_td:
            self._en_td = False
            texto = limpiar(self._celda)
            if self._colspan:
                m = re.search(r"(\d+)\s+open slot", texto)
                if m:
                    self.libres[self._seccion] = int(m.group(1))
                elif re.search(r"no open slots|full", texto, re.I):
                    self.libres[self._seccion] = 0
                self._fila = None
            elif self._fila is not None:
                self._fila.append(texto)
        elif tag == "tr":
            if self._fila and self._seccion and len(self._fila) >= 3:
                self.tablas[self._seccion].append(self._fila)
            self._fila = None

    def handle_data(self, data):
        if self._en_h1:
            self.titulo += data
        if self._en_th or self._en_td:
            self._celda += data


def limpiar(t):
    return re.sub(r"\s+", " ", html.unescape(t or "")).strip()


def a_pilotos(cabeceras, filas):
    """Convierte filas de tabla en diccionarios usando los nombres de columna."""
    idx = {}
    for i, c in enumerate(cabeceras):
        c2 = c.lower()
        if c2 in ("#", "nº", "no", "number") or c == "\u0023":
            idx["dorsal"] = i
        elif "driver" in c2:
            idx["piloto"] = i
        elif "team" in c2:
            idx["equipo"] = i
        elif "car" in c2:
            idx["coche"] = i
        elif "status" in c2:
            idx["estado"] = i
    pilotos = []
    for f in filas:
        def col(k):
            i = idx.get(k)
            return f[i] if i is not None and i < len(f) else ""
        coche, skin = col("coche"), ""
        if " / " in coche:
            coche, skin = coche.rsplit(" / ", 1)
        p = {"dorsal": col("dorsal"), "piloto": col("piloto"), "equipo": col("equipo"),
             "coche": coche, "skin": skin, "estado": col("estado")}
        if p["piloto"]:
            pilotos.append(p)
    return pilotos


def leer_campeonato(base, cid):
    url = f"{base}/championship/{cid}"
    lector = LectorCampeonato()
    lector.feed(descargar(url))
    entrants = a_pilotos(lector.cabeceras["entrants"], lector.tablas["entrants"])
    registros = a_pilotos(lector.cabeceras["registrations"], lector.tablas["registrations"])
    libres = lector.libres["entrants"]
    if libres is None:
        libres = lector.libres["registrations"]
    return {
        "id": cid, "url": url, "titulo": limpiar(lector.titulo) or cid,
        "abierta": lector.inscripcion_abierta,
        "inscritos": entrants, "registros": registros, "libres": libres,
    }


def descubrir_campeonatos(base):
    pagina = descargar(f"{base}/championships")
    ids = []
    for cid in re.findall(r"/championship/(" + UUID_RE + r")", pagina):
        if cid not in ids:
            ids.append(cid)
    return ids


# ---------------------------------------------------------------- Discord
def elegir_canal(titulo, cfg):
    t = " " + re.sub(r"[^A-Z0-9]+", " ", titulo.upper()) + " "
    for canal in cfg["canales"]:
        for palabra in canal["palabras"]:
            p = " " + re.sub(r"[^A-Z0-9]+", " ", palabra.upper()).strip() + " "
            if p in t:
                return canal
    return cfg.get("canal_por_defecto")


def color_int(hexa):
    try:
        return int(hexa.lstrip("#"), 16)
    except Exception:  # noqa: BLE001
        return 0xFF3700


def clave(p):
    return f"{p['piloto'].lower()}|{p['coche'].lower()}"


def dorsal_de_skin(skin):
    """El número que lleve el nombre de la skin: "73 Mar" → 73, "TSR 021 Ruben" → 21."""
    m = re.search(r"(?<!\d)(\d{1,3})(?!\d)", skin or "")
    if not m:
        return ""
    n = m.group(1)
    return n.lstrip("0") or n


def es_pendiente(skin, cfg):
    """¿Es la skin comodín de quien todavía está haciendo la suya?"""
    marca = _clave_skin(cfg.get("skin_pendiente", "pendiente"))
    return bool(marca) and marca in _clave_skin(skin)


def ficha_alta(camp, p, canal, total, estrena=False, pendiente=False):
    campos = []
    if p["dorsal"]:
        campos.append({"name": "📝 Inscripción", "value": f"Nº {p['dorsal']}", "inline": True})
    campos.append({"name": "👤 Piloto", "value": p["piloto"], "inline": True})
    dorsal = "" if pendiente else dorsal_de_skin(p["skin"])
    if dorsal:
        campos.append({"name": "#️⃣ Dorsal", "value": dorsal, "inline": True})
    if p["equipo"]:
        campos.append({"name": "🛡️ Equipo", "value": p["equipo"], "inline": True})
    campos.append({"name": "🏎️ Coche", "value": p["coche"] or "—", "inline": True})
    if p["skin"]:
        campos.append({"name": "🎨 Skin", "value": "En preparación" if pendiente else p["skin"],
                       "inline": True})
    plazas = f"{total} inscritos"
    if camp["libres"] is not None:
        plazas += f" · {camp['libres']} plazas libres"
    campos.append({"name": "📊 Plazas", "value": plazas, "inline": False})
    return {
        "username": "MotorNow Inscripciones",
        "embeds": [{
            "title": f"🎨 {p['piloto']} estrena skin" if estrena
            else f"{canal.get('emoji', '🏁')} Nuevo piloto inscrito",
            "description": f"**[{camp['titulo']}]({camp['url']})**",
            "color": color_int(canal.get("color", "#FF3700")),
            "fields": campos,
            "footer": {"text": "Inscríbete tú también desde el enlace del campeonato"},
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        }],
    }


def ficha_tarjeta(camp, p, canal, total, skin_img, estrena=False, pendiente=False):
    """Ficha con la tarjeta dibujada (diseño 3). Devuelve (payload, fichero) o None."""
    try:
        import tarjeta
    except Exception as e:  # noqa: BLE001
        log(f"  ! No puedo dibujar la tarjeta ({e}); uso la ficha normal")
        return None
    plazas = f"{total} inscritos"
    if camp["libres"] is not None:
        plazas += f" · {camp['libres']} plazas libres"
    try:
        png = tarjeta.crear(
            campeonato=camp["titulo"], piloto=p["piloto"], equipo=p["equipo"], coche=p["coche"],
            skin=p["skin"], dorsal="" if pendiente else dorsal_de_skin(p["skin"]),
            inscripcion=p["dorsal"], plazas=plazas, skin_bytes=skin_img[0] if skin_img else None,
            rotulo="ESTRENA SKIN" if estrena else "NUEVO PILOTO INSCRITO",
            texto_skin="SKIN EN PREPARACIÓN" if pendiente else None)
    except Exception as e:  # noqa: BLE001
        log(f"  ! Falló la tarjeta ({e}); uso la ficha normal")
        return None
    # Imagen suelta, sin ficha alrededor: Discord la enseña más grande.
    # Los < > del enlace evitan que Discord añada una vista previa debajo.
    payload = {
        "username": "MotorNow Inscripciones",
        "content": (f"🎨 **{p['piloto']} estrena skin**" if estrena
                    else f"{canal.get('emoji', '🏁')} **Nuevo piloto inscrito**")
                   + f" · [Inscríbete tú también](<{camp['url']}>)",
        "allowed_mentions": {"parse": []},
    }
    return payload, (png, "tarjeta.png")


def ficha_baja(camp, p, canal, total):
    texto = f"**{p['piloto']}** ya no está inscrito"
    if p["coche"]:
        texto += f" ({p['coche']})"
    libres = f" · {camp['libres']} plazas libres" if camp["libres"] is not None else ""
    return {
        "username": "MotorNow Inscripciones",
        "embeds": [{
            "title": "👋 Baja en el campeonato",
            "description": f"{texto}\n[{camp['titulo']}]({camp['url']})\n📊 {total} inscritos{libres}",
            "color": 0x6B7280,
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        }],
    }




# ---------------------------------------------------------------- imágenes de las skins
def _clave_skin(t):
    return re.sub(r"[^a-z0-9]+", "", (t or "").lower())


class Skins:
    """Encuentra la imagen de la skin de un piloto en la web del servidor."""

    def __init__(self):
        self.coches = {}   # (servidor, nombre coche) -> (id_coche, {clave_skin: carpeta}) o None

    def _buscar_coche(self, base, nombre):
        objetivo = normalizar(nombre)
        candidatos = []
        for url in (f"{base}/cars?q={urllib.parse.quote(nombre)}", f"{base}/cars"):
            try:
                pagina = descargar(url, intentos=1)
            except Exception:  # noqa: BLE001
                continue
            for m in re.finditer(r'href="/cars?/([A-Za-z0-9_.\-]+)"', pagina):
                cid = m.group(1)
                trozo = limpiar(re.sub(r"<[^>]+>", " ", pagina[m.end():m.end() + 600]))
                if cid not in candidatos and (objetivo in normalizar(trozo) or objetivo in normalizar(cid)):
                    candidatos.append(cid)
            if candidatos:
                break
        for cid in candidatos[:5]:
            for ruta in (f"/car/{cid}", f"/cars/{cid}"):
                try:
                    pagina = descargar(base + ruta, intentos=1)
                except Exception:  # noqa: BLE001
                    continue
                m = re.search(r"<h1[^>]*>(.*?)</h1>", pagina, re.S)
                titulo = limpiar(re.sub(r"<[^>]+>", " ", m.group(1))) if m else ""
                if normalizar(titulo) != objetivo:
                    continue
                skins = {}
                for sm in re.finditer(r'data-skin="([^"]+)"', pagina):
                    carpeta = html.unescape(sm.group(1))
                    etiqueta = re.search(r'title="([^"]*)"[^>]*data-skin="' + re.escape(sm.group(1)) + '"', pagina)
                    skins[_clave_skin(carpeta)] = carpeta
                    if etiqueta:
                        skins[_clave_skin(html.unescape(etiqueta.group(1)))] = carpeta
                return cid, skins
        return None

    def imagen(self, base, coche, skin):
        """Devuelve (bytes, nombre_fichero) o None."""
        if not coche or not skin:
            return None
        k = (base, coche)
        if k not in self.coches:
            try:
                self.coches[k] = self._buscar_coche(base, coche)
            except Exception as e:  # noqa: BLE001
                log(f"  ! No encontré el coche {coche}: {e}")
                self.coches[k] = None
        datos = self.coches[k]
        if not datos:
            return None
        cid, skins = datos
        carpeta = skins.get(_clave_skin(skin))
        if not carpeta:
            return None
        url = f"{base}/content/cars/{cid}/skins/{urllib.parse.quote(carpeta)}/preview.jpg"
        try:
            ctx = ssl.create_default_context()
            if os.environ.get("SIN_VERIFICAR_SSL") == "1":
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
                datos_img = r.read()
            if len(datos_img) > 7_500_000 or not datos_img:
                return None
            return datos_img, "skin.jpg"
        except Exception as e:  # noqa: BLE001
            log(f"  ! No pude bajar la imagen de la skin: {e}")
            return None


def multipart(payload, fichero):
    """Prepara un mensaje de Discord con un archivo adjunto."""
    limite = "----MotorNow" + os.urandom(8).hex()
    contenido, nombre = fichero
    partes = [
        f"--{limite}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
        f"Content-Type: application/json\r\n\r\n".encode() + json.dumps(payload).encode() + b"\r\n",
        f"--{limite}\r\nContent-Disposition: form-data; name=\"files[0]\"; filename=\"{nombre}\"\r\n"
        f"Content-Type: {'image/png' if nombre.endswith('.png') else 'image/jpeg'}\r\n\r\n".encode()
        + contenido + b"\r\n",
        f"--{limite}--\r\n".encode(),
    ]
    return b"".join(partes), f"multipart/form-data; boundary={limite}"

# ---------------------------------------------------------------- bot de Discord
API = os.environ.get("DISCORD_API", "https://discord.com/api/v10")
PALABRAS_VACIAS = {"inscripciones", "inscripcion", "inscribete", "inscribirse", "series", "serie",
                   "motornow", "mn", "campeonato", "championship", "de", "la", "el", "los", "las"}


def normalizar(texto):
    import unicodedata
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"formula[\s_-]*1\b|formula[\s_-]*one\b", " f1 ", t)
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", t).split()) + " "


def puntuar_canal(nombre_canal, titulo, coche):
    """Cuánto encaja un canal con un campeonato y un coche. 0 = nada."""
    canal = normalizar(nombre_canal)
    palabras = [w for w in canal.split() if w not in PALABRAS_VACIAS]
    if not palabras:
        return 0
    nc = normalizar(coche)
    if len(nc.strip()) >= 3 and nc in canal:
        return 1000 + len(nc)                       # el mod está en el nombre del canal
    t = set(normalizar(titulo).split())
    utiles = [w for w in palabras if len(w) >= 2 and not w.isdigit()]
    aciertos = sum(1 for w in utiles if w in t)
    # a igualdad, gana el canal con menos palabras de sobra
    return aciertos * 10 - (len(palabras) - aciertos) * 0.1 if aciertos else 0


class Discord:
    """Publica con el bot (elige el canal) o, si no hay bot, con el webhook general."""

    def __init__(self, cfg, estado):
        self.cfg = cfg
        self.estado = estado
        self.token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
        self.webhook = os.environ.get("WEBHOOK_INSCRIPCIONES", "").strip()
        self.canales = None       # [(id, nombre)] de la categoría de inscripciones
        self._servidor = None
        self.general = None       # id del canal general (inscribete)

    def _api(self, metodo, ruta, datos=None, fichero=None):
        if fichero:
            cuerpo, tipo = multipart(datos, fichero)
        else:
            cuerpo = json.dumps(datos).encode() if datos is not None else None
            tipo = "application/json"
        for _ in range(5):
            req = urllib.request.Request(API + ruta, data=cuerpo, method=metodo, headers={
                "Authorization": f"Bot {self.token}", "User-Agent": UA,
                "Content-Type": tipo})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    texto = r.read().decode()
                    return json.loads(texto) if texto else {}
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    try:
                        espera = float(json.loads(e.read()).get("retry_after", 2))
                    except Exception:  # noqa: BLE001
                        espera = 2
                    time.sleep(espera + 0.5)
                    continue
                raise RuntimeError(f"Discord {e.code}: {e.read()[:300]!r}")
        raise RuntimeError("Discord no responde (demasiadas peticiones)")

    def _conectar_una_vez(self):
        """Discord pide que un bot se conecte al menos una vez antes de escribir."""
        if self.estado.get("bot_conectado"):
            return
        try:
            import websocket  # paquete websocket-client
        except ImportError:
            log("  (no está websocket-client; me salto la conexión inicial del bot)")
            return
        try:
            ws = websocket.create_connection("wss://gateway.discord.gg/?v=10&encoding=json", timeout=20)
            json.loads(ws.recv())  # hello
            ws.send(json.dumps({"op": 2, "d": {"token": self.token, "intents": 1,
                                                "properties": {"os": "linux", "browser": "motornow",
                                                               "device": "motornow"}}}))
            for _ in range(10):
                msg = json.loads(ws.recv())
                if msg.get("t") == "READY":
                    self.estado["bot_conectado"] = True
                    log("  Bot conectado a Discord por primera vez ✔")
                    break
            ws.close()
        except Exception as e:  # noqa: BLE001
            log(f"  ! No pude hacer la conexión inicial del bot: {e}")

    def servidor(self):
        if self._servidor:
            return self._servidor
        servidor = str(self.cfg.get("discord_servidor_id") or os.environ.get("DISCORD_SERVIDOR_ID", "")).strip()
        if not servidor:
            guilds = self._api("GET", "/users/@me/guilds")
            if len(guilds) != 1:
                raise RuntimeError("El bot está en varios servidores: pon discord_servidor_id en config.json")
            servidor = guilds[0]["id"]
        self._servidor = servidor
        return servidor

    def _cargar_canales(self):
        if self.canales is not None:
            return
        self.canales = []
        self._conectar_una_vez()
        servidor = self.servidor()
        todos = self._api("GET", f"/guilds/{servidor}/channels")
        nombre_cat = normalizar(self.cfg.get("categoria_inscripciones", "INSCRIPCIONES")).strip()
        cats = {c["id"] for c in todos if c.get("type") == 4 and nombre_cat in normalizar(c["name"])}
        nombre_general = normalizar(self.cfg.get("canal_general", "inscribete")).strip()
        for c in todos:
            if c.get("type") not in (0, 5):
                continue
            if c.get("parent_id") in cats:
                self.canales.append((c["id"], c["name"]))
                if nombre_general and nombre_general in normalizar(c["name"]):
                    self.general = c["id"]
        log(f"  Canales de inscripciones: {', '.join(n for _, n in self.canales) or 'ninguno'}")

    def destino(self, camp, piloto):
        """Devuelve (id_canal, nombre) o (None, motivo)."""
        if not self.token:
            return None, "webhook general"
        self._cargar_canales()
        mejor, puntos = None, 0
        for cid, nombre in self.canales:
            if cid == self.general:
                continue
            pts = puntuar_canal(nombre, camp["titulo"], piloto.get("coche", ""))
            if pts > puntos:
                mejor, puntos = (cid, nombre), pts
        if mejor:
            return mejor
        if self.general:
            return self.general, "canal general"
        return None, "webhook general"

    def enviar(self, payload, canal_id, fichero=None, alternativa=None):
        if fichero:
            payload = json.loads(json.dumps(payload))
            if payload.get("embeds"):
                payload["embeds"][0]["image"] = {"url": f"attachment://{fichero[1]}"}
            payload["attachments"] = [{"id": 0, "filename": fichero[1]}]
        if canal_id and self.token:
            datos = {k: v for k, v in payload.items() if k != "username"}
            try:
                self._api("POST", f"/channels/{canal_id}/messages", datos, fichero)
                time.sleep(1.0)
                return True
            except Exception as e:  # noqa: BLE001
                if fichero:
                    log(f"  ! El bot no pudo publicar con imagen ({e}); pruebo sin imagen "
                        "(¿le falta el permiso Adjuntar archivos?)")
                    if alternativa:
                        sin_img = {k: v for k, v in alternativa.items() if k != "username"}
                    else:
                        sin_img = json.loads(json.dumps(datos))
                        for emb in sin_img.get("embeds", []):
                            emb.pop("image", None)
                        sin_img.pop("attachments", None)
                    try:
                        self._api("POST", f"/channels/{canal_id}/messages", sin_img)
                        time.sleep(1.0)
                        return True
                    except Exception as e2:  # noqa: BLE001
                        e = e2
                log(f"  ! El bot no pudo publicar ({e}); pruebo con el webhook")
        if self.webhook:
            return enviar_discord(self.webhook, payload, fichero)
        log("  ! No hay bot ni webhook configurados: no publico")
        return False

# ---------------------------------------------------------------- principal
def cargar_json(ruta, defecto):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return defecto


def guardar_estado(estado):
    with open(ESTADO, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")


def main():
    cfg = cargar_json(CONFIG, None)
    if not cfg:
        sys.exit("Falta config.json")
    servidores = cfg.get("servidores") or [cfg["servidor"]]
    servidores = [x.rstrip("/") for x in servidores if x]
    estado = cargar_json(ESTADO, {"campeonatos": {}})
    estado.setdefault("campeonatos", {})
    # La primera vez que se usa el programa no se publica lo que ya había.
    # Un campeonato que aparezca más tarde sí publica a sus primeros inscritos.
    primera_ejecucion = not estado["campeonatos"] and "ultimo_dia_revisado" not in estado
    simulacion = os.environ.get("SIMULACION") == "1"

    # Servidores nuevos: sus campeonatos se apuntan sin publicar la primera vez
    vistos = set(estado.get("servidores_vistos", []))
    if not vistos and estado["campeonatos"]:
        vistos = {servidores[0]}  # el primero ya estaba antes de existir esta lista
    servidores_nuevos = {b for b in servidores if b not in vistos}

    lista = []  # (servidor, id)
    for base in servidores:
        try:
            for cid in descubrir_campeonatos(base):
                lista.append((base, cid))
        except Exception as e:  # noqa: BLE001
            log(f"! No pude leer la lista de campeonatos de {base}: {e}")
    for extra in cfg.get("campeonatos_extra", []):
        m = re.search(UUID_RE, extra)
        if not m:
            continue
        base = extra.split("/championship/")[0].rstrip("/") if "/championship/" in extra else servidores[0]
        if (base, m.group(0)) not in lista:
            lista.append((base, m.group(0)))
    ignorar = {re.search(UUID_RE, x).group(0) for x in cfg.get("campeonatos_ignorados", [])
               if re.search(UUID_RE, x)}
    log(f"Servidores: {len(servidores)} · campeonatos encontrados: {len(lista)}")

    discord = Discord(cfg, estado)
    skins = Skins()
    errores = 0
    for base, cid in lista:
        if cid in ignorar:
            continue
        try:
            camp = leer_campeonato(base, cid)
        except Exception as e:  # noqa: BLE001
            log(f"! {cid}: {e}")
            errores += 1
            continue

        previo = estado["campeonatos"].get(cid)
        if cfg.get("solo_con_inscripcion_abierta", True) and not camp["abierta"] and previo is None:
            log(f"- {camp['titulo']}: sin inscripción abierta, lo ignoro")
            continue

        canal = elegir_canal(camp["titulo"], cfg)  # emoji y color de la ficha
        actuales = {clave(p): p for p in camp["inscritos"]}
        log(f"- {camp['titulo']}: {len(actuales)} inscritos, {camp['libres']} libres")
        # Solicitudes enviadas que aún no están en la lista de inscritos (pendientes o rechazadas)
        dentro = {p["piloto"].lower() for p in camp["inscritos"]}
        for r in camp["registros"]:
            if r["piloto"].lower() not in dentro:
                log(f"  ? solicitud sin plaza: {r['piloto']} ({r['coche']}) · estado: {r['estado'] or 'desconocido'}")

        nuevo_sin_publicar = primera_ejecucion or base in servidores_nuevos
        if previo is None and nuevo_sin_publicar and not cfg.get("primera_vez_publicar_existentes", False):
            log("  (primera vez que lo veo: guardo los inscritos actuales sin publicar)")
            estado["campeonatos"][cid] = {
                "titulo": camp["titulo"], "inscritos": sorted(actuales),
                "nombres": {k: {"piloto": p["piloto"], "coche": p["coche"], "skin": p["skin"]}
                            for k, p in actuales.items()}}
            continue

        conocidos = set((previo or {}).get("inscritos", []))
        nuevos = [actuales[k] for k in actuales if k not in conocidos]
        bajas = [k for k in conocidos if k not in actuales] if cfg.get("avisar_bajas", True) else []

        # Pilotos ya publicados que han cambiado de skin: se anuncia su skin nueva.
        # Si no sabíamos cuál llevaban (datos antiguos) o vuelven a la comodín, solo se apunta.
        antes = (previo or {}).get("nombres", {})
        estrenos = [p for k, p in actuales.items()
                    if k in conocidos and "skin" in antes.get(k, {})
                    and p["skin"] and _clave_skin(p["skin"]) != _clave_skin(antes[k]["skin"])
                    and not es_pendiente(p["skin"], cfg)
                    ] if cfg.get("avisar_cambio_skin", True) else []
        sin_avisar = set()

        publicados = set(conocidos)
        total = len(actuales)
        for p, estrena in [(p, False) for p in nuevos] + [(p, True) for p in estrenos]:
            pendiente = es_pendiente(p["skin"], cfg)
            try:
                dest, nombre_dest = discord.destino(camp, p)
            except Exception as e:  # noqa: BLE001
                log(f"  ! No pude leer los canales de Discord: {e}")
                dest, nombre_dest = None, "webhook general"
            imagen = skins.imagen(base, p["coche"], p["skin"]) \
                if cfg.get("imagen_skin", True) and not pendiente else None
            hecha = ficha_tarjeta(camp, p, canal, total, imagen, estrena, pendiente) \
                if cfg.get("tarjeta", True) else None
            texto = ficha_alta(camp, p, canal, total, estrena, pendiente)
            if hecha:
                payload, adjunto = hecha
                tipo = "tarjeta con skin" if imagen else "tarjeta"
            else:
                payload, adjunto = texto, imagen
                tipo = "ficha con imagen" if imagen else "ficha"
            log(f"  {'* skin nueva' if estrena else '+ alta'}: {p['piloto']} ({p['coche']} / {p['skin']}) → {nombre_dest} [{tipo}]")
            ok = True if simulacion else discord.enviar(
                payload, dest, adjunto, alternativa=texto)
            if ok:
                publicados.add(clave(p))
            elif estrena:
                sin_avisar.add(clave(p))  # se reintenta en la próxima revisión
        for k in bajas:
            piloto, coche = (k.split("|", 1) + [""])[:2]
            datos = (previo or {}).get("nombres", {}).get(k, {"piloto": piloto, "coche": coche})
            try:
                dest, nombre_dest = discord.destino(camp, datos)
            except Exception as e:  # noqa: BLE001
                log(f"  ! No pude leer los canales de Discord: {e}")
                dest, nombre_dest = None, "webhook general"
            log(f"  - baja: {datos['piloto']} → {nombre_dest}")
            ok = True if simulacion else discord.enviar(ficha_baja(camp, datos, canal, total), dest)
            if ok:
                publicados.discard(k)

        nombres = dict((previo or {}).get("nombres", {}))
        for k, p in actuales.items():
            if k in sin_avisar:
                continue
            nombres[k] = {"piloto": p["piloto"], "coche": p["coche"], "skin": p["skin"]}
        nombres = {k: v for k, v in nombres.items() if k in publicados}
        estado["campeonatos"][cid] = {"titulo": camp["titulo"], "inscritos": sorted(publicados),
                                      "nombres": nombres}

    if not simulacion:
        try:  # si esto falla, las inscripciones siguen funcionando igual
            bienvenida.revisar(discord, cfg, estado, log, normalizar)
            bienvenida.ocultar(discord, cfg, estado, log, normalizar)
            bienvenida.auditar(discord, cfg, log, normalizar)
        except Exception as e:  # noqa: BLE001
            log(f"! Bienvenida: {e}")

    estado["servidores_vistos"] = sorted(vistos | {b for b in servidores})
    # Marca diaria: mantiene vivo el repositorio para que GitHub no pare el horario
    estado["ultimo_dia_revisado"] = dt.date.today().isoformat()
    guardar_estado(estado)
    if errores and errores == len(lista):
        sys.exit(1)


if __name__ == "__main__":
    main()
