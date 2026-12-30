# Inscripciones MotorNow → Discord

Cada 10 minutos, este programa mira los campeonatos del servidor de MotorNow
y publica en Discord una ficha por cada piloto que se inscribe
(piloto, dorsal, equipo, coche, skin y plazas libres). También avisa de las bajas.

- **Campeonatos nuevos:** no tienes que hacer nada. El programa los encuentra solo
  en la lista de campeonatos del servidor, siempre que tengan la inscripción abierta.
- **Canal de Discord:** se elige por el nombre del campeonato.
  Si el nombre lleva "F1", va al canal de F1; si lleva "INDYCAR", al de IndyCar;
  "DTM" va a DTM y "MP-H" a MP-H. Lo que no encaje va al canal "otros", si lo configuras.
- **La primera vez que se ejecuta** no publica a los que ya estaban inscritos,
  para no llenar el canal de golpe.

---

## Puesta en marcha (unos 15 minutos, una sola vez)

### 1. Crea la cuenta y el repositorio en GitHub
1. Crea una cuenta gratuita en https://github.com/signup
2. Arriba a la derecha pulsa **+** → **New repository**.
3. Nombre: `motornow-inscripciones`.
4. Marca **Public**. Así GitHub no cobra nada por mucho que se ejecute.
   Las direcciones de Discord van guardadas aparte, en secreto, y no se ven.
5. Marca **Add a README file** y pulsa **Create repository**.

### 2. Sube los archivos
1. En el repositorio pulsa **Add file** → **Upload files**.
2. Arrastra `vigilante.py` y `config.json` y pulsa **Commit changes**.
3. Ahora pulsa **Add file** → **Create new file**.
4. En el nombre escribe exactamente: `.github/workflows/inscripciones.yml`
   (al escribir las barras `/` GitHub crea las carpetas solo).
5. Abre el archivo `inscripciones.yml` de este paquete con el Bloc de notas,
   copia todo su contenido, pégalo en GitHub y pulsa **Commit changes**.

### 3. Crea el webhook en Discord (solo uno)
1. Elige el canal donde quieres que salgan todas las inscripciones.
2. Pulsa la rueda ⚙️ del canal → **Integraciones** → **Webhooks** → **Nuevo webhook**.
3. Ponle de nombre `MotorNow Inscripciones` y pulsa **Copiar URL del webhook**.

### 4. Guárdalo como secreto en GitHub
1. En el repositorio: **Settings** → **Secrets and variables** → **Actions** → **New repository secret**.
2. **Name:** `WEBHOOK_INSCRIPCIONES` · **Secret:** pega la URL del webhook. Pulsa **Add secret**.

Con eso basta para todos los campeonatos, sean del tipo que sean.

*Opcional, más adelante:* si algún día quieres que un tipo de campeonato publique en su propio canal,
crea un webhook en ese canal y un secreto con el nombre que tenga en `config.json`
(`WEBHOOK_F1`, `WEBHOOK_INDYCAR`, `WEBHOOK_DTM`, `WEBHOOK_MPH`). Si no existe, se usa el general.

### 5. Enciéndelo
1. Ve a la pestaña **Actions**. Si te lo pide, pulsa el botón verde para activarlas.
2. A la izquierda pulsa **Inscripciones MotorNow** → **Run workflow** → **Run workflow**.
3. Al minuto aparece en verde ✅. Pulsa encima para ver qué campeonatos ha encontrado.
4. A partir de ahí funciona solo, cada 10 minutos.

### 6. Pruébalo
Inscríbete en el campeonato de prueba. En 10–15 minutos debe salir la ficha
en el canal de IndyCar. Si quieres que no espere, pulsa otra vez **Run workflow**.

---

---

## El bot: cada ficha a su canal

Con el secreto `DISCORD_BOT_TOKEN`, el programa mira los canales de la categoría
**[INSCRIPCIONES]** de Discord y publica cada ficha en el canal que encaje:

1. **Por el mod:** si el nombre del canal contiene el nombre del coche.
   Ejemplo: coche "Formula Americas 2020" → canal `indycar-formula-americas-2020`.
2. **Por el campeonato:** si alguna palabra del canal está en el nombre del campeonato.
   Ejemplo: "DTM SERIES (MOTORNOW)" → canal `dtm-2015`.
   ("formula-1" y "F1" cuentan como lo mismo.)
3. **Si no encaja ninguno**, va a `inscribete`. Si el bot no puede escribir en un canal,
   usa el webhook general, para que no se pierda ninguna ficha.

Para un tipo de campeonato nuevo basta con crear su canal dentro de [INSCRIPCIONES].

**Tarjeta:** cada alta se publica como una tarjeta dibujada (estilo televisión) con el dorsal
(sacado del nombre de la skin), el piloto, equipo, coche, skin, nº de inscripción, plazas
y la imagen de la skin a la derecha (si el servidor la tiene; si no, el logo).
- **Skin propia más tarde:** quien vaya a hacerse la suya se inscribe con la skin "Skin pendiente".
  Su tarjeta sale con el logo y "Skin en preparación". Cuando se cambie la skin en su inscripción,
  el bot publica otra tarjeta: "estrena skin". Para no avisar de los cambios: `"avisar_cambio_skin": false`.
- Quitar la tarjeta y volver a la ficha de texto: `"tarjeta": false` en `config.json`.
- Quitar la imagen de la skin: `"imagen_skin": false`.
- Cambiar el logo: sube otro PNG con fondo transparente como `recursos/logo.png`.
- Al bot le hace falta el permiso **Adjuntar archivos** en los canales de inscripciones.

## Rol PILOTO al presentarse
- La primera vez se da `PILOTO` a todos los que ya estaban. Después, solo a quien publique en el canal de presentaciones.
- El bot necesita: permiso **Gestionar roles**, su rol por encima de `PILOTO`, **Server Members Intent** y ver el canal de presentaciones. Si falta algo, lo dice en el registro y espera.
- Si le quitas `PILOTO` a alguien a mano, no se lo devuelve salvo que publique otra presentación.
- Palabra clave: se cambia en `"palabra"` (vacía = no se pide). Necesita **Message Content Intent**.
- Para apagarlo: `"activo": false` en `"bienvenida"`, dentro de `config.json`.

## Si algo falla
- **Sale en rojo ❌:** abre la ejecución y mira las líneas con `!`.
  - *"No se pudo leer..." con un error de certificado (SSL):* en Settings →
    Secrets and variables → Actions → pestaña **Variables**, crea
    `SIN_VERIFICAR_SSL` con valor `1`.
  - *"Falta el secreto WEBHOOK_INSCRIPCIONES":* revisa que el nombre del secreto esté bien escrito.
    Las fichas pendientes se publicarán solas en cuanto el secreto exista.
- **Un campeonato no aparece:** comprueba que tiene la inscripción abierta y que
  se ve en la lista de campeonatos sin iniciar sesión. También puedes añadir su enlace
  dentro de `"campeonatos_extra"` en `config.json`.
- **Quieres que ignore un campeonato** (por ejemplo, uno de pruebas): pega su enlace
  dentro de `"campeonatos_ignorados"` en `config.json`.

## Cambiar cosas (desde la web de GitHub, con el lápiz ✏️ de `config.json`)
- **Añadir otro servidor:** pon su dirección en la lista `"servidores"`, entre comillas
  y separada por una coma. Ejemplo:
  `"servidores": ["https://es3.assettohosting.com:50835", "https://es3.assettohosting.com:50836"]`
- `"avisar_bajas": false` → deja de publicar las bajas.
- `"palabras"` → las palabras del nombre del campeonato que lo mandan a ese canal.
- Para **un tipo de campeonato nuevo** (por ejemplo, GT-M): copia un bloque de
  `"canales"`, cambia nombre, palabras, emoji, color y `"webhook": "WEBHOOK_GTM"`,
  y crea el secreto `WEBHOOK_GTM` con el webhook de su canal.

`estado.json` lo crea y lo actualiza el propio programa: es su memoria de lo ya publicado.
No hace falta tocarlo.
