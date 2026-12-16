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
COLOR = discord.Colour(0x206694)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bienvenidas")


def buscar_imagen() -> Path | None:
    """Busca 'welcomesat' (png, jpg, gif o webp) en cualquier carpeta del repositorio."""
    for ruta in Path(__file__).parent.rglob("*"):
        if ruta.stem.lower() == "welcomesat" and ruta.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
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


@client.tree.command(name="probar_bienvenida", description="Envía una bienvenida de prueba",
                     guild=discord.Object(id=GUILD_ID))
@app_commands.default_permissions(administrator=True)
async def probar_bienvenida(interaccion: discord.Interaction):
    await interaccion.response.defer(ephemeral=True)
    try:
        await enviar_bienvenida(interaccion.user)
        await interaccion.followup.send("✅ Bienvenida de prueba enviada.", ephemeral=True)
    except discord.HTTPException as error:
        await interaccion.followup.send(f"❌ No se pudo enviar: {error}", ephemeral=True)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Falta la variable DISCORD_TOKEN en Railway.")
    client.run(TOKEN, log_handler=None)
