"""Configuração de diretórios e variáveis de ambiente da aplicação."""

import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    DIRETORIO_BASE = Path(sys.executable).resolve().parent
else:
    DIRETORIO_BASE = Path(__file__).resolve().parent

ARQUIVO_INI = DIRETORIO_BASE / "tradutor_rpg_gui.ini"
PLAYWRIGHT_BROWSERS_PATH = str(Path.home() / "AppData" / "Local" / "ms-playwright")
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = PLAYWRIGHT_BROWSERS_PATH
