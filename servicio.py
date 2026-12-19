"""Servicio al cliente (apertura / cierre / suspensión) y actividad empresarial semanal.

Se instala desde el archivo principal con:
    import servicio
    servicio.instalar(sys.modules[__name__])
"""
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import discord

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("America/Mexico_City")
except Exception:  # sin tzdata: México ya no usa horario de verano (UTC-6 fijo)
    TZ = timezone(timedelta(hours=-6))

log = logging.getLogger("servicio")

# ───────────── CONFIGURACIÓN ─────────────
CANAL_SERVICIO = 1454593734107729933          # aquí se anuncia apertura/cierre/suspensión
CANAL_PANEL_SERVICIO = 1574836842178543656    # aquí vive el panel con el botón
ROL_PING_SERVICIO = 1440386417741004834       # ping del servicio abierto / suspendido
HORA_ABRE, HORA_CIERRA = 10, 21               # 10:00 AM - 9:00 PM (hora CDMX)

EMOJI_HORA = (1583565646552236194, "time")
EMOJI_CONVO = (1583566050677624893, "convo")
EMOJI_AYUDA = (1583565591015592148, "al")

CANAL_ACTIVIDAD = 1497692035149336626
ROL_PING_ACTIVIDAD = 1583009692005830828
ROLES_EMPRESA = [1440386417741004833, 1575656798248243270]  # no escriben hasta que inicie la actividad
ACTIVIDAD_ABRE = (5, 10)    # sábado 10:00
ACTIVIDAD_CIERRA = (6, 17)  # domingo 17:00

NOMBRE_ACTIVO = "🟢┇𝖲𝖾𝗋𝗏𝗂𝖼𝗂𝗈-𝖠𝖼𝗍𝗂𝗏𝗈"
NOMBRE_INACTIVO = "🔴┇𝖲𝖾𝗋𝗏𝗂𝖼𝗂𝗈 𝖨𝗇𝖺𝖼𝗍𝗂𝗏𝗈"
MARCAS_SERVICIO = ("Servicio al Cliente Abierto", "Servicio al Cliente Cerrado", "Suspendida")

MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
         "Septiembre", "Octubre", "Noviembre", "Diciembre"]
FOOT = "-# Servicio de Administración Tributaria - 10:00 A.M. - 9:00 P.M."

M = None  # módulo principal
ARCHIVO: Path
LOCK = asyncio.Lock()
S = {"listo": False, "estado": None, "msg": None, "convo": None,   # servicio
     "renombrando": False, "nombre_pedido": None, "reintento": 0}
PANEL = {"id": None, "sig": None}
MEMO: dict = {}                                                     # actividad


# ───────────── UTILIDADES ─────────────
def ahora() -> datetime:
    return datetime.now(TZ)


def abierto_ahora(t: datetime | None = None) -> bool:
    t = t or ahora()
    return HORA_ABRE <= t.hour < HORA_CIERRA


def a_las(t: datetime, hora: int) -> datetime:
    return t.replace(hour=hora, minute=0, second=0, microsecond=0)


def prox_apertura(t: datetime) -> datetime:
    return a_las(t if t.hour < HORA_ABRE else t + timedelta(days=1), HORA_ABRE)


def inicio_periodo(t: datetime) -> datetime:
    if abierto_ahora(t):
        return a_las(t, HORA_ABRE)
    return a_las(t if t.hour >= HORA_CIERRA else t - timedelta(days=1), HORA_CIERRA)


def ts(dt: datetime) -> int:
    return int(dt.timestamp())


def emo(par) -> str:
    id_, nombre = par
    e = M.client.get_emoji(id_)
    return str(e) if e else f"<:{nombre}:{id_}>"


def convo_abiertas() -> bool:
    return M.conv_fin > discord.utils.utcnow().timestamp()


async def canal_de(id_: int):
    return M.client.get_channel(id_) or await M.client.fetch_channel(id_)


def leer_estado() -> dict:
    try:
        d = json.loads(ARCHIVO.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    d.setdefault("suspendido", False)
    d.setdefault("motivo", "")
    d.setdefault("por", 0)
    return d


def guardar_estado(d: dict) -> None:
    tmp = ARCHIVO.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ARCHIVO)


def armar(partes, color, arriba: str = "") -> discord.ui.LayoutView:
    """Recuadro V2: texto, None = línea, o cualquier componente. `arriba` queda fuera del recuadro."""
    v = discord.ui.LayoutView(timeout=None)
    if arriba:
        v.add_item(discord.ui.TextDisplay(arriba))
    caja = discord.ui.Container(accent_colour=color)
    for p in partes:
        if p is None:
            p = discord.ui.Separator()
        elif isinstance(p, str):
            p = discord.ui.TextDisplay(p)
        caja.add_item(p)
    v.add_item(caja)
    return v


def fila_convocatorias() -> discord.ui.ActionRow:
    ab = convo_abiertas()
    return discord.ui.ActionRow(discord.ui.Button(
        label="Convocatorias abiertas" if ab else "Convocatorias cerradas",
        emoji="🟢" if ab else "🔴", style=discord.ButtonStyle.secondary, disabled=True))


# ───────────── MENSAJES DE SERVICIO ─────────────
def construir(estado: str, motivo: str = ""):
    """Devuelve (vista, archivo, allowed_mentions) para abierto / cerrado / suspendido."""
    t = ahora()
    ping = discord.AllowedMentions(everyone=False, users=False,
                                   roles=[discord.Object(id=ROL_PING_SERVICIO)])
    sin_ping = discord.AllowedMentions.none()
    logo = M.LOGO

    if estado == "abierto":
        galeria, archivo = M.foto("9pm")
        partes = [galeria] if galeria else []
        partes += [
            f"## {logo} Servicio al Cliente Abierto\n"
            "Hola, el SAT cuenta con sus servicios abiertos y estamos activos para atenderte.",
            None,
            f"{emo(EMOJI_HORA)} **| Hora de Cierre**\nCerramos en: <t:{ts(a_las(t, HORA_CIERRA))}:R>",
            f"{emo(EMOJI_CONVO)} **| Estado de las Convocatorias**",
            fila_convocatorias(),
            f"{emo(EMOJI_AYUDA)} **| ¿Necesitas ayuda?**\nAbre Ticket en "
            f"https://discord.com/channels/{M.GUILD_ID}/{M.CANAL_PANEL}",
            None,
            "*Al servicio de México, con transparencia y compromiso*",
            FOOT,
        ]
        return armar(partes, discord.Colour.green(), f"<@&{ROL_PING_SERVICIO}>"), archivo, ping

    if estado == "cerrado":
        galeria, archivo = M.foto("10am")
        partes = [galeria] if galeria else []
        partes += [
            f"## {logo} Servicio al Cliente Cerrado\n"
            "Buenas noches, el SAT cierra sus puertas, reabrimos a las 10:00 A.M.",
            None,
            f"{emo(EMOJI_HORA)} **| Hora de Apertura**\nAbrimos en: <t:{ts(prox_apertura(t))}:R>",
            f"{emo(EMOJI_CONVO)} **| Estado de las Convocatorias**",
            fila_convocatorias(),
            f"{emo(EMOJI_AYUDA)} **| ¿Necesitas Ayuda?**\n"
            "Actualmente la atención esta pausada, ¡nos vemos muy pronto para retomar servicios!",
            None,
            "*¡Si, no recibes ping para evitar molestias por la noche!*",
            FOOT,
        ]
        return armar(partes, discord.Colour.red()), archivo, sin_ping

    # suspendido
    galeria, archivo = M.foto("suspens")
    partes = [galeria] if galeria else []
    partes += [
        discord.ui.Section("## Suspendida", M.limpiar(motivo) or "Sin motivo",
                           accessory=discord.ui.Thumbnail(M.client.user.display_avatar.url)),
        None,
        "Espere a que la Institución sea reactivada, todas las atenciones están detenidas hasta nuevo aviso.",
    ]
    return armar(partes, M.COLOR, f"<@&{ROL_PING_SERVICIO}>"), archivo, ping


async def enviar_estado(estado: str, motivo: str = "") -> None:
    canal = await canal_de(CANAL_SERVICIO)
    v, archivo, permitidos = construir(estado, motivo)
    m = await canal.send(view=v, allowed_mentions=permitidos, **({"file": archivo} if archivo else {}))
    S.update(estado=estado, msg=m, convo=convo_abiertas())
    log.info("Servicio: anuncio '%s' enviado: %s", estado, m.jump_url)
    await limpiar_anteriores(canal, m.id)  # en el canal solo queda el anuncio vigente
    await asegurar_nombre()


async def limpiar_anteriores(canal, conservar_id: int) -> None:
    """Borra los anuncios de servicio anteriores (abierto, cerrado o suspendido)."""
    async for m in canal.history(limit=50):
        if m.id == conservar_id or m.author.id != M.client.user.id:
            continue
        txt = "".join(M.textos(m.components))
        if any(marca in txt for marca in MARCAS_SERVICIO):
            try:
                await m.delete()
            except discord.HTTPException:
                log.warning("Servicio: no pude borrar el anuncio anterior %s", m.id, exc_info=True)


async def _renombrar(canal, nuevo: str) -> None:
    try:
        await canal.edit(name=nuevo, reason="Estado del servicio al cliente")
        log.info("Servicio: canal renombrado a %s", nuevo)
    except discord.HTTPException:
        log.warning("Servicio: no pude renombrar el canal (¿falta Gestionar canales?)", exc_info=True)
        S["reintento"] = ahora().timestamp() + 300
        S["nombre_pedido"] = None
    finally:
        S["renombrando"] = False


async def asegurar_nombre() -> None:
    """Pone 🟢 Servicio-Activo o 🔴 Servicio Inactivo según el estado actual."""
    try:
        if S["estado"] is None or S["renombrando"] or ahora().timestamp() < S["reintento"]:
            return
        nuevo = NOMBRE_ACTIVO if S["estado"] == "abierto" else NOMBRE_INACTIVO
        canal = await canal_de(CANAL_SERVICIO)
        if canal.name == nuevo or S["nombre_pedido"] == nuevo:
            return
        S["nombre_pedido"] = nuevo
        S["renombrando"] = True
        # En segundo plano: Discord limita los renombrados y no debe frenar el ciclo.
        asyncio.create_task(_renombrar(canal, nuevo))
    except Exception:
        log.exception("Servicio: error al revisar el nombre del canal")


async def refrescar_convocatorias() -> None:
    """Si las convocatorias cambian durante el día, edita el último anuncio."""
    S["convo"] = convo_abiertas()
    try:
        v, archivo, _ = construir(S["estado"])
        await S["msg"].edit(view=v, attachments=[archivo] if archivo else [],
                            allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        log.warning("Servicio: no pude actualizar el estado de convocatorias", exc_info=True)
        S["msg"] = None


async def detectar(t: datetime, st: dict) -> None:
    """Al arrancar: revisa si el anuncio del periodo actual ya existe para no duplicarlo."""
    base = "abierto" if abierto_ahora(t) else "cerrado"
    if base == "abierto" and st["suspendido"]:
        S["estado"] = "suspendido"
        return
    canal = await canal_de(CANAL_SERVICIO)
    inicio = inicio_periodo(t)
    async for m in canal.history(limit=30):
        if m.author.id != M.client.user.id:
            continue
        txt = "".join(M.textos(m.components))
        for marca, estado in (("Servicio al Cliente Abierto", "abierto"),
                              ("Servicio al Cliente Cerrado", "cerrado")):
            if marca in txt:
                if estado == base and m.created_at >= inicio:
                    S.update(estado=estado, msg=m, convo=None)
                    await limpiar_anteriores(canal, m.id)
                return  # solo cuenta el anuncio más reciente


async def tick_servicio() -> None:
    async with LOCK:
        t = ahora()
        st = leer_estado()
        if not S["listo"]:
            await detectar(t, st)
            S["listo"] = True
        abierto = abierto_ahora(t)
        if not abierto and st["suspendido"]:  # la suspensión termina al cerrar el día
            st.update(suspendido=False, motivo="", por=0)
            guardar_estado(st)
        querido = "cerrado" if not abierto else ("suspendido" if st["suspendido"] else "abierto")
        if querido != S["estado"]:
            await enviar_estado(querido, st["motivo"])
        elif S["estado"] in ("abierto", "cerrado") and S["msg"] and convo_abiertas() != S["convo"]:
            await refrescar_convocatorias()
        await asegurar_nombre()
    await refrescar_panel()


# ───────────── PANEL DE SUSPENSIÓN ─────────────
def puede_usar(user: discord.Member) -> bool:
    p = user.guild_permissions
    return p.administrator or p.manage_roles


class BotonToggle(discord.ui.Button):
    def __init__(self, suspendido: bool = False, cerrado: bool = False):
        super().__init__(label="Reactivar Servicios" if suspendido else "Detener Servicios",
                         style=discord.ButtonStyle.primary, custom_id="servicio:toggle",
                         disabled=cerrado and not suspendido)

    async def callback(self, i: discord.Interaction):
        if not puede_usar(i.user):
            return await i.response.send_message("No tienes permiso.", ephemeral=True)
        if leer_estado()["suspendido"]:
            return await reactivar(i)
        if not abierto_ahora():
            return await i.response.send_message(
                "El servicio ya está cerrado por horario, no hay nada que detener.", ephemeral=True)
        await i.response.send_modal(ModalMotivo())


class PanelServicio(discord.ui.LayoutView):
    def __init__(self, st: dict | None = None, t: datetime | None = None):
        super().__init__(timeout=None)
        st = st or {"suspendido": False, "motivo": "", "por": 0}
        t = t or ahora()
        abierto = abierto_ahora(t)
        if st["suspendido"]:
            estado = (f"🔴 **Servicios detenidos**\n> {M.limpiar(st['motivo'])}\n"
                      f"Detenidos por <@{st['por']}>")
        elif abierto:
            estado = f"🟢 **Servicios activos**\nCierran <t:{ts(a_las(t, HORA_CIERRA))}:R>"
        else:
            estado = f"🌙 **Fuera de horario**\nAbren <t:{ts(prox_apertura(t))}:R>"
        caja = discord.ui.Container(accent_colour=M.COLOR)
        caja.add_item(discord.ui.TextDisplay(
            f"## {M.LOGO} PANEL DE SERVICIO\n"
            "Este panel es únicamente para detener el servicio, yo anuncio apertura y cierres "
            "automáticamente."))
        caja.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))
        caja.add_item(discord.ui.TextDisplay(f"**Estado actual**\n{estado}"))
        caja.add_item(discord.ui.ActionRow(BotonToggle(st["suspendido"], not abierto)))
        caja.add_item(discord.ui.Separator())
        caja.add_item(discord.ui.TextDisplay(M.PIE))
        self.add_item(caja)


class ModalMotivo(discord.ui.Modal, title="Detener servicios"):
    motivo = discord.ui.TextInput(label="Motivo de la suspensión", max_length=500,
                                  style=discord.TextStyle.paragraph)

    async def on_submit(self, i: discord.Interaction):
        await i.response.defer(ephemeral=True)
        async with LOCK:
            if not abierto_ahora():
                return await i.followup.send("El servicio ya cerró por horario.", ephemeral=True)
            motivo = self.motivo.value.strip()
            try:
                await enviar_estado("suspendido", motivo)
            except discord.HTTPException:
                log.exception("Servicio: no pude anunciar la suspensión")
                return await i.followup.send("❌ No pude enviar el anuncio de suspensión.", ephemeral=True)
            guardar_estado({"suspendido": True, "motivo": motivo, "por": i.user.id})
        try:
            await refrescar_panel(forzar=True)
        except discord.HTTPException:
            log.exception("Servicio: no pude actualizar el panel")
        await i.followup.send("🛑 Servicios detenidos y anunciados.", ephemeral=True)


async def reactivar(i: discord.Interaction) -> None:
    await i.response.defer(ephemeral=True)
    async with LOCK:
        guardar_estado({"suspendido": False, "motivo": "", "por": 0})
        try:
            if abierto_ahora():
                await enviar_estado("abierto")
        except discord.HTTPException:
            log.exception("Servicio: no pude anunciar la reactivación")
    try:
        await refrescar_panel(forzar=True)
    except discord.HTTPException:
        log.exception("Servicio: no pude actualizar el panel")
    await i.followup.send("✅ Servicios reactivados.", ephemeral=True)


async def encontrar_panel(canal):
    if PANEL["id"]:
        try:
            return await canal.fetch_message(PANEL["id"])
        except discord.NotFound:
            PANEL["id"] = None
    async for m in canal.history(limit=50):
        if m.author.id == M.client.user.id and "PANEL DE SERVICIO" in "".join(M.textos(m.components)):
            PANEL["id"] = m.id
            return m
    return None


async def refrescar_panel(forzar: bool = False) -> None:
    st, t = leer_estado(), ahora()
    sig = (st["suspendido"], st["motivo"], abierto_ahora(t))
    if sig == PANEL["sig"] and not forzar:
        return
    canal = await canal_de(CANAL_PANEL_SERVICIO)
    v = PanelServicio(st, t)
    nada = discord.AllowedMentions.none()
    m = await encontrar_panel(canal)
    if m:
        await m.edit(view=v, allowed_mentions=nada)
    else:
        m = await canal.send(view=v, allowed_mentions=nada)
        PANEL["id"] = m.id
    PANEL["sig"] = sig


# ───────────── ACTIVIDAD EMPRESARIAL ─────────────
def fecha_larga(d) -> str:
    return f"{d.day} de {MESES[d.month - 1]} del {d.year}"


def ventana(t: datetime):
    """(inicio, cierre) de la actividad más reciente: sábado 10:00 → domingo 17:00."""
    dias = (t.weekday() - ACTIVIDAD_ABRE[0]) % 7
    ini = a_las(t - timedelta(days=dias), ACTIVIDAD_ABRE[1])
    if ini > t:
        ini -= timedelta(days=7)
    cierre = a_las(ini + timedelta(days=(ACTIVIDAD_CIERRA[0] - ACTIVIDAD_ABRE[0]) % 7), ACTIVIDAD_CIERRA[1])
    return ini, cierre


async def poner_escritura(canal, permitido: bool) -> None:
    for rid in ROLES_EMPRESA:
        rol = canal.guild.get_role(rid)
        if not rol:
            log.warning("Actividad: no existe el rol %s", rid)
            continue
        ow = canal.overwrites_for(rol)
        if ow.send_messages is permitido:
            continue
        ow.send_messages = permitido
        await canal.set_permissions(rol, overwrite=ow, reason="Actividad empresarial semanal")
        log.info("Actividad: %s %s escribir en el canal", rol.name, "puede" if permitido else "ya no puede")


async def ya_enviado(canal, marca: str, desde: datetime) -> bool:
    async for m in canal.history(limit=50, after=desde - timedelta(minutes=1)):
        if m.author.id == M.client.user.id and marca in m.content:
            return True
    return False


async def enviar_inicio(canal, ini: datetime, cierre: datetime, t: datetime) -> None:
    steel = discord.utils.get(canal.guild.emojis, name="steel")
    s = str(steel) if steel else "🔹"
    menciones = " ".join(f"<@&{r}>" for r in ROLES_EMPRESA)
    cuando = "mañana" if t.weekday() == ACTIVIDAD_ABRE[0] else "hoy"
    permitidos = discord.AllowedMentions(everyone=False, users=False, roles=[
        discord.Object(id=r) for r in [ROL_PING_ACTIVIDAD, *ROLES_EMPRESA]])
    await canal.send(
        f"# ⸺⸺⸺ {M.LOGO} INICIO DE ACTIVIDAD ⸺⸺⸺\n"
        f"**Ping:** *<@&{ROL_PING_ACTIVIDAD}>*\n"
        f"**Fecha:** *{fecha_larga(ini.date())}*\n\n"
        f"{menciones}\n"
        "**Ya pueden enviar mensajes en este canal.**\n\n"
        f"**Inicia la actividad semanal, avisaré {cuando} a las 5 P.M el cierre**",
        allowed_mentions=permitidos)
    await canal.send(
        "# ACTIVIDAD EMPRESARIAL\n"
        f"**{s} Nombre de la Empresa:**\n- [INGRESO]\n\n"
        f"**{s} Propietario y Responsables de la Empresa:**\n- [INGRESO]\n\n"
        f"**{s} Información sobre la actividad:**\n- [INGRESO]\n\n"
        f"**{s} Productos o servicios ofrecidos:**\n- [INGRESO]\n\n"
        f"**{s} Observaciones adicionales:**\n- [INGRESO]\n\n"
        "*Ingreso de 3 fotografías o más para tener actividad válida.*",
        allowed_mentions=discord.AllowedMentions.none())
    await canal.send(
        f"**Tiempo restante para subir actividad** <t:{ts(cierre)}:R>\n"
        f"-# Cierra <t:{ts(cierre)}:F>",
        allowed_mentions=discord.AllowedMentions.none())


async def enviar_cierre(canal, ini: datetime) -> None:
    menciones = " ".join(f"<@&{r}>" for r in ROLES_EMPRESA)
    proxima = ini + timedelta(days=7)
    await canal.send(
        f"# ⸺⸺⸺ {M.LOGO} CIERRE DE ACTIVIDAD ⸺⸺⸺\n"
        "La Actividad Empresarial ha cerrado.\n\n"
        f"{menciones}\n"
        "**Ya no pueden enviar mensajes en este canal**\n\n"
        f"*Gracias, nos vemos el sábado {fecha_larga(proxima.date())} a las 10:00 A.M.*",
        allowed_mentions=discord.AllowedMentions(everyone=False, users=False, roles=[
            discord.Object(id=r) for r in ROLES_EMPRESA]))


async def tick_actividad() -> None:
    t = ahora()
    ini, cierre = ventana(t)
    clave = ini.date().isoformat()
    abierta = t < cierre
    canal = await canal_de(CANAL_ACTIVIDAD)
    await poner_escritura(canal, abierta)
    if abierta:
        if MEMO.get("abierta") != clave:
            if not await ya_enviado(canal, "INICIO DE ACTIVIDAD", ini):
                await enviar_inicio(canal, ini, cierre, t)
            MEMO["abierta"] = clave
    elif MEMO.get("cerrada") != clave:
        hubo_inicio = MEMO.get("abierta") == clave or await ya_enviado(canal, "INICIO DE ACTIVIDAD", ini)
        if hubo_inicio and not await ya_enviado(canal, "CIERRE DE ACTIVIDAD", cierre):
            await enviar_cierre(canal, ini)
        MEMO["cerrada"] = clave


# ───────────── ARRANQUE ─────────────
async def ciclo() -> None:
    c = M.client
    await c.wait_until_ready()
    while not c.is_closed():
        for tarea in (tick_servicio, tick_actividad):
            try:
                await tarea()
            except Exception:
                log.exception("Error en %s", tarea.__name__)
        await asyncio.sleep(20)


def instalar(mod) -> None:
    global M, ARCHIVO
    M = mod
    ARCHIVO = Path(mod.DATOS) / "servicio.json"
    client = mod.client
    original = client.setup_hook

    async def setup_hook():
        await original()
        client.add_view(PanelServicio())
        client._tarea_servicio = client.loop.create_task(ciclo())
        log.info("Servicio y actividad semanal instalados")

    client.setup_hook = setup_hook
