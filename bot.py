import logging
import os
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

    vista = discord.ui.LayoutView(timeout=None)
    caja = discord.ui.Container(accent_colour=COLOR)
    caja.add_item(discord.ui.TextDisplay(
        f"<@&{ROL_CONSULTOR}> {usuario.mention}\n## 🎫 {titulo}"))
    caja.add_item(discord.ui.Separator())
    caja.add_item(discord.ui.TextDisplay("\n\n".join(
        f"**{pregunta}**\n{discord.utils.escape_markdown(valor)}" for pregunta, valor in respuestas)))
    caja.add_item(discord.ui.Separator())
    caja.add_item(discord.ui.ActionRow(BotonCerrar()))
    vista.add_item(caja)
    await ticket.send(view=vista, allowed_mentions=discord.AllowedMentions(
        everyone=False, users=[usuario], roles=[discord.Object(id=ROL_CONSULTOR)]))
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
        super().__init__(label="Abrir Ticket", emoji="🎫", style=discord.ButtonStyle.secondary,
                         custom_id=f"ticket:{tipo}")
        self.tipo = tipo

    async def callback(self, interaccion: discord.Interaction):
        await interaccion.response.send_modal(Formulario(self.tipo))


class BotonCerrar(discord.ui.Button):
    def __init__(self):
        super().__init__(label="Cerrar Ticket", emoji="🔒", style=discord.ButtonStyle.danger,
                         custom_id="ticket:cerrar")

    async def callback(self, interaccion: discord.Interaction):
        usuario = interaccion.user
        if not (usuario.guild_permissions.administrator or usuario.get_role(ROL_CONSULTOR)):
            await interaccion.response.send_message("Solo un consultor puede cerrar el ticket.", ephemeral=True)
            return
        await interaccion.response.send_message(f"🔒 Ticket cerrado por {usuario.mention}.")
        canal = interaccion.channel
        if isinstance(canal, discord.Thread):
            await canal.edit(archived=True, locked=True)
        else:
            for objetivo in list(canal.overwrites):
                if isinstance(objetivo, (discord.Member, discord.Object)) and objetivo.id != interaccion.guild.me.id:
                    await canal.set_permissions(objetivo, overwrite=None)
            await canal.edit(name=f"cerrado-{canal.name}"[:100])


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


class Bot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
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
        # Mantiene activos los botones después de reiniciar
        self.add_view(Panel())
        cierre = discord.ui.LayoutView(timeout=None)
        cierre.add_item(discord.ui.ActionRow(BotonCerrar()))
        self.add_view(cierre)
        self.tarea_panel = self.loop.create_task(publicar_panel())
        try:
            await self.tree.sync(guild=discord.Object(id=GUILD_ID))
        except discord.HTTPException as error:
            log.error("No se pudieron registrar los comandos: %s", error)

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


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Falta la variable DISCORD_TOKEN en Railway.")
    client.run(TOKEN, log_handler=None)
