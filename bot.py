import asyncio
import io
import json
import logging
import os
import re
from pathlib import Path

import discord
from discord import app_commands

# ───────────── CONFIGURACIÓN ─────────────
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = 1440386417334288598
CANAL_BIENVENIDA = 1440386420526026794
CANAL_SERVICIOS = 1574838200319479918
CANAL_EQUIPO = 1440386420832473149
CANAL_REVISAR = 1440386420526026801
CANAL_PANEL = 1574838200319479918
ROL_CONSULTOR = 1440386417741004837
CANAL_LOGS = 1440386421834776653
COLOR = discord.Colour(0x206694)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bienvenidas")


def buscar_imagen(nombre: str = "welcomesat") -> Path | None:
    """Busca una imagen (png, jpg, gif o webp) en cualquier carpeta del repositorio."""
    for ruta in Path(__file__).parent.rglob("*"):
        if ruta.stem.lower() == nombre and ruta.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
            return ruta
    return None


class Bienvenida(discord.ui.LayoutView):
    def __init__(self, miembro: discord.Member, imagen: str | None):
        super().__init__(timeout=None)
        caja = discord.ui.Container(accent_colour=COLOR)

        # Encabezado con la foto de perfil del nuevo miembro
        caja.add_item(discord.ui.Section(
            "## 🏛️ BIENVENIDA - SAT MXRP",
            f"{miembro.mention} ha ingresado al servidor del "
            "**Servicio de Administración Tributaria (SAT)**.",
            f"-# 👤 Eres el miembro #{miembro.guild.member_count}",
            accessory=discord.ui.Thumbnail(miembro.display_avatar.url),
        ))
        caja.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))

        caja.add_item(discord.ui.TextDisplay(
            "**¡Bienvenido! Esperamos que tu estancia con nosotros sea satisfactoria, "
            "estamos para ayudarte.**"
        ))
        caja.add_item(discord.ui.Separator())

        caja.add_item(discord.ui.TextDisplay(
            "💼 **Servicios**\n"
            "*Si estás en proceso de crear una empresa, tramitar tu RFC o necesitas otra atención "
            f"sobre servicios, te esperamos en* <#{CANAL_SERVICIOS}>\n\n"
            "🤝 **Únete al equipo**\n"
            f"*Para formar parte del equipo revisa el estado de las* <#{CANAL_EQUIPO}>\n\n"
            "📌 **Antes de comenzar**\n"
            f"*Recomendamos que revises nuestros* <#{CANAL_REVISAR}>"
        ))
        caja.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))
        caja.add_item(discord.ui.TextDisplay("### 🇲🇽 Transformar México. Hagámoslo juntos"))

        if imagen:
            caja.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(f"attachment://{imagen}")))

        self.add_item(caja)


async def enviar_bienvenida(miembro: discord.Member) -> None:
    canal = client.get_channel(CANAL_BIENVENIDA) or await client.fetch_channel(CANAL_BIENVENIDA)
    ruta = buscar_imagen()
    opciones = {}
    nombre = None
    if ruta:
        nombre = "welcomesat" + ruta.suffix.lower()
        opciones["file"] = discord.File(ruta, filename=nombre)
    else:
        log.warning("No se encontró la imagen 'welcomesat'; se envía sin foto.")

    await canal.send(
        view=Bienvenida(miembro, nombre),
        allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=[miembro]),
        **opciones,
    )


# ───────────── TICKETS ─────────────
# tipo: (título, descripción, canal destino, preguntas [(etiqueta, pregunta)])
TICKETS = {
    "empresa": ("Creación de Empresa",
                "Temas relacionados con la creación de empresas para el mejoramiento del rol.",
                1440386421834776656,
                [("Nombre de la empresa", "Nombre de la futura empresa"),
                 ("Departamento de Rol", "¿Su empresa está dada de alta en Departamento de Rol?")]),
    "tramites": ("Trámites",
                 "Obtén atención para los trámites como RFC u otros.",
                 1574838314718990407,
                 [("Trámite", "¿Qué trámite desea?")]),
    "atencion": ("Atención al Contribuyente",
                 "Orientación general sobre servicios, procedimientos y obligaciones fiscales.",
                 1440386422082113554,
                 [("Tipo de atención", "¿Qué tipo de atención necesita?")]),
}


async def crear_ticket(interaccion: discord.Interaction, tipo: str, respuestas: list[tuple[str, str]]):
    titulo, _, destino_id, _ = TICKETS[tipo]
    guild, usuario = interaccion.guild, interaccion.user
    destino = guild.get_channel(destino_id) or await guild.fetch_channel(destino_id)
    rol = guild.get_role(ROL_CONSULTOR)
    nombre = f"{tipo}-{usuario.name}"[:90]

    if isinstance(destino, discord.CategoryChannel):
        permiso = discord.PermissionOverwrite(view_channel=True, send_messages=True,
                                              read_message_history=True, attach_files=True)
        permisos = {guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    usuario: permiso, guild.me: permiso}
        if rol:
            permisos[rol] = permiso
        ticket = await destino.create_text_channel(nombre, overwrites=permisos)
    else:
        ticket = await destino.create_thread(name=nombre, invitable=False,
                                             type=discord.ChannelType.private_thread)
        await ticket.add_user(usuario)

    creado = int(ticket.created_at.timestamp())
    datos = "\n\n".join(f"**{pregunta}**\n> {limpiar(valor)}" for pregunta, valor in respuestas)

    vista = discord.ui.LayoutView(timeout=None)
    caja = discord.ui.Container(accent_colour=COLOR)
    caja.add_item(discord.ui.Section(
        f"## 🎫 Nuevo ticket de {titulo} abierto",
        f"¡{usuario.mention} bienvenido, espera que un <@&{ROL_CONSULTOR}> te atienda!",
        accessory=discord.ui.Thumbnail(usuario.display_avatar.url),
    ))
    caja.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))
    caja.add_item(discord.ui.TextDisplay(f"### Información del usuario\n{datos}"))
    caja.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))
    caja.add_item(discord.ui.TextDisplay(f"**Ticket creado**\n<t:{creado}:F> · <t:{creado}:R>"))
    caja.add_item(discord.ui.TextDisplay(
        "-# ⭐ Después de ser atendido puedes calificar a quien te ayudó con /calificar"))
    caja.add_item(discord.ui.ActionRow(BotonCerrar(tipo, usuario.id)))
    vista.add_item(caja)
    await ticket.send(view=vista, allowed_mentions=discord.AllowedMentions(
        everyone=False, users=[usuario], roles=[discord.Object(id=ROL_CONSULTOR)]))

    await registrar("🟢 Ticket abierto", discord.Colour.green(), [
        ("Ticket", f"{ticket.mention} (`{ticket.name}`)\nID: `{ticket.id}`"),
        ("Tipo", titulo),
        ("Autor", f"{usuario.mention} (`{usuario}`)\nID: `{usuario.id}`"),
        ("Fecha de apertura", f"<t:{creado}:F> · <t:{creado}:R>"),
        ("Respuestas", datos),
    ])
    return ticket


class Formulario(discord.ui.Modal):
    def __init__(self, tipo: str):
        super().__init__(title=TICKETS[tipo][0])
        self.tipo = tipo
        self.campos = []
        for etiqueta, pregunta in TICKETS[tipo][3]:
            campo = discord.ui.TextInput(max_length=500)
            self.campos.append((pregunta, campo))
            self.add_item(discord.ui.Label(text=etiqueta, description=pregunta, component=campo))

    async def on_submit(self, interaccion: discord.Interaction):
        await interaccion.response.defer(ephemeral=True, thinking=True)
        try:
            ticket = await crear_ticket(interaccion, self.tipo, [(p, c.value) for p, c in self.campos])
        except discord.HTTPException:
            log.exception("No se pudo crear el ticket")
            await interaccion.followup.send("❌ No se pudo crear el ticket. Avisa al staff.", ephemeral=True)
            return
        await interaccion.followup.send(f"✅ Tu ticket: {ticket.mention}", ephemeral=True)


class BotonAbrir(discord.ui.Button):
    def __init__(self, tipo: str):
        super().__init__(label="Abrir Ticket", style=discord.ButtonStyle.secondary,
                         custom_id=f"ticket:{tipo}")
        self.tipo = tipo

    async def callback(self, interaccion: discord.Interaction):
        await interaccion.response.send_modal(Formulario(self.tipo))


class BotonCerrar(discord.ui.DynamicItem[discord.ui.Button],
                  template=r"ticket:cerrar(?::(?P<tipo>[a-z]+):(?P<autor>[0-9]+))?"):
    def __init__(self, tipo: str | None = None, autor: int | None = None):
        ident = f"ticket:cerrar:{tipo}:{autor}" if tipo else "ticket:cerrar"
        super().__init__(discord.ui.Button(label="Cerrar Ticket", emoji="🔒",
                                           style=discord.ButtonStyle.danger, custom_id=ident))
        self.tipo, self.autor = tipo, autor

    @classmethod
    async def from_custom_id(cls, interaccion, item, match: re.Match[str]):
        autor = match["autor"]
        return cls(match["tipo"], int(autor) if autor else None)

    async def callback(self, interaccion: discord.Interaction):
        if not puede_cerrar(interaccion.user):
            await interaccion.response.send_message("Solo un consultor puede cerrar el ticket.", ephemeral=True)
            return
        await interaccion.response.send_modal(MotivoCierre(self.tipo, self.autor))


def puede_cerrar(usuario: discord.Member) -> bool:
    return usuario.guild_permissions.administrator or usuario.get_role(ROL_CONSULTOR) is not None


class MotivoCierre(discord.ui.Modal, title="Cerrar ticket"):
    motivo = discord.ui.TextInput(label="Motivo del cierre", max_length=500,
                                  style=discord.TextStyle.paragraph)

    def __init__(self, tipo: str | None, autor: int | None):
        super().__init__()
        self.tipo, self.autor = tipo, autor

    async def on_submit(self, interaccion: discord.Interaction):
        canal, staff = interaccion.channel, interaccion.user
        if canal.id in cerrando:
            await interaccion.response.send_message("Este ticket ya se está cerrando.", ephemeral=True)
            return
        cerrando.add(canal.id)
        try:
            await interaccion.response.defer()
            texto, total, participantes = await crear_transcripcion(canal)
            abierto = int(canal.created_at.timestamp())
            cerrado = discord.utils.utcnow()
            titulo = TICKETS[self.tipo][0] if self.tipo in TICKETS else "No disponible"
            await registrar("🔴 Ticket cerrado", discord.Colour.red(), [
                ("Ticket", f"`{canal.name}`\nID: `{canal.id}`"),
                ("Tipo", titulo),
                ("Autor", f"<@{self.autor}>\nID: `{self.autor}`" if self.autor else "No disponible"),
                ("Cerrado por", f"{staff.mention} (`{staff}`)\nID: `{staff.id}`"),
                ("Motivo del cierre", limpiar(self.motivo.value)),
                ("Apertura", f"<t:{abierto}:F>"),
                ("Cierre", f"<t:{int(cerrado.timestamp())}:F>"),
                ("Duración", duracion(cerrado - canal.created_at)),
                ("Actividad", f"{total} mensajes\nParticipantes: {participantes}"),
            ], transcripcion=(f"transcripcion-{canal.id}.txt", texto))
            await interaccion.followup.send(
                f"🔒 Ticket cerrado por {staff.mention}. Se borrará en 5 segundos.")
            await asyncio.sleep(5)
            await canal.delete()
        except discord.HTTPException:
            log.exception("No se pudo cerrar el ticket %s", canal.id)
            await interaccion.followup.send(
                "❌ No se pudo completar el cierre. Revisa los permisos y los logs.", ephemeral=True)
        finally:
            cerrando.discard(canal.id)


cerrando: set[int] = set()


def limpiar(texto: str) -> str:
    return discord.utils.escape_markdown(texto).replace("\n", " ")


def duracion(tiempo) -> str:
    minutos, segundos = divmod(int(tiempo.total_seconds()), 60)
    horas, minutos = divmod(minutos, 60)
    dias, horas = divmod(horas, 24)
    return f"{dias} d, {horas} h, {minutos} min, {segundos} s"


def textos(componentes):
    """Extrae el texto de los mensajes V2."""
    for c in componentes:
        if getattr(c, "content", None):
            yield c.content
        yield from textos(getattr(c, "children", []))


async def crear_transcripcion(canal) -> tuple[str, int, str]:
    lineas, personas, total = [f"Transcripción de {canal.name} ({canal.id})", ""], {}, 0
    async for m in canal.history(limit=None, oldest_first=True):
        total += 1
        if not m.author.bot:
            personas[m.author.id] = m.author.mention
        lineas.append(f"[{m.created_at:%d/%m/%Y %H:%M:%S} UTC] {m.author} ({m.author.id}):")
        if m.content:
            lineas.append(m.clean_content)
        lineas.extend(textos(m.components))
        lineas.extend(f"Adjunto: {a.filename} {a.url}" for a in m.attachments)
        lineas.extend(f"Embed: {e.title or ''} {e.description or ''}" for e in m.embeds)
        lineas.append("")
    nombres = ", ".join(list(personas.values())[:20]) or "ninguno"
    return "\n".join(lineas), total, nombres


async def registrar(titulo: str, color: discord.Colour, campos, transcripcion=None) -> None:
    vista = discord.ui.LayoutView(timeout=None)
    caja = discord.ui.Container(accent_colour=color)
    caja.add_item(discord.ui.TextDisplay(f"## {titulo}"))
    caja.add_item(discord.ui.Separator())
    caja.add_item(discord.ui.TextDisplay(
        "\n\n".join(f"**{nombre}**\n{valor}" for nombre, valor in campos)[:3800]))
    opciones = {}
    if transcripcion:
        nombre, texto = transcripcion
        opciones["file"] = discord.File(io.BytesIO(texto.encode("utf-8")), filename=nombre, spoiler=True)
        caja.add_item(discord.ui.Separator())
        caja.add_item(discord.ui.TextDisplay("**Transcripción** (oculta, ábrela si la necesitas)"))
        caja.add_item(discord.ui.File(f"attachment://SPOILER_{nombre}", spoiler=True))
    vista.add_item(caja)
    try:
        canal = client.get_channel(CANAL_LOGS) or await client.fetch_channel(CANAL_LOGS)
        await canal.send(view=vista, allowed_mentions=discord.AllowedMentions.none(), **opciones)
    except discord.HTTPException:
        log.exception("No se pudo enviar el registro")
        # Al cerrar, sin registro no se borra el ticket
        if transcripcion:
            raise


class Panel(discord.ui.LayoutView):
    def __init__(self, imagen: str | None = None, emoji: str = "🏛️"):
        super().__init__(timeout=None)
        caja = discord.ui.Container(accent_colour=COLOR)
        if imagen:
            caja.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(f"attachment://{imagen}")))
        caja.add_item(discord.ui.TextDisplay(
            f"## {emoji} Soporte del SAT\n"
            "Bienvenido al sistema de atención mediante tickets del Servicio de Administración "
            "Tributaria (SAT).\n\n"
            "A través de este sistema podrás solicitar asistencia, realizar consultas y recibir "
            "orientación por parte de nuestro personal.\n\n"
            "Para garantizar una atención ordenada y eficiente, selecciona la categoría "
            "correspondiente a tu solicitud y proporciona la información necesaria para su "
            "correcta gestión."))
        caja.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))
        for tipo, (titulo, descripcion, _, _) in TICKETS.items():
            caja.add_item(discord.ui.TextDisplay(f"**{titulo}**\n*{descripcion}*"))
            caja.add_item(discord.ui.ActionRow(BotonAbrir(tipo)))
        caja.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))
        caja.add_item(discord.ui.TextDisplay("-# Servicio de Administración Tributaria"))
        self.add_item(caja)


def tiene_panel(componentes) -> bool:
    return any(str(getattr(c, "custom_id", "")) == "ticket:empresa"
               or tiene_panel(getattr(c, "children", [])) for c in componentes)


async def publicar_panel() -> None:
    """Envía el panel una sola vez; si ya existe en el canal, no hace nada."""
    await client.wait_until_ready()
    try:
        canal = client.get_channel(CANAL_PANEL) or await client.fetch_channel(CANAL_PANEL)
        async for mensaje in canal.history(limit=50):
            if mensaje.author.id == client.user.id and tiene_panel(mensaje.components):
                return
        ruta = buscar_imagen("tickets")
        opciones, nombre = {}, None
        if ruta:
            nombre = "tickets" + ruta.suffix.lower()
            opciones["file"] = discord.File(ruta, filename=nombre)
        else:
            log.warning("No se encontró la imagen 'tickets'; el panel se envía sin foto.")
        emoji = discord.utils.get(canal.guild.emojis, name="SAT")
        await canal.send(view=Panel(nombre, str(emoji) if emoji else "🏛️"), **opciones)
    except discord.HTTPException:
        log.exception("No se pudo publicar el panel de tickets")


# ───────────── CONVOCATORIAS ─────────────
CANAL_CONV = 1440386420832473149
CANAL_SOLIC = 1440386421834776652
ROLES_ACEPTADO = [1440386417762242580, 1440386417741004837]
LOGO = "<:logoSAT:1582970347643478146>"
MXRP = "<:mxrp:1582933934377935052>"
PIE = "-# Servicio de Administración Tributaria (SAT)"
PREGUNTAS = [
    ("Escriba su Nombre Completo (IC)", "IC = Tu nombre dentro de rol, el que marque tu INE."),
    ("Escriba su Edad (IC)", "IC = Tu edad dentro de rol, el que marque tu INE."),
    ("Escriba su Usuario de Discord", "Por favor, el usuario. No el apodo."),
    ("¿Cuentas con Experiencia Gubernamental? Si es así, cuéntanos un poco más.", "Si no cuenta con experiencia, ponga N/A"),
    ("¿Cuántas horas tiene disponibles?", "Adjunte algo realista y cierto."),
    ("Horario disponible del día", "Adjunte algo realista y cierto."),
    ("¿Conoces Leyes? Si es así, cuéntanos sobre tu experiencia.", "Si no conoce, coloque N/A"),
    ("¿Cuentas con experiencia en Atención al Usuario? Cuéntanos.", "Si no conoce, coloque N/A"),
    ("¿Qué podrías aportarle al Servicio de Administración Tributaria (SAT)?", "¡Esperamos todo de ti!"),
    ("Adjunte su INE de MXRP", "Totalmente obligatorio."),
]
sesiones: dict[int, dict] = {}
resueltas: set[int] = set()
conv_fin = 0


def vista(*partes, color=None) -> discord.ui.LayoutView:
    """Arma un recuadro V2: texto, None = línea, o cualquier componente."""
    v = discord.ui.LayoutView(timeout=None)
    caja = discord.ui.Container(accent_colour=color or COLOR)
    for p in (*partes, None, PIE):
        if p is None:
            p = discord.ui.Separator()
        elif isinstance(p, str):
            p = discord.ui.TextDisplay(p)
        caja.add_item(p)
    v.add_item(caja)
    return v


def boton(texto, ident, estilo, accion=None, **kw):
    b = discord.ui.Button(label=texto, custom_id=ident, style=estilo, **kw)
    if accion:
        b.callback = accion
    return b


def foto(nombre):
    """Devuelve (galería, archivo) de una imagen del repositorio."""
    ruta = buscar_imagen(nombre)
    if not ruta:
        log.warning("Falta la imagen '%s'", nombre)
        return None, None
    archivo = nombre + ruta.suffix.lower()
    return (discord.ui.MediaGallery(discord.MediaGalleryItem(f"attachment://{archivo}")),
            discord.File(ruta, filename=archivo))


# ---------- Panel ----------
def panel_conv():
    galeria, archivo = foto("convocatorias")
    partes = [galeria] if galeria else []
    partes.append("## Estado de Convocatorias")
    if conv_fin:
        partes += [
            discord.ui.Section("🟢 **¡Activo!** Estamos aceptando nuevo personal.",
                               accessory=boton("Cerrar", "conv:cerrar", discord.ButtonStyle.danger, cerrar_conv)),
            None,
            discord.ui.Section("*¡Haz click para iniciar tu postulación al Servicio de Administración Tributaria!*",
                               accessory=boton("Iniciar Reclutamiento", "conv:iniciar",
                                               discord.ButtonStyle.secondary, iniciar_conv)),
            f"**Las convocatorias cierran** <t:{conv_fin}:R> (<t:{conv_fin}:f>)",
        ]
    else:
        partes += [
            discord.ui.Section("🔴 **Cerradas.** Espera a que abramos las convocatorias.",
                               accessory=boton("Abrir", "conv:abrir", discord.ButtonStyle.success, abrir_conv)),
            None,
            "*¡Las convocatorias se abrirán pronto y permanecerán abiertas 1 o más días, ten paciencia!*",
        ]
    return vista(*partes), archivo


def panel_abierto():
    v = discord.ui.LayoutView(timeout=None)
    v.add_item(discord.ui.ActionRow(
        boton("Abrir", "conv:abrir", discord.ButtonStyle.success, abrir_conv),
        boton("Cerrar", "conv:cerrar", discord.ButtonStyle.danger, cerrar_conv),
        boton("Iniciar", "conv:iniciar", discord.ButtonStyle.secondary, iniciar_conv)))
    return v


async def editar_panel(mensaje):
    v, archivo = panel_conv()
    await mensaje.edit(view=v, attachments=[archivo] if archivo else [])


async def buscar_panel():
    canal = client.get_channel(CANAL_CONV) or await client.fetch_channel(CANAL_CONV)
    async for m in canal.history(limit=50):
        if m.author.id == client.user.id and "Estado de Convocatorias" in "".join(textos(m.components)):
            return canal, m
    return canal, None


class Dias(discord.ui.Modal, title="Abrir convocatorias"):
    dias = discord.ui.TextInput(label="¿Cuántos días permanecerán abiertas?",
                                placeholder="Ejemplo: 1", max_length=3)

    async def on_submit(self, i: discord.Interaction):
        global conv_fin
        valor = self.dias.value.strip()
        if not valor.isdecimal() or int(valor) < 1:
            return await i.response.send_message("Escribe un número de días, por ejemplo 1.", ephemeral=True)
        await i.response.defer(ephemeral=True)
        conv_fin = int(discord.utils.utcnow().timestamp()) + int(valor) * 86400
        await editar_panel(i.message)
        await i.followup.send(f"✅ Abiertas hasta <t:{conv_fin}:f>.", ephemeral=True)


async def abrir_conv(i: discord.Interaction):
    if not i.user.guild_permissions.administrator:
        return await i.response.send_message("Solo administradores.", ephemeral=True)
    await i.response.send_modal(Dias())


async def cerrar_conv(i: discord.Interaction):
    global conv_fin
    if not i.user.guild_permissions.administrator:
        return await i.response.send_message("Solo administradores.", ephemeral=True)
    await i.response.defer()
    conv_fin = 0
    await editar_panel(i.message)


# ---------- Formulario por DM ----------
async def iniciar_conv(i: discord.Interaction):
    if conv_fin <= discord.utils.utcnow().timestamp():
        return await i.response.send_message("Las convocatorias están cerradas.", ephemeral=True)
    if i.user.get_role(ROLES_ACEPTADO[0]):
        return await i.response.send_message("Ya formas parte del SAT.", ephemeral=True)
    if i.user.id in sesiones:
        return await i.response.send_message("Ya tienes una postulación en curso, revisa tu DM.", ephemeral=True)
    await i.response.defer(ephemeral=True)
    s = sesiones[i.user.id] = {"user": i.user, "r": [], "activa": False}
    galeria, archivo = foto("ingreso")
    v = vista(
        *([galeria] if galeria else []),
        f"## {LOGO} Convocatorias del SAT\nEstás por iniciar tu postulación, dispón de 10-15 minutos. "
        f"Son **{len(PREGUNTAS)} preguntas**.\n\n**- Ten una foto de tu INE de {MXRP} MXRP**\n"
        "Si no la tienes, utiliza /tramitar-ine en "
        "https://discord.com/channels/1193021133981765632/1247772158722310214\n"
        "Es únicamente esa INE, no real ni licencia de ERLC.\n\n"
        "**- Cuentas con 30 minutos para realizar tu postulación.**\n\n"
        "*Contesta con total verdad y evita el uso de IA.*",
        discord.ui.ActionRow(boton("Iniciar", "dm:si", discord.ButtonStyle.success, comenzar),
                             boton("Cancelar", "dm:no", discord.ButtonStyle.danger, cancelar)))
    try:
        await i.user.send(view=v, **({"file": archivo} if archivo else {}))
    except discord.HTTPException:
        sesiones.pop(i.user.id, None)
        return await i.followup.send("No pude escribirte. Activa tus mensajes directos.", ephemeral=True)
    s["tarea"] = client.loop.create_task(expirar(s, 1800))
    await i.followup.send("¡Tu postulación inició!, te atiendo por tu DM.", ephemeral=True)


async def expirar(s, segundos):
    await asyncio.sleep(segundos)
    if sesiones.get(s["user"].id) is s:
        sesiones.pop(s["user"].id)
        await s["user"].send(view=vista("## ⌛ Tiempo agotado\nVuelve a iniciar desde el panel."))


async def cancelar(i: discord.Interaction):
    s = sesiones.pop(i.user.id, None)
    if s:
        s["tarea"].cancel()
    await i.response.send_message(view=vista("## Postulación cancelada"))


async def comenzar(i: discord.Interaction):
    s = sesiones.get(i.user.id)
    if not s or s["activa"]:
        return await i.response.send_message("Este formulario ya no está disponible.")
    await i.response.defer()
    s["tarea"].cancel()
    ahora = discord.utils.utcnow()
    s.update(activa=True, inicio=ahora, limite=int(ahora.timestamp()) + 1800)
    s["tarea"] = client.loop.create_task(expirar(s, 1800))
    await preguntar(s)


async def preguntar(s):
    n = len(s["r"])
    titulo, ayuda = PREGUNTAS[n]
    contador = discord.ui.Button(label=f"{n + 1}/{len(PREGUNTAS)}", disabled=True)
    partes = [discord.ui.Section(f"**{n + 1} - {titulo}**", accessory=contador), None,
              f"*{ayuda}*\n⏱️ El tiempo termina <t:{s['limite']}:R>"]
    if n == 5:
        menu = discord.ui.Select(placeholder="Elige tu horario", custom_id="dm:horario",
                                 options=[discord.SelectOption(label=x) for x in ("Día", "Tarde", "Noche")])

        async def elegir(i: discord.Interaction):
            await i.response.defer()
            if sesiones.get(i.user.id) is s and len(s["r"]) == 5:
                s["r"].append(menu.values[0])
                await preguntar(s)

        menu.callback = elegir
        partes.append(discord.ui.ActionRow(menu))
    await s["user"].send(view=vista(*partes))


async def responder(m: discord.Message):
    s = sesiones.get(m.author.id)
    if m.guild or m.author.bot or not s or not s["activa"]:
        return
    n = len(s["r"])
    if n >= len(PREGUNTAS) or n == 5:
        return
    if n == len(PREGUNTAS) - 1:
        img = next((a for a in m.attachments if (a.content_type or "").startswith("image/")), None)
        if not img:
            return await m.channel.send("Adjunta la imagen de tu INE.")
        s["r"].append(img)
        return await finalizar(s)
    texto = m.content.strip()
    if not texto or len(texto) > 300:
        return await m.channel.send("Responde con texto de máximo 300 caracteres.")
    s["r"].append(texto)
    await preguntar(s)


async def finalizar(s):
    user = s["user"]
    sesiones.pop(user.id, None)
    s["tarea"].cancel()
    tiempo = duracion(discord.utils.utcnow() - s["inicio"])
    try:
        img = s["r"][-1]
        nombre_img = "ine" + (os.path.splitext(img.filename)[1].lower() or ".png")
        archivo = await img.to_file(filename=nombre_img)
        canal = client.get_channel(CANAL_SOLIC) or await client.fetch_channel(CANAL_SOLIC)
        respuestas = "\n\n".join(f"{n} - {p[0]}\n**{limpiar(r)}**"
                               for n, (p, r) in enumerate(zip(PREGUNTAS, s["r"][:-1]), 1))
        nada = discord.AllowedMentions.none()
        await canal.send(file=archivo, allowed_mentions=nada, view=vista(
            discord.ui.Section(f"# {LOGO} SOLICITUD DE INGRESO\n**Solicitante:** {user.mention}",
                               accessory=discord.ui.Thumbnail(user.display_avatar.url)),
            None, respuestas, f"**10. INE de MXRP**",
            discord.ui.MediaGallery(discord.MediaGalleryItem(f"attachment://{nombre_img}")),
            None, f"**ID:** `{user.id}`\n**Usuario:** `{user.name}`\n**Duración:** {tiempo}\n"
                  f"**Cuenta creada:** <t:{int(user.created_at.timestamp())}:R>\n"
                  f"**Enviada:** <t:{int(discord.utils.utcnow().timestamp())}:f>"))
        palabra = (s["r"][0].split() or [user.name])[0][:28]
        await canal.send(allowed_mentions=nada, view=vista(
            f"**Solicitud de** {user.mention}\n**Estado:** 🟠 En espera",
            discord.ui.ActionRow(Resolver("ok", user.id, palabra), Resolver("no", user.id, palabra))))
    except discord.HTTPException:
        log.exception("No se pudo enviar la solicitud")
        return await user.send("No pude enviar tu solicitud, avisa al staff.")
    await user.send(view=final(
        "## Postulación finalizada\n**Estado:** 🟠 En espera\n"
        f"**Tiempo:** {tiempo}\n¡Muchas gracias por tu tiempo! Tu solicitud será revisada y "
        "te avisaré por aquí el resultado.\n\n*Puedes calificar el bot de 1 a 5 estrellas (opcional).*"))


# ---------- Calificación ----------
def final(texto, con_boton=True):
    partes = [texto]
    if con_boton:
        partes.append(discord.ui.ActionRow(
            boton("Calificar bot", "appy:calificar", discord.ButtonStyle.primary, calificar)))
    return vista(*partes)


class Calificacion(discord.ui.Modal, title="Calificar bot"):
    estrellas = discord.ui.Label(text="¿Cuántas estrellas?", component=discord.ui.Select(
        options=[discord.SelectOption(label="⭐" * n, value=str(n)) for n in range(1, 6)]))

    async def on_submit(self, i: discord.Interaction):
        await i.response.defer()
        sumar(int(self.estrellas.component.values[0]))
        texto = next(t for t in textos(i.message.components) if t.startswith("## "))
        await i.message.edit(view=final(texto, False))
        canal = client.get_channel(CANAL_SOLIC) or await client.fetch_channel(CANAL_SOLIC)
        await canal.send(f"El usuario {i.user.mention} ha dejado {self.estrellas.component.values[0]} "
                         "estrellas de calificación al sistema de appy",
                         allowed_mentions=discord.AllowedMentions(users=[i.user]))
        await i.followup.send("¡Gracias por tu calificación!")


async def calificar(i: discord.Interaction):
    await i.response.send_modal(Calificacion())


# ---------- Aceptar / Rechazar ----------
class Resolver(discord.ui.DynamicItem[discord.ui.Button],
               template=r"appy:(?P<acc>ok|no):(?P<uid>[0-9]+):(?P<nom>.*)"):
    def __init__(self, acc: str, uid: int, nom: str):
        ok = acc == "ok"
        super().__init__(discord.ui.Button(
            label="Aceptar" if ok else "Rechazar", custom_id=f"appy:{acc}:{uid}:{nom}",
            style=discord.ButtonStyle.success if ok else discord.ButtonStyle.danger))
        self.acc, self.uid, self.nom = acc, uid, nom

    @classmethod
    async def from_custom_id(cls, i, item, match):
        return cls(match["acc"], int(match["uid"]), match["nom"])

    async def callback(self, i: discord.Interaction):
        if not i.user.guild_permissions.manage_roles:
            return await i.response.send_message("No tienes permiso.", ephemeral=True)
        if self.acc == "no":
            return await i.response.send_modal(Rechazo(self.uid))
        await i.response.defer(ephemeral=True)
        if i.message.id in resueltas:
            return await i.followup.send("Ya fue resuelta.", ephemeral=True)
        resueltas.add(i.message.id)
        try:
            miembro = await i.guild.fetch_member(self.uid)
            await miembro.add_roles(*[discord.Object(id=r) for r in ROLES_ACEPTADO])
        except discord.HTTPException:
            resueltas.discard(i.message.id)
            return await i.followup.send("No pude dar los roles (¿salió del servidor o faltan permisos?).",
                                         ephemeral=True)
        aviso = ""
        try:
            await miembro.edit(nick=f"C | {self.nom}"[:32])
        except discord.HTTPException:
            aviso += " No pude cambiar su apodo."
        await i.message.edit(view=vista(
            f"**Solicitud de** {miembro.mention}\n**Estado:** 🟢 Aceptada por {i.user.mention}",
            color=discord.Colour.green()), allowed_mentions=discord.AllowedMentions.none())
        if not await avisar(miembro, "## ¡Bienvenido!\nTu postulación fue aceptada por uno de nuestros "
                "encargados, esperamos que te adaptes a la empresa y tengas una estancia satisfactoria.\n\n"
                "**Tu nombre en la empresa cambia al primer nombre que nos adjuntaste, si tienes problemas "
                "o quieres modificarlo abre ticket.**\n\n**Solicita el rol de Empleado Empresa en MXRP "
                "tomando captura de tus roles en nuestro servidor.**\n\n"
                "*Si tienes alguna duda, pregunta a un compañero o alto mando, con confianza.*"):
            aviso += " Tiene los DM cerrados."
        await i.followup.send("✅ Aceptado." + aviso, ephemeral=True)


async def avisar(usuario, texto, color=None) -> bool:
    try:
        await usuario.send(view=vista(discord.ui.Section(
            texto, accessory=discord.ui.Thumbnail(client.user.display_avatar.url)), color=color))
        return True
    except discord.HTTPException:
        return False


class Rechazo(discord.ui.Modal, title="Rechazar solicitud"):
    motivo = discord.ui.TextInput(label="Motivo del rechazo", max_length=500,
                                  style=discord.TextStyle.paragraph)

    def __init__(self, uid: int):
        super().__init__()
        self.uid = uid

    async def on_submit(self, i: discord.Interaction):
        await i.response.defer(ephemeral=True)
        if i.message.id in resueltas:
            return await i.followup.send("Ya fue resuelta.", ephemeral=True)
        resueltas.add(i.message.id)
        motivo = limpiar(self.motivo.value)
        await i.message.edit(view=vista(
            f"**Solicitud de** <@{self.uid}>\n**Estado:** 🔴 Rechazada por {i.user.mention}\n"
            f"**Motivo:** {motivo}", color=discord.Colour.red()),
            allowed_mentions=discord.AllowedMentions.none())
        try:
            usuario = await client.fetch_user(self.uid)
            enviado = await avisar(usuario, f"## Postulación rechazada\n**Motivo:**\n> {motivo}\n\n"
                                   "*Puedes volver a intentarlo en una próxima convocatoria.*",
                                   discord.Colour.red())
        except discord.HTTPException:
            enviado = False
        await i.followup.send("Rechazado." + ("" if enviado else " No pude enviarle DM."), ephemeral=True)


# ---------- Arranque ----------
async def iniciar_appy():
    global conv_fin
    await client.wait_until_ready()
    try:
        log.info("Convocatorias: revisando el canal %s", CANAL_CONV)
        canal, panel = await buscar_panel()
        if panel:
            log.info("Convocatorias: el panel ya existe: %s", panel.jump_url)
            fin = re.search(r"cierran\*\* <t:(\d+)", "".join(textos(panel.components)))
            conv_fin = int(fin[1]) if fin else 0
        else:
            v, archivo = panel_conv()
            nuevo = await canal.send(view=v, **({"file": archivo} if archivo else {}))
            log.info("Convocatorias: panel enviado: %s", nuevo.jump_url)
    except Exception:
        log.exception("No se pudo preparar el panel de convocatorias")
    if not VOLUMEN:
        log.warning("Sin volumen en Railway: las calificaciones se perderán al redesplegar")
    guild = client.get_guild(GUILD_ID)
    for miembro in guild.members if guild else []:
        await poner_apodo(miembro)
    while not client.is_closed():
        if conv_fin and conv_fin <= discord.utils.utcnow().timestamp():
            conv_fin = 0
            try:
                _, panel = await buscar_panel()
                if panel:
                    await editar_panel(panel)
            except discord.HTTPException:
                log.exception("No se pudo cerrar la convocatoria")
        await asyncio.sleep(30)


# ───────────── CALIFICACIONES Y RANGOS ─────────────
CANAL_COMANDOS = 1582966469925404773
CANAL_LOG_CALIF = 1582967331464945756
# Del rango más alto al más bajo (los separadores no cuentan)
JERARQUIA = [
    (1440386417774559342, "SS"), (1440386417762242589, "SSS"), (1576668551354523678, "SE"),
    (1500982743176184028, "DA"), (1569880357891735632, "AUX"), (1537257900433604669, "G"),
    (1440386417741004837, "C"), (1440386417749655685, "PP"),
]
VOLUMEN = os.getenv("RAILWAY_VOLUME_MOUNT_PATH")
ARCHIVO = Path(VOLUMEN or Path(__file__).parent) / "calificaciones.json"


def leer() -> dict:
    if not ARCHIVO.exists():
        return {"bot": [0, 0], "staff": {}}
    return json.loads(ARCHIVO.read_text(encoding="utf-8"))


def sumar(estrellas: int, usuario_id: int | None = None) -> int:
    """Acumula estrellas del bot (sin ID) o de un trabajador y devuelve el total."""
    datos = leer()
    fila = datos["bot"] if usuario_id is None else datos["staff"].setdefault(str(usuario_id), [0, 0])
    fila[0] += estrellas
    fila[1] += 1
    temporal = ARCHIVO.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos), encoding="utf-8")
    temporal.replace(ARCHIVO)
    return fila[0]


def barra(total: int) -> str:
    llenos = min(total, 100) // 10
    return f"{'🟦' * llenos}{'⬛' * (10 - llenos)} **{total}**/100 ⭐"


def rango(miembro: discord.Member) -> str | None:
    ids = {r.id for r in miembro.roles}
    return next((prefijo for rol, prefijo in JERARQUIA if rol in ids), None)


async def poner_apodo(miembro: discord.Member):
    prefijo = rango(miembro)
    if miembro.bot or not prefijo:
        return
    partes = [p.strip() for p in miembro.display_name.split("|")]
    if len(partes) > 1 and partes[0].upper() in {p for _, p in JERARQUIA}:
        partes = partes[1:]
    apodo = f"{prefijo} | {' | '.join(partes)}"[:32]
    if apodo == miembro.display_name:
        return
    try:
        await miembro.edit(nick=apodo)
    except discord.HTTPException:
        log.warning("No pude cambiar el apodo de %s", miembro)


async def enviar_canal(canal_id: int, **kw):
    try:
        canal = client.get_channel(canal_id) or await client.fetch_channel(canal_id)
        await canal.send(**kw)
    except discord.HTTPException:
        log.exception("No pude enviar al canal %s", canal_id)


class Bot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        super().__init__(
            intents=intents,
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name="Servicio de Administración Tributaria",
                state="¡🏛️ Trabajando para ti!",
            ),
        )
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        log.info("Paso 1: preparando botones")
        self.add_view(Panel())
        self.add_dynamic_items(BotonCerrar)
        self.tarea_panel = self.loop.create_task(publicar_panel())
        self.add_view(panel_abierto())
        self.add_view(final("## x"))
        self.add_dynamic_items(Resolver)
        self.tarea_appy = self.loop.create_task(iniciar_appy())
        try:
            await self.tree.sync(guild=discord.Object(id=GUILD_ID))
        except discord.HTTPException:
            log.exception("No se pudieron registrar los comandos")
        log.info("Paso 2: conectando a Discord")

    async def on_ready(self):
        log.info("Conectado como %s", self.user)

    async def on_member_join(self, miembro: discord.Member):
        if miembro.guild.id != GUILD_ID or miembro.bot:
            return
        try:
            await enviar_bienvenida(miembro)
        except discord.HTTPException:
            log.exception("No se pudo dar la bienvenida a %s", miembro)


client = Bot()


@client.event
async def on_message(mensaje: discord.Message):
    await responder(mensaje)


SERVIDOR = discord.Object(id=GUILD_ID)


@client.event
async def on_member_update(antes: discord.Member, despues: discord.Member):
    if despues.guild.id != GUILD_ID or antes.roles == despues.roles:
        return
    await asyncio.sleep(3)  # espera a que termine de aplicarse una aceptación
    await poner_apodo(despues.guild.get_member(despues.id) or despues)


@client.tree.command(name="calificar", description="Califica a un trabajador del SAT", guild=SERVIDOR)
@app_commands.describe(usuario="Trabajador a calificar", estrellas="De 1 a 5", motivo="Opcional")
@app_commands.choices(estrellas=[app_commands.Choice(name="⭐" * n, value=n) for n in range(1, 6)])
async def calificar_cmd(i: discord.Interaction, usuario: str, estrellas: app_commands.Choice[int],
                        motivo: app_commands.Range[str, 1, 500] | None = None):
    miembro = i.guild.get_member(int(usuario)) if usuario.isdecimal() else None
    if not miembro or miembro.bot or not rango(miembro):
        return await i.response.send_message("Elige un trabajador de la lista.", ephemeral=True)
    if miembro.id == i.user.id:
        return await i.response.send_message("No puedes calificarte.", ephemeral=True)
    await i.response.defer(ephemeral=True)
    n = estrellas.value
    total = sumar(n, miembro.id)
    razon = limpiar(motivo) if motivo else "Sin motivo"
    nada = discord.AllowedMentions.none()
    await enviar_canal(CANAL_COMANDOS, allowed_mentions=discord.AllowedMentions(users=[i.user]),
                       view=vista(discord.ui.Section(
                           f"**{LOGO} Calificación registrada**\n*El usuario {i.user.mention} calificó a un "
                           "Trabajador*\n\nNuestros Encargados recibimos su calificación.\n¡Gracias!",
                           accessory=discord.ui.Thumbnail(i.user.display_avatar.url))))
    await enviar_canal(CANAL_LOG_CALIF, allowed_mentions=nada, view=vista(
        f"## {LOGO} Registro de calificación", None,
        f"**Calificó:** {i.user.mention} (`{i.user.id}`)\n**Trabajador:** {miembro.mention} (`{miembro.id}`)\n"
        f"**Estrellas:** {'⭐' * n}\n**Motivo:** {razon}\n**Total acumulado:** {total} ⭐\n"
        f"**Fecha:** <t:{int(discord.utils.utcnow().timestamp())}:f>"))
    try:
        await miembro.send(view=vista(
            f"## {LOGO} Recibiste una calificación\n**Estrellas:** {'⭐' * n}\n**Motivo:** {razon}",
            None, f"**Tu acumulado**\n{barra(total)}"))
    except discord.HTTPException:
        pass
    await i.followup.send("✅ Calificación registrada.", ephemeral=True)


@calificar_cmd.autocomplete("usuario")
async def lista_staff(i: discord.Interaction, texto: str):
    return [app_commands.Choice(name=m.display_name[:100], value=str(m.id))
            for m in i.guild.members
            if not m.bot and rango(m) and texto.lower() in f"{m.display_name} {m.name}".lower()][:25]


@client.tree.command(name="calificaciones-bot", description="Calificaciones del bot y trabajadores",
                     guild=SERVIDOR)
async def calificaciones_bot(i: discord.Interaction):
    datos = leer()
    total, veces = datos["bot"]
    orden = sorted(datos["staff"].items(), key=lambda x: x[1][0], reverse=True)[:5]
    top = "\n".join(f"**{n}:** <@{uid}>\n{barra(v[0])}" for n, (uid, v) in enumerate(orden, 1))
    galeria, archivo = foto("cal1")
    await i.response.send_message(view=vista(
        *([galeria] if galeria else []),
        "## Calificaciones Generales y Individuales - SAT", None,
        f"### {LOGO} BOT\nCalificaciones recibidas del funcionamiento del Bot ({veces})\n{barra(total)}", None,
        f"### 🏆 TOP - Trabajadores Generales\n{top or 'Aún no hay calificaciones.'}"),
        allowed_mentions=discord.AllowedMentions.none(), **({"file": archivo} if archivo else {}))


@client.tree.command(name="estado-bot", description="Muestra el estado del bot", guild=SERVIDOR)
async def estado_bot(i: discord.Interaction):
    await i.response.send_message(view=vista(
        f"## {LOGO} Estado del bot", None,
        f"**Estado del bot:** 🟢 Activo\n📶 **Ping:** {round(client.latency * 1000)} ms\n"
        "👨‍💻 **Creado por:** Yoru / jasp423\n🚆 **Activo por:** Railway"))


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Falta la variable DISCORD_TOKEN en Railway.")
    client.run(TOKEN, log_handler=None)
