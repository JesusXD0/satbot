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
EMOJI_JEFE = "<:Jefe:1583202781274046475>"
EMOJI_EJECUTIVO = "<:Ejecutivo:1583203344732917930>"

# (título, nombre que toma un rol al eliminar la empresa, roles en orden)
# Un rol cuyo nombre empiece por "Libre" no se muestra.
GRUPOS = [
    ("🏢 Empresas", "Libre", [
        1560988922086162494, 1560968119864787016, 1563263414225342514, 1583004999737282560,
        1560968615044587570, 1583005220068261939, 1583005264842461294, 1583005938527506552,
        1583006075207295047, 1583006189518594078, 1583011682114994286, 1583178554181685299,
        1583178642396283130, 1583178874601209866, 1583178978972405813, 1583178742233174278,
    ]),
    ("🛡️ Empresas Seguridad", "Libre_Seguridad", [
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
