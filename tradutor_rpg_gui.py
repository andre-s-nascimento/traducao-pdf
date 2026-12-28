# cSpell:disable
"""Ponto de entrada do Tradutor Visual de RPG; a implementação fica no pacote `tradutor`."""

import configparser
import os
import sys
import threading
from pathlib import Path

if getattr(sys, "frozen", False):
    DIRETORIO_BASE = Path(sys.executable).resolve().parent
else:
    DIRETORIO_BASE = Path(__file__).resolve().parent


def _determinar_caminho_navegadores(
    diretorio_base: Path, caminho_padrao: Path
) -> Path:
    caminho_portatil = diretorio_base / "ms-playwright"
    return caminho_portatil if caminho_portatil.is_dir() else caminho_padrao


os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(
    _determinar_caminho_navegadores(
        DIRETORIO_BASE, Path.home() / "AppData" / "Local" / "ms-playwright"
    )
)

import customtkinter as ctk

from tradutor.config import ConfigMixin
from tradutor.fluxo import FluxoMixin
from tradutor.glossario import GlossarioMixin
from tradutor.navegador import NavegadorMixin
from tradutor.pdf import PdfMixin
from tradutor.texto import TextoMixin
from tradutor.ui.acoes import AcoesMixin
from tradutor.ui.principal import InterfaceMixin
from version import __version__

# Configuração visual do CustomTkinter
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class TradutorRPGGui(
    InterfaceMixin,
    AcoesMixin,
    ConfigMixin,
    PdfMixin,
    TextoMixin,
    GlossarioMixin,
    NavegadorMixin,
    FluxoMixin,
    ctk.CTk,
):
    def __init__(self, diretorio_base: Path | None = None):
        super().__init__()

        self.diretorio_base = diretorio_base or DIRETORIO_BASE
        self.arquivo_ini = self.diretorio_base / "tradutor_rpg_gui.ini"
        self.arquivo_log = self.diretorio_base / "tradutor_rpg_gui.log"
        self.arquivo_prompts = self.diretorio_base / "prompts_por_livro.json"
        self.arquivo_progresso_glossario = self.diretorio_base / "progresso_glossario.json"
        self._lock_log = threading.Lock()

        self.title(f"Tradutor Visual de RPG - Gemini Automator v{__version__}")
        self.geometry("1024x900")
        self.minsize(880, 760)
        self.resizable(True, True)

        self._avisos_inicializacao: list[str] = []
        self.config_ini: configparser.ConfigParser = self._carregar_ou_criar_ini()
        tema_configurado = self.config_ini["CONFIG"].get("tema", "dark").strip().lower()
        self.tema_atual = tema_configurado if tema_configurado in ("light", "dark") else "dark"
        ctk.set_appearance_mode(self.tema_atual)
        self.prompts_por_livro = self._carregar_prompts_iniciais()

        self.pasta_pdf = (self.diretorio_base / self.config_ini["PASTAS"]["pasta_pdf"]).resolve()
        self.pasta_pdf_concluidos = (self.diretorio_base / self.config_ini["PASTAS"]["pasta_pdf_concluidos"]).resolve()
        self.pasta_entrada = (self.diretorio_base / self.config_ini["PASTAS"]["pasta_original"]).resolve()
        self.pasta_saida = (self.diretorio_base / self.config_ini["PASTAS"]["pasta_traduzida"]).resolve()
        self.perfil_chrome = (self.diretorio_base / "perfil_chrome_gemini").resolve()

        for pasta in (self.pasta_pdf, self.pasta_pdf_concluidos, self.pasta_entrada, self.pasta_saida, self.perfil_chrome):
            pasta.mkdir(parents=True, exist_ok=True)

        self.rodando = False
        self._operacao_ativa = False
        self.evento_login = threading.Event()
        self.pdfs_disponiveis: list[Path] = []
        self.total_paginas_pdf_atual = 0
        self.falhas_consecutivas = 0
        self.max_falhas_consecutivas = 2

        # Estado em memória dos dois prompts (imagem vs. texto)
        self.prompt_imagem_atual = self.config_ini["CONFIG"]["prompt_imagem"]
        self.prompt_texto_atual = self.config_ini["CONFIG"]["prompt_texto"]
        self.opcao_prompt_glossario_ativa = False
        self.modo_atual = self.config_ini["CONFIG"].get("modo_operacao", "imagem").strip().lower()
        if self.modo_atual not in ("imagem", "texto"):
            self.modo_atual = "imagem"

        self._construir_interface()
        self._verificar_pdf_na_pasta()
        self._exibir_avisos_inicializacao()


if __name__ == "__main__":
    app = TradutorRPGGui()
    app.mainloop()
