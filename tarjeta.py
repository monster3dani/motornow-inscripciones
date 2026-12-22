"""Tarjeta de inscripción estilo televisión (diseño 3)."""
import io
import os

from PIL import Image, ImageChops, ImageDraw, ImageFont

AQUI = os.path.dirname(os.path.abspath(__file__))
REC = os.path.join(AQUI, "recursos")
ANTON = os.path.join(REC, "Anton-Regular.ttf")
INTER = os.path.join(REC, "Inter-Bold.otf")
LOGO = os.path.join(REC, "logo.png")

S = 2
W, H = 1200, 420
ROJO, AMARILLO, BLANCO = (255, 18, 18), (255, 212, 0), (255, 255, 255)
GRIS, NEGRO, TINTA = (160, 165, 175), (8, 8, 10), (12, 12, 14)


def _f(path, px):
    return ImageFont.truetype(path, int(px * S))


def _ajustar(dr, texto, path, px, ancho, minimo=14):
    while px > minimo:
        f = _f(path, px)
        if dr.textlength(texto, font=f) <= ancho * S:
            return f
        px -= 2
    return _f(path, minimo)


def _recortar(dr, texto, font, ancho):
    if dr.textlength(texto, font=font) <= ancho * S:
        return texto
    while texto and dr.textlength(texto + "…", font=font) > ancho * S:
        texto = texto[:-1]
    return texto.rstrip() + "…"


def _cubrir(img, w, h):
    r = max(w / img.width, h / img.height)
    img = img.resize((int(img.width * r) + 1, int(img.height * r) + 1), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def crear(campeonato, piloto, equipo, coche, skin, dorsal, inscripcion, plazas, skin_bytes=None,
          rotulo="NUEVO PILOTO INSCRITO", texto_skin=None):
    """Devuelve la tarjeta en PNG (bytes)."""
    im = Image.new("RGB", (W * S, H * S), NEGRO)
    logo = Image.open(LOGO).convert("RGBA")

    # --- coche a la derecha (o logo grande si no hay imagen)
    cw = 760
    coche_img = None
    if skin_bytes:
        try:
            coche_img = _cubrir(Image.open(io.BytesIO(skin_bytes)).convert("RGB"), cw * S, H * S)
        except Exception:  # noqa: BLE001
            coche_img = None
    if coche_img is not None:
        im.paste(coche_img, ((W - cw) * S, 0))
        grad = Image.linear_gradient("L").rotate(90).resize((520 * S, H * S))
        im.paste(Image.new("RGB", grad.size, NEGRO), ((W - cw) * S, 0), ImageChops.invert(grad))
    else:
        big = logo.resize((int(logo.width * 300 * S / logo.height), 300 * S), Image.LANCZOS)
        alpha = big.getchannel("A").point(lambda a: a * 0.35)
        big.putalpha(alpha)
        im.paste(big, ((W - 40) * S - big.width, 60 * S), big)

    dr = ImageDraw.Draw(im)

    # --- cabecera: logo + campeonato
    lg = logo.resize((int(logo.width * 52 * S / logo.height), 52 * S), Image.LANCZOS)
    im.paste(lg, (40 * S, 34 * S), lg)
    hx = 52 + lg.width / S
    dr.text((hx * S, 40 * S), rotulo, font=_f(INTER, 15), fill=AMARILLO)
    fc = _ajustar(dr, campeonato, INTER, 20, 600 - hx)
    dr.text((hx * S, 62 * S), _recortar(dr, campeonato, fc, 640 - hx), font=fc, fill=BLANCO)

    # --- rótulo: dorsal (rojo) + nombre (blanco) + equipo/coche (amarillo)
    y = 120
    x = 40
    if dorsal:
        dr.rectangle((x * S, y * S, (x + 110) * S, (y + 110) * S), fill=ROJO)
        fd = _ajustar(dr, dorsal, ANTON, 78, 96)
        tw = dr.textlength(dorsal, font=fd) / S
        bb = dr.textbbox((0, 0), dorsal, font=fd)
        th = (bb[3] - bb[1]) / S
        dr.text(((x + 55 - tw / 2) * S, (y + 55 - th / 2) * S - bb[1]), dorsal, font=fd, fill=BLANCO)
        x += 110
    else:
        dr.rectangle((x * S, y * S, (x + 12) * S, (y + 110) * S), fill=ROJO)
        x += 12
    fin = 640
    dr.rectangle((x * S, y * S, fin * S, (y + 72) * S), fill=BLANCO)
    nombre = piloto.upper()
    fn = _ajustar(dr, nombre, ANTON, 54, fin - x - 40, minimo=30)
    nombre = _recortar(dr, nombre, fn, fin - x - 40)
    bb = dr.textbbox((0, 0), nombre, font=fn)
    dr.text(((x + 20) * S, (y + 36) * S - (bb[1] + bb[3]) / 2), nombre, font=fn, fill=TINTA)
    dr.rectangle((x * S, (y + 72) * S, fin * S, (y + 110) * S), fill=AMARILLO)
    sub = "  ·  ".join(t for t in (equipo.upper(), coche.upper()) if t)
    fs = _ajustar(dr, sub, INTER, 18, fin - x - 40, minimo=12)
    sub = _recortar(dr, sub, fs, fin - x - 40)
    bb = dr.textbbox((0, 0), sub or "·", font=fs)
    dr.text(((x + 20) * S, (y + 91) * S - (bb[1] + bb[3]) / 2), sub, font=fs, fill=TINTA)

    # --- datos de abajo
    fg = _f(INTER, 17)
    yy = 262
    if texto_skin or skin:
        dr.text((40 * S, yy * S), _recortar(dr, texto_skin or f"SKIN  {skin.upper()}", fg, 600), font=fg,
                fill=AMARILLO if texto_skin else GRIS)
        yy += 30
    linea = "  ·  ".join(t for t in (f"INSCRIPCIÓN Nº {inscripcion}" if inscripcion else "", plazas.upper()) if t)
    dr.text((40 * S, yy * S), _recortar(dr, linea, fg, 600), font=fg, fill=GRIS)

    # --- franja inferior
    dr.rectangle((0, (H - 8) * S, W * S, H * S), fill=ROJO)
    dr.rectangle((W * 2 // 3 * S, (H - 8) * S, W * S, H * S), fill=AMARILLO)

    out = io.BytesIO()
    im.resize((W, H), Image.LANCZOS).save(out, "PNG")
    return out.getvalue()
