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

### 3. Crea un webhook en cada canal de inscripciones de Discord
Repite esto en `inscripciones-f1`, `inscripciones-indycar`,
`inscripciones-dtm-2015` e `inscripciones-mp-h`:
1. Pulsa la rueda ⚙️ del canal → **Integraciones** → **Webhooks** → **Nuevo webhook**.
2. Ponle de nombre `MotorNow Inscripciones` y, si quieres, el logo de MotorNow.
3. Pulsa **Copiar URL del webhook** y guárdala un momento: la usarás en el paso 4.

### 4. Guarda los webhooks como secretos en GitHub
1. En el repositorio, ve a **Settings** → **Secrets and variables** → **Actions**.
2. Pulsa **New repository secret** una vez por cada canal:

| Name (escríbelo exactamente así) | Secret (pega la URL del webhook de...) |
| --- | --- |
| `WEBHOOK_F1` | inscripciones-f1 |
| `WEBHOOK_INDYCAR` | inscripciones-indycar |
| `WEBHOOK_DTM` | inscripciones-dtm-2015 |
| `WEBHOOK_MPH` | inscripciones-mp-h |
| `WEBHOOK_OTROS` | opcional: un canal para campeonatos que no sean de estos cuatro |

### 5. Enciéndelo
1. Ve a la pestaña **Actions**. Si te lo pide, pulsa el botón verde para activarlas.
2. A la izquierda pulsa **Inscripciones MotorNow** → **Run workflow** → **Run workflow**.
3. Al minuto aparece en verde ✅. Pulsa encima para ver qué campeonatos ha encontrado.
4. A partir de ahí funciona solo, cada 10 minutos.

### 6. Pruébalo
Inscríbete en el campeonato de prueba. En 10–15 minutos debe salir la ficha
en el canal de IndyCar. Si quieres que no espere, pulsa otra vez **Run workflow**.

---

## Si algo falla
- **Sale en rojo ❌:** abre la ejecución y mira las líneas con `!`.
  - *"No se pudo leer..." con un error de certificado (SSL):* en Settings →
    Secrets and variables → Actions → pestaña **Variables**, crea
    `SIN_VERIFICAR_SSL` con valor `1`.
  - *"Falta el secreto WEBHOOK_...":* revisa que el nombre del secreto esté bien escrito.
    Las fichas pendientes se publicarán solas en cuanto el secreto exista.
- **Un campeonato no aparece:** comprueba que tiene la inscripción abierta y que
  se ve en la lista de campeonatos sin iniciar sesión. También puedes añadir su enlace
  dentro de `"campeonatos_extra"` en `config.json`.
- **Quieres que ignore un campeonato** (por ejemplo, uno de pruebas): pega su enlace
  dentro de `"campeonatos_ignorados"` en `config.json`.

## Cambiar cosas (desde la web de GitHub, con el lápiz ✏️ de `config.json`)
- `"avisar_bajas": false` → deja de publicar las bajas.
- `"palabras"` → las palabras del nombre del campeonato que lo mandan a ese canal.
- Para **un tipo de campeonato nuevo** (por ejemplo, GT-M): copia un bloque de
  `"canales"`, cambia nombre, palabras, emoji, color y `"webhook": "WEBHOOK_GTM"`,
  y crea el secreto `WEBHOOK_GTM` con el webhook de su canal.

`estado.json` lo crea y lo actualiza el propio programa: es su memoria de lo ya publicado.
No hace falta tocarlo.
