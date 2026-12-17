"""Sistema de empresas del SAT: panel, apodos, suspensión, eliminación y avisos."""
import asyncio
import json
import logging
from types import SimpleNamespace

import discord

log = logging.getLogger("empresas")

CANAL_EMPRESAS = 1583177963464040628
ROL_JEFE = 1440386417741004833
ROL_EJECUTIVO = 1575656798248243270
PIE_EMBED = "Servicio de Administración Tributaria (SAT)"

# (título, nombre que toma un rol al eliminar la empresa, roles en orden)
# Un rol cuyo nombre empiece por "Libre" no se muestra.
GRUPOS = [
    ("Empresas", "Libre", [
        1560988922086162494, 1560968119864787016, 1563263414225342514, 1583004999737282560,
        1560968615044587570, 1583005220068261939, 1583005264842461294, 1583005938527506552,
        1583006075207295047, 1583006189518594078, 1583011682114994286, 1583178554181685299,
        1583178642396283130, 1583178874601209866, 1583178978972405813, 1583178742233174278,
    ]),
    ("Empresas Seguridad", "Libre_Seguridad", [
        1560992079406964796, 1561716668697288714, 1583006485498044476,
        1583181341787168800, 1583181261403332680, 1583181040258912457,
    ]),
]
IDS = [rid for _, _, roles in GRUPOS for rid in roles]

bot = None  # módulo principal, se asigna en instalar()
cambios = asyncio.Event()
perdieron: set[int] = set()  # miembros a quienes se les quitó una empresa
ocupado = asyncio.Lock()


# ---------- Datos ----------
def archivo_estado():
    return bot.DATOS / "empresas.json"


def suspendidas() -> set[int]:
    ruta = archivo_estado()
    return set(json.loads(ruta.read_text(encoding="utf-8"))) if ruta.exists() else set()


def marcar(rid: int, suspendida: bool):
    datos = suspendidas()
    datos.add(rid) if suspendida else datos.discard(rid)
    archivo_estado().write_text(json.dumps(list(datos)), encoding="utf-8")


def activa(rol) -> bool:
    return rol is not None and not rol.name.lower().startswith("libre")


def empresas_de(miembro) -> list[discord.Role]:
    ids = {r.id for r in miembro.roles}
    roles = (miembro.guild.get_role(rid) for rid in IDS if rid in ids)
    return [r for r in roles if activa(r)]


def personas(rol, cargo: int) -> list[discord.Member]:
    return sorted((m for m in rol.members if not m.bot and m.get_role(cargo)),
                  key=lambda m: m.display_name.casefold())


# ---------- Apodos ----------
async def poner_apodo(miembro: discord.Member):
    """Rango | Nombre | Empresa. Sustituye a la función original del bot."""
    if miembro.bot:
        return
    prefijo = bot.rango(miembro)
    empresas = [r.name for r in empresas_de(miembro)]
    perdio = miembro.id in perdieron
    perdieron.discard(miembro.id)
    if not (prefijo or empresas or perdio):
        return
    partes = [p.strip() for p in miembro.display_name.split("|") if p.strip()] or [miembro.name]
    if len(partes) > 1 and partes[0].upper() in {p for _, p in bot.JERARQUIA}:
        partes = partes[1:]
    if empresas or perdio:
        partes = [partes[0].split()[0], *empresas]  # solo el primer nombre
    apodo = " | ".join(([prefijo] if prefijo else []) + partes)[:32].rstrip(" |")
    if apodo == miembro.display_name:
        return
    try:
        await miembro.edit(nick=apodo)
    except discord.HTTPException:
        log.warning("No pude cambiar el apodo de %s", miembro)


# ---------- Panel público ----------
def menciones(lista) -> str:
    if not lista:
        return "*Vacante*"
    extra = f"\ny {len(lista) - 10} más" if len(lista) > 10 else ""
    return "\n".join(m.mention for m in lista[:10]) + extra


def destinatarios(rol) -> list[discord.Member]:
    """Jefes y ejecutivos de una empresa, sin repetir."""
    return list(dict.fromkeys(personas(rol, ROL_JEFE) + personas(rol, ROL_EJECUTIVO)))


def tarjetas(guild) -> list[discord.Embed]:
    """Embeds clásicos: son los que permiten poner Jefe y Ejecutivo en columnas."""
    fuera, salida = suspendidas(), []
    for titulo, _, ids in GRUPOS:
        roles = [r for r in map(guild.get_role, ids) if activa(r)]
        for n in range(0, max(len(roles), 1), 8):  # 25 campos por embed: 8 empresas
            e = discord.Embed(title=titulo if n == 0 else None, colour=bot.COLOR)
            for r in roles[n:n + 8]:
                estado = "🔴 Suspendida" if r.id in fuera else "🟢 Activa"
                e.add_field(name="\u200b", value=f"{r.mention}  ·  **Estado:** {estado}", inline=False)
                e.add_field(name="Jefe", value=menciones(personas(r, ROL_JEFE)), inline=True)
                e.add_field(name="Ejecutivo", value=menciones(personas(r, ROL_EJECUTIVO)), inline=True)
            if not roles:
                e.description = "*Sin empresas registradas.*"
            e.set_footer(text=PIE_EMBED)
            salida.append(e)
    return salida


def paginar(embeds) -> list[list[discord.Embed]]:
    """Máximo por mensaje: 10 embeds y 6000 caracteres."""
    paginas = [[]]
    for e in embeds:
        actual = paginas[-1]
        if actual and (len(actual) >= 9 or sum(map(len, actual)) + len(e) > 6000):
            paginas.append([])
        paginas[-1].append(e)
    return paginas


def firma(embeds) -> list:
    """Contenido visible (sin la foto), para no editar si nada cambió."""
    return [(e.title, e.description, [(f.name, f.value) for f in e.fields])
            for e in embeds if e.title or e.fields or e.description]


def boton_config():
    return bot.boton("Configurar", "emp:config", discord.ButtonStyle.secondary, abrir_config,
                     emoji=discord.PartialEmoji.from_str(bot.LOGO))


def vista_boton() -> discord.ui.View:
    vista = discord.ui.View(timeout=None)
    vista.add_item(boton_config())
    return vista


def es_panel(m) -> bool:
    if m.author.id != bot.client.user.id:
        return False
    if m.flags.components_v2:  # panel de la versión anterior
        return "**Estado:**" in "".join(bot.textos(m.components))
    return any(e.footer.text == PIE_EMBED for e in m.embeds)


async def refrescar(guild, forzar: bool = False):
    canal = bot.client.get_channel(CANAL_EMPRESAS) or await bot.client.fetch_channel(CANAL_EMPRESAS)
    encontrados = [m async for m in canal.history(limit=50) if es_panel(m)]
    encontrados.reverse()
    primera_vez = not encontrados
    previos = []
    for m in encontrados:
        if m.flags.components_v2:  # no se puede convertir en embed: se reemplaza
            await m.delete()
        else:
            previos.append(m)

    paginas = paginar(tarjetas(guild))
    for n, embeds in enumerate(paginas):
        ultimo = n == len(paginas) - 1
        anterior = previos[n] if n < len(previos) else None
        if (anterior and not forzar and firma(anterior.embeds) == firma(embeds)
                and bool(anterior.components) == ultimo):
            continue
        archivos = []
        ruta = bot.buscar_imagen("empresas") if n == 0 else None
        if ruta:
            nombre = "empresas" + ruta.suffix.lower()
            archivos.append(discord.File(ruta, filename=nombre))
            arriba = discord.Embed(colour=bot.COLOR).set_image(url=f"attachment://{nombre}")
            embeds = [arriba, *embeds]
        vista = vista_boton() if ultimo else None
        if anterior:
            await anterior.edit(embeds=embeds, attachments=archivos, view=vista)
        else:
            await canal.send(embeds=embeds, files=archivos, **({"view": vista} if vista else {}))
    for sobrante in previos[len(paginas):]:
        await sobrante.delete()

    if primera_vez:  # ping una sola vez: las menciones dentro de un embed no notifican
        gente = list(dict.fromkeys(m.mention for r in map(guild.get_role, IDS) if activa(r)
                                   for m in destinatarios(r)))
        if gente:
            await canal.send(" ".join(gente[:80]), delete_after=5,
                             allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True))


def programar():
    cambios.set()


async def ciclo():
    await bot.client.wait_until_ready()
    guild = bot.client.get_guild(bot.GUILD_ID)
    if guild is None:
        return log.error("No encontré el servidor")
    if not guild.chunked:
        await guild.chunk()
    for miembro in {m for r in map(guild.get_role, IDS) if activa(r) for m in r.members}:
        await poner_apodo(miembro)
    forzar = True
    cambios.set()
    while not bot.client.is_closed():
        await cambios.wait()
        await asyncio.sleep(3)  # agrupa los cambios seguidos
        cambios.clear()
        try:
            await refrescar(guild, forzar)
            forzar = False
        except Exception:
            log.exception("No se pudo actualizar el panel de empresas")


# ---------- DMs ----------
def vista_dm(texto: str, tipo: str | None = None, calificar: bool = False):
    botones = []
    if tipo == "ticket":
        botones.append(bot.boton("Abrir ticket", "emp:ticket", discord.ButtonStyle.secondary, abrir_ticket))
    if tipo == "justificar":
        botones.append(bot.boton("Justificar", "emp:justificar", discord.ButtonStyle.secondary, abrir_ticket))
    if calificar:
        botones.append(bot.boton("Calificar bot", "emp:calificar", discord.ButtonStyle.primary, pedir_estrellas))
    return bot.vista(texto, *([discord.ui.ActionRow(*botones)] if botones else []))


async def abrir_ticket(i: discord.Interaction):
    await i.response.send_modal(bot.Formulario("atencion"))


async def pedir_estrellas(i: discord.Interaction):
    class Estrellas(bot.Calificacion):
        async def on_submit(self, j: discord.Interaction):
            await j.response.defer()
            n = int(self.estrellas.component.values[0])
            bot.sumar(n)
            texto = next(t for t in bot.textos(j.message.components) if t.startswith("## "))
            await j.message.edit(view=vista_dm(texto, "justificar"))
            await bot.enviar_canal(
                bot.CANAL_SOLIC, allowed_mentions=discord.AllowedMentions.none(),
                content=f"El usuario {j.user.mention} ha dejado {n} estrellas de calificación al bot.")
            await j.followup.send("¡Gracias por tu calificación!")

    await i.response.send_modal(Estrellas())


async def enviar_dms(miembros, texto, tipo=None, calificar=False) -> str:
    enviados = 0
    for m in miembros:
        try:
            await m.send(view=vista_dm(texto, tipo, calificar))
            enviados += 1
        except discord.HTTPException:
            pass
    return f"DM enviado a {enviados} de {len(miembros)} persona(s)."


# ---------- Configuración ----------
async def permitido(i: discord.Interaction) -> bool:
    if i.guild and i.user.guild_permissions.manage_roles:
        return True
    await i.response.send_message("No tienes permiso.", ephemeral=True)
    return False


def menu(texto, opciones, accion):
    s = discord.ui.Select(placeholder=texto, options=opciones[:25])

    async def elegido(i: discord.Interaction):
        if await permitido(i):
            await accion(i, s.values[0])

    s.callback = elegido
    return discord.ui.ActionRow(s)


def vista_config(guild, rid: int | None = None):
    fuera = suspendidas()
    opciones = [discord.SelectOption(label=r.name[:100], value=str(r.id), default=r.id == rid,
                                     description="Suspendida" if r.id in fuera else "Activa")
                for r in map(guild.get_role, IDS) if activa(r)]
    if not opciones:
        return bot.vista("No hay empresas registradas.")
    partes = ["## Configuración de Empresas", menu("1. Escoge una empresa", opciones, elegir_empresa)]
    if rid:
        estado = "🔴 Suspendida" if rid in fuera else "🟢 Activa"
        partes.append(f"<@&{rid}>  ·  **Estado actual:** {estado}")

        async def gestion(i, valor):
            await (confirmar_eliminar(i, rid) if valor == "eliminar" else cambiar_estado(i, rid, valor == "suspender"))

        async def aviso(i, valor):
            if valor == "otro":
                return await i.response.send_modal(Aviso(rid))
            await i.response.defer(ephemeral=True, thinking=True)
            await avisar_empresa(i, rid, "Actividad Empresarial", lambda nombre:
                f"Se ha enviado un recordatorio de subir la Actividad Semanal de tu Empresa con nombre "
                f"**\"{nombre}\"**.\n\nPor favor, cumpla con la actividad o en caso de ser necesario justifique.")

        alternar = (discord.SelectOption(label="Reactivar Empresa", value="reactivar", emoji="🟢")
                    if rid in fuera else
                    discord.SelectOption(label="Suspender Empresa", value="suspender", emoji="⏸️"))
        partes += [
            menu("2. Suspensión y Eliminación", [
                alternar, discord.SelectOption(label="Eliminar Empresa", value="eliminar", emoji="🗑️")], gestion),
            menu("3. Avisos a Empresas", [
                discord.SelectOption(label="Actividad Empresarial", value="actividad", emoji="📋"),
                discord.SelectOption(label="Otro", value="otro", emoji="✏️")], aviso),
        ]
    return bot.vista(*partes)


async def abrir_config(i: discord.Interaction):
    if await permitido(i):
        await i.response.send_message(view=vista_config(i.guild), ephemeral=True,
                                      allowed_mentions=discord.AllowedMentions.none())


async def elegir_empresa(i: discord.Interaction, valor: str):
    await i.response.edit_message(view=vista_config(i.guild, int(valor)),
                                  allowed_mentions=discord.AllowedMentions.none())


async def cambiar_estado(i: discord.Interaction, rid: int, suspender: bool):
    await i.response.defer(ephemeral=True, thinking=True)
    rol = i.guild.get_role(rid)
    if not activa(rol) or (rid in suspendidas()) == suspender:
        return await i.followup.send("La empresa ya cambió, abre el menú de nuevo.", ephemeral=True)
    marcar(rid, suspender)
    programar()
    if suspender:
        texto = (f"## {bot.LOGO} Tu empresa fue Suspendida\nSe ha suspendido la Empresa **\"{rol.name}\"**, "
                 "recomendamos abrir ticket en caso de que sea posible y conozca el motivo.\n\n"
                 "*De momento tu empresa no puede ejercer labores.*")
    else:
        texto = (f"## {bot.LOGO} Tu empresa fue Reactivada\nSe ha levantado la suspensión de la Empresa "
                 f"**\"{rol.name}\"**.\n\n*Tu empresa ya puede ejercer labores.*")
    resumen = await enviar_dms(destinatarios(rol), texto, "ticket" if suspender else None)
    await registrar(i, "Empresa suspendida" if suspender else "Empresa reactivada", rol.name)
    await i.followup.send(f"✅ **{rol.name}** {'suspendida' if suspender else 'reactivada'}. {resumen}",
                          ephemeral=True)


async def confirmar_eliminar(i: discord.Interaction, rid: int):
    async def si(j: discord.Interaction):
        if await permitido(j):
            await eliminar(j, rid)

    await i.response.send_message(ephemeral=True, allowed_mentions=discord.AllowedMentions.none(), view=bot.vista(
        f"## ⚠️ Eliminar <@&{rid}>\nSe quitará el rol a todos sus integrantes y quedará como Libre.",
        discord.ui.ActionRow(bot.boton("Sí, eliminar", None, discord.ButtonStyle.danger, si))))


async def eliminar(i: discord.Interaction, rid: int):
    await i.response.defer(ephemeral=True, thinking=True)
    async with ocupado:
        guild = i.guild
        rol = guild.get_role(rid)
        if not activa(rol):
            return await i.followup.send("Esa empresa ya fue eliminada.", ephemeral=True)
        cargos = [r for r in map(guild.get_role, (ROL_JEFE, ROL_EJECUTIVO)) if r]
        if any(r >= guild.me.top_role for r in (rol, *cargos)):
            return await i.followup.send("Sube el rol del bot por encima de los roles de empresa, "
                                         "Jefes y Ejecutivo.", ephemeral=True)
        nombre = rol.name
        libre = next(libre for _, libre, ids in GRUPOS if rid in ids)
        try:
            for m in list(rol.members):
                quitar = [rol]
                # Conserva Jefe/Ejecutivo solo si todavía tiene otra empresa
                if not any(r.id != rid for r in empresas_de(m)):
                    quitar += [r for r in cargos if m.get_role(r.id)]
                perdieron.add(m.id)
                await m.remove_roles(*quitar, reason=f"Empresa eliminada por {i.user}")
            await rol.edit(name=libre, reason=f"Empresa eliminada por {i.user}")
        except discord.HTTPException:
            log.exception("No se pudo eliminar %s", nombre)
            return await i.followup.send("❌ No se completó. Revisa permisos e inténtalo de nuevo.",
                                         ephemeral=True)
        marcar(rid, False)
    programar()
    await registrar(i, "Empresa eliminada", nombre)
    await i.followup.send(f"✅ **{nombre}** eliminada.", ephemeral=True)


async def avisar_empresa(i, rid: int, titulo: str, cuerpo):
    rol = i.guild.get_role(rid)
    if not activa(rol):
        return await i.followup.send("Esa empresa ya no existe.", ephemeral=True)
    texto = (f"## {bot.LOGO} {titulo}\n{cuerpo(rol.name)}\n\n"
             "-# Este Mensaje es mandado por un Trabajador, no es automático.")
    resumen = await enviar_dms(destinatarios(rol), texto, "justificar", calificar=True)
    await registrar(i, f"Aviso: {titulo}", rol.name)
    await i.followup.send(resumen, ephemeral=True)


class Aviso(discord.ui.Modal, title="Aviso a la empresa"):
    motivo = discord.ui.TextInput(label="Motivo", max_length=500, style=discord.TextStyle.paragraph)
    accion = discord.ui.TextInput(label="¿Qué tiene que hacer la empresa?", max_length=500,
                                  style=discord.TextStyle.paragraph)

    def __init__(self, rid: int):
        super().__init__()
        self.rid = rid

    async def on_submit(self, i: discord.Interaction):
        await i.response.defer(ephemeral=True, thinking=True)
        await avisar_empresa(i, self.rid, "Aviso a tu Empresa", lambda nombre:
            f"Tu Empresa **\"{nombre}\"** ha recibido un aviso.\n\n"
            f"**Motivo:**\n> {bot.limpiar(self.motivo.value)}\n\n"
            f"**Qué debes hacer:**\n> {bot.limpiar(self.accion.value)}")


async def registrar(i, titulo: str, empresa: str):
    await bot.registrar(f"🏢 {titulo}", bot.COLOR, [
        ("Empresa", empresa), ("Por", f"{i.user.mention} (`{i.user.id}`)")])


# ---------- Conexión con el bot ----------
def instalar(modulo):
    global bot
    bot = modulo
    client = bot.client
    crear_original = bot.crear_ticket
    setup_original = client.setup_hook
    update_original = client.on_member_update
    join_original = client.on_member_join
    remove_original = client.on_member_remove

    async def crear_ticket(i, tipo, respuestas):
        if i.guild is None:  # el botón se pulsó en un DM
            guild = client.get_guild(bot.GUILD_ID)
            usuario = guild.get_member(i.user.id) or await guild.fetch_member(i.user.id)
            i = SimpleNamespace(guild=guild, user=usuario)
        return await crear_original(i, tipo, respuestas)

    async def setup_hook():
        await setup_original()
        client.add_view(vista_boton())
        client.add_view(vista_dm("x", "ticket"))
        client.add_view(vista_dm("x", "justificar", True))
        client.tarea_empresas = client.loop.create_task(ciclo())

    async def on_member_update(antes, despues):
        if despues.guild.id == bot.GUILD_ID:
            if {r.id for r in antes.roles} - {r.id for r in despues.roles} & set(IDS):
                perdieron.add(despues.id)
            if antes.roles != despues.roles or antes.display_name != despues.display_name:
                programar()
        await update_original(antes, despues)

    async def on_member_join(miembro):
        programar()
        await join_original(miembro)

    async def on_member_remove(miembro):
        programar()
        await remove_original(miembro)

    async def on_guild_role_update(antes, despues):
        if despues.id not in IDS or antes.name == despues.name:
            return
        if not activa(antes) or not activa(despues):
            marcar(despues.id, False)  # empresa nueva o liberada
        programar()
        for miembro in despues.members:
            if not activa(despues):
                perdieron.add(miembro.id)
            await poner_apodo(miembro)

    bot.poner_apodo = poner_apodo
    bot.crear_ticket = crear_ticket
    client.setup_hook = setup_hook
    for evento in (on_member_update, on_member_join, on_member_remove, on_guild_role_update):
        client.event(evento)
