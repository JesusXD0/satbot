"""Nuevo sistema de tickets: reclamar, agregar usuarios, cierre con DM y calificación del bot.

Se instala desde el archivo principal con:
    import tickets
    tickets.instalar(sys.modules[__name__])

Todo el estado vive en el propio mensaje del ticket (no usa archivos), así que
sobrevive a los redeploys.
"""
import asyncio
import logging
import re

import discord

log = logging.getLogger("tickets")

M = None  # módulo principal
CALIFICADOS: set[tuple[int, int]] = set()  # (mensaje, usuario) que ya calificaron
RECLAMANDO: set[int] = set()               # mensajes que se están reclamando ahora mismo


# ───────────── UTILIDADES ─────────────
def es_staff(u) -> bool:
    return isinstance(u, discord.Member) and (u.guild_permissions.administrator or M.rango(u) is not None)


def datos(m: discord.Message):
    """Lee del mensaje del ticket: (autor, título del tipo, quien lo reclamó)."""
    txt = "\n".join(M.textos(m.components))
    a = re.search(r"al ticket <@!?(\d+)>", txt)
    t = re.search(r"Nuevo Ticket de ([^\n]+)", txt)
    r = re.search(r"Tomado por:\*\* <@!?(\d+)>", txt)
    return (int(a[1]) if a else None,
            t[1].strip() if t else "No disponible",
            int(r[1]) if r else None)


def emoji_logo() -> discord.PartialEmoji:
    return discord.PartialEmoji.from_str(M.LOGO)


def fila_select() -> discord.ui.ActionRow:
    return discord.ui.ActionRow(discord.ui.UserSelect(
        placeholder="Agregar un usuario al ticket", custom_id="tk:agregar", min_values=1, max_values=5))


def fila_botones() -> discord.ui.ActionRow:
    return discord.ui.ActionRow(
        discord.ui.Button(label="Cerrar Ticket", emoji="🔒", style=discord.ButtonStyle.danger,
                          custom_id="tk:cerrar"),
        discord.ui.Button(label="Reclamar Ticket", emoji=emoji_logo(), style=discord.ButtonStyle.secondary,
                          custom_id="tk:reclamar"),
        discord.ui.Button(label="Calificar Bot", emoji="📝", style=discord.ButtonStyle.primary,
                          custom_id="tk:calbot"))


def enlazar(view: discord.ui.LayoutView) -> None:
    """Conecta cada botón/menú con su acción (por custom_id)."""
    for it in view.walk_children():
        cid = getattr(it, "custom_id", None)
        if cid == "tk:cerrar":
            it.callback = cerrar_cb
        elif cid == "tk:reclamar":
            it.callback = reclamar_cb
        elif cid == "tk:calbot":
            it.callback = calbot_cb
        elif cid == "tk:agregar":
            it.callback = hacer_agregar(it)


# ───────────── MENSAJE DEL TICKET ─────────────
def vista_ticket(titulo: str, usuario: discord.abc.User, creado: int, respuestas) -> discord.ui.LayoutView:
    v = discord.ui.LayoutView(timeout=None)
    v.add_item(discord.ui.TextDisplay(f"<@&{M.ROL_CONSULTOR}>"))   # ping fuera del recuadro
    caja = discord.ui.Container(accent_colour=M.COLOR)
    caja.add_item(discord.ui.Section(
        f"## {M.LOGO} Nuevo Ticket de {titulo}",
        f"**Bienvenido/a al ticket {usuario.mention}, espera a que un Trabajador tome este ticket "
        "y seas atendido.**",
        accessory=discord.ui.Thumbnail(usuario.display_avatar.url)))
    caja.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))
    caja.add_item(discord.ui.Section(
        "**• Estado del Ticket:**",
        accessory=discord.ui.Button(label="Pendiente", emoji="🟠",
                                    style=discord.ButtonStyle.secondary, disabled=True)))
    caja.add_item(discord.ui.TextDisplay(
        "**• Tomado por:** N/A\n"
        f"**• Tiempo transcurrido total:** <t:{creado}:F> · <t:{creado}:R>\n"
        "**• Nota:** ¡/calificar para registrar la atención que recibas!"))
    caja.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))
    caja.add_item(discord.ui.TextDisplay("\n\n".join(
        f"**{pregunta}**\n*{M.limpiar(valor)}*" for pregunta, valor in respuestas)))
    caja.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))
    caja.add_item(fila_select())
    caja.add_item(fila_botones())
    v.add_item(caja)
    enlazar(v)
    return v


async def crear_ticket(interaccion: discord.Interaction, tipo: str, respuestas: list[tuple[str, str]]):
    """Reemplaza a M.crear_ticket: misma creación de canal, mensaje nuevo."""
    titulo, _, destino_id, _ = M.TICKETS[tipo]
    guild, usuario = interaccion.guild, interaccion.user
    destino = guild.get_channel(destino_id) or await guild.fetch_channel(destino_id)
    rol = guild.get_role(M.ROL_CONSULTOR)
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
    await ticket.send(
        view=vista_ticket(titulo, usuario, creado, respuestas),
        allowed_mentions=discord.AllowedMentions(
            everyone=False, users=[usuario], roles=[discord.Object(id=M.ROL_CONSULTOR)]))

    datos_log = "\n\n".join(f"**{p}**\n> {M.limpiar(v)}" for p, v in respuestas)
    await M.registrar("🟢 Ticket abierto", discord.Colour.green(), [
        ("Ticket", f"{ticket.mention} (`{ticket.name}`)\nID: `{ticket.id}`"),
        ("Tipo", titulo),
        ("Autor", f"{usuario.mention} (`{usuario}`)\nID: `{usuario.id}`"),
        ("Fecha de apertura", f"<t:{creado}:F> · <t:{creado}:R>"),
        ("Respuestas", datos_log),
    ])
    return ticket


# ───────────── RECLAMAR ─────────────
async def reclamar_cb(i: discord.Interaction):
    if not es_staff(i.user):
        return await i.response.send_message("Solo un trabajador puede reclamar tickets.", ephemeral=True)
    if i.message.id in RECLAMANDO:
        return await i.response.send_message("Se está reclamando este ticket.", ephemeral=True)
    _, _, tomado = datos(i.message)
    if tomado:
        return await i.response.send_message(f"Este ticket ya fue reclamado por <@{tomado}>.",
                                             ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
    RECLAMANDO.add(i.message.id)
    try:
        ahora = int(discord.utils.utcnow().timestamp())
        v = discord.ui.LayoutView.from_message(i.message, timeout=None)
        for it in v.walk_children():
            if isinstance(it, discord.ui.TextDisplay) and "**• Tomado por:** N/A" in it.content:
                it.content = it.content.replace(
                    "**• Tomado por:** N/A", f"**• Tomado por:** {i.user.mention} <t:{ahora}:R>")
            botones = [it]
            if isinstance(it, discord.ui.Section):
                botones.append(it.accessory)
            for b in botones:
                if not isinstance(b, discord.ui.Button):
                    continue
                if b.disabled and b.label == "Pendiente":
                    b.label, b.emoji = "En atención", "🟢"
                elif getattr(b, "custom_id", None) == "tk:reclamar":
                    b.label, b.disabled = "Reclamado", True
        enlazar(v)
        await i.response.edit_message(view=v)

        aviso = discord.ui.LayoutView(timeout=None)
        caja = discord.ui.Container(accent_colour=M.COLOR)
        caja.add_item(discord.ui.TextDisplay(f"Ticket reclamado por {i.user.mention}"))
        aviso.add_item(caja)
        await i.message.reply(view=aviso, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        log.exception("No se pudo reclamar el ticket")
    finally:
        RECLAMANDO.discard(i.message.id)


# ───────────── AGREGAR USUARIOS ─────────────
def hacer_agregar(sel: discord.ui.UserSelect):
    async def agregar(i: discord.Interaction):
        autor, _, _ = datos(i.message)
        if not (es_staff(i.user) or i.user.id == autor):
            return await i.response.send_message("No tienes permiso para agregar usuarios.", ephemeral=True)
        miembros = [m for m in sel.values if not m.bot]
        if not miembros:
            return await i.response.send_message("Elige a una persona, no a un bot.", ephemeral=True)
        await i.response.defer()
        canal = i.channel
        try:
            for m in miembros:
                if isinstance(canal, discord.Thread):
                    await canal.add_user(m)
                else:
                    await canal.set_permissions(
                        m, overwrite=discord.PermissionOverwrite(
                            view_channel=True, send_messages=True,
                            read_message_history=True, attach_files=True),
                        reason=f"Agregado al ticket por {i.user}")
        except discord.HTTPException:
            log.exception("No se pudo agregar usuarios al ticket")
            return await i.followup.send("❌ No pude agregarlos. Revisa mis permisos.", ephemeral=True)
        await i.followup.send(
            f"➕ {i.user.mention} agregó a {', '.join(m.mention for m in miembros)} al ticket.",
            allowed_mentions=discord.AllowedMentions(users=miembros))
    return agregar


# ───────────── CERRAR ─────────────
async def cerrar_cb(i: discord.Interaction):
    if not es_staff(i.user):
        return await i.response.send_message("Solo un trabajador puede cerrar el ticket.", ephemeral=True)
    autor, titulo, tomado = datos(i.message)
    if not tomado:
        return await i.response.send_message("➔ Primero debes reclamar el ticket", ephemeral=True)
    await i.response.send_modal(MotivoCierre(autor, titulo, tomado))


def vista_cerrado(titulo: str, motivo: str, staff: discord.abc.User) -> discord.ui.LayoutView:
    enlace = f"https://discord.com/channels/{M.GUILD_ID}/{M.CANAL_COMANDOS}"
    v = discord.ui.LayoutView(timeout=None)
    caja = discord.ui.Container(accent_colour=M.COLOR)
    caja.add_item(discord.ui.TextDisplay(f"# {M.LOGO} Tu Ticket fue Cerrado"))
    caja.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))
    caja.add_item(discord.ui.TextDisplay(
        f"Estimado/a ciudadano, su ticket ha sido cerrado de \"{titulo}\"\n\n"
        "Esperamos que haya sido de su agrado."))
    caja.add_item(discord.ui.TextDisplay(
        f"**Motivo de cierre:**\n{motivo}\n\n**Cerrado por:**\n{staff.mention}"))
    caja.add_item(discord.ui.Separator())
    caja.add_item(discord.ui.TextDisplay(
        "Muchas Gracias si decides calificar el bot, para calificar al Trabajador que atendió tu "
        f"ticket utiliza `/calificar` en\n{enlace}"))
    caja.add_item(discord.ui.ActionRow(discord.ui.Button(
        label="Calificar Bot", emoji=emoji_logo(), style=discord.ButtonStyle.primary,
        custom_id="tk:calbot")))
    v.add_item(caja)
    enlazar(v)
    return v


async def avisar_cierre(autor_id, titulo: str, motivo: str, staff) -> bool:
    if not autor_id:
        return False
    try:
        usuario = M.client.get_user(autor_id) or await M.client.fetch_user(autor_id)
        await usuario.send(view=vista_cerrado(titulo, motivo, staff),
                           allowed_mentions=discord.AllowedMentions.none())
        return True
    except discord.HTTPException:
        return False


class MotivoCierre(discord.ui.Modal, title="Cerrar ticket"):
    motivo = discord.ui.TextInput(label="Motivo del cierre", max_length=500,
                                  style=discord.TextStyle.paragraph)

    def __init__(self, autor, titulo: str, tomado):
        super().__init__()
        self.autor, self.titulo, self.tomado = autor, titulo, tomado

    async def on_submit(self, i: discord.Interaction):
        canal, staff = i.channel, i.user
        if canal.id in M.cerrando:
            return await i.response.send_message("Este ticket ya se está cerrando.", ephemeral=True)
        M.cerrando.add(canal.id)
        motivo = M.limpiar(self.motivo.value)
        try:
            await i.response.defer()
            texto, total, participantes = await M.crear_transcripcion(canal)
            abierto = int(canal.created_at.timestamp())
            cerrado = discord.utils.utcnow()
            await M.registrar("🔴 Ticket cerrado", discord.Colour.red(), [
                ("Ticket", f"`{canal.name}`\nID: `{canal.id}`"),
                ("Tipo", self.titulo),
                ("Autor", f"<@{self.autor}>\nID: `{self.autor}`" if self.autor else "No disponible"),
                ("Reclamado por", f"<@{self.tomado}>" if self.tomado else "Nadie"),
                ("Cerrado por", f"{staff.mention} (`{staff}`)\nID: `{staff.id}`"),
                ("Motivo del cierre", motivo),
                ("Apertura", f"<t:{abierto}:F>"),
                ("Cierre", f"<t:{int(cerrado.timestamp())}:F>"),
                ("Duración", M.duracion(cerrado - canal.created_at)),
                ("Actividad", f"{total} mensajes\nParticipantes: {participantes}"),
            ], transcripcion=(f"transcripcion-{canal.id}.txt", texto))
            enviado = await avisar_cierre(self.autor, self.titulo, motivo, staff)
            await i.followup.send(
                f"🔒 Ticket cerrado por {staff.mention}. Se borrará en 5 segundos."
                + ("" if enviado else "\n⚠️ No pude enviarle el aviso por DM al usuario."),
                allowed_mentions=discord.AllowedMentions.none())
            await asyncio.sleep(5)
            await canal.delete()
        except discord.HTTPException:
            log.exception("No se pudo cerrar el ticket %s", canal.id)
            await i.followup.send("❌ No se pudo completar el cierre. Revisa los permisos y los logs.",
                                  ephemeral=True)
        finally:
            M.cerrando.discard(canal.id)


# ───────────── CALIFICAR BOT ─────────────
async def calbot_cb(i: discord.Interaction):
    if i.message and (i.message.id, i.user.id) in CALIFICADOS:
        return await i.response.send_message("Ya calificaste, ¡gracias!", ephemeral=True)
    await i.response.send_modal(CalificarBot())


class CalificarBot(discord.ui.Modal, title="Calificar bot"):
    estrellas = discord.ui.Label(text="¿Cuántas estrellas?", component=discord.ui.Select(
        options=[discord.SelectOption(label="⭐" * n, value=str(n)) for n in range(1, 6)]))

    async def on_submit(self, i: discord.Interaction):
        await i.response.defer(ephemeral=True)
        n = int(self.estrellas.component.values[0])
        if i.message:
            CALIFICADOS.add((i.message.id, i.user.id))
        M.sumar(n)
        await M.enviar_canal(M.CANAL_LOG_CALIF, allowed_mentions=discord.AllowedMentions.none(), view=M.vista(
            f"## {M.LOGO} Calificación del bot",
            None,
            f"**Usuario:** {i.user.mention} (`{i.user.id}`)\n**Estrellas:** {'⭐' * n}\n"
            "**Origen:** Sistema de tickets"))
        if i.guild is None and i.message:  # en el DM se apaga el botón
            try:
                v = discord.ui.LayoutView.from_message(i.message, timeout=None)
                for it in v.walk_children():
                    if getattr(it, "custom_id", None) == "tk:calbot":
                        it.disabled, it.label = True, "¡Gracias por calificar!"
                enlazar(v)
                await i.message.edit(view=v)
            except Exception:
                log.warning("No pude apagar el botón de calificar", exc_info=True)
        await i.followup.send("¡Gracias por tu calificación!", ephemeral=True)


# ───────────── INSTALACIÓN ─────────────
def instalar(mod) -> None:
    global M
    M = mod
    mod.crear_ticket = crear_ticket  # Formulario.on_submit usa este nombre en tiempo de ejecución
    client = mod.client
    original = client.setup_hook

    async def setup_hook():
        await original()
        base = discord.ui.LayoutView(timeout=None)
        caja = discord.ui.Container()
        caja.add_item(fila_select())
        caja.add_item(fila_botones())
        base.add_item(caja)
        enlazar(base)
        client.add_view(base)  # mantiene vivos los botones tras reiniciar
        log.info("Sistema de tickets nuevo instalado")

    client.setup_hook = setup_hook
