# cSpell:disable
import contextlib
import threading
from datetime import datetime
from pathlib import Path

import customtkinter as ctk

from tradutor_rpg_constants import (
    EXTENSOES_IMAGEM,
    EXTENSOES_IMAGEM_A4,
    EXTENSOES_TRADUZIDAS,
    PADRAO_GLOB_PDF,
    PROMPT_IMAGEM_PADRAO,
    PROMPT_TEXTO_PADRAO,
    SELETOR_IMAGENS_GERADAS,
    SELETOR_INPUT_ARQUIVO,
    SELETOR_RESPOSTA_MODELO,
    SUFIXO_TXT_ORIGINAL,
    SUFIXO_TXT_PTBR,
    URL_GEMINI,
)
from tradutor_rpg_dialogs import JanelaLivrosTraduzidos, JanelaReprocessarPDF, JanelaSelecionarPrompt
from tradutor_rpg_environment import ARQUIVO_INI, DIRETORIO_BASE, PLAYWRIGHT_BROWSERS_PATH
from tradutor_rpg_pdf import PDFOperationsMixin
from tradutor_rpg_prompts import PromptConfigMixin
from tradutor_rpg_translation import TranslationWorkflowMixin

try:
    import winsound
except ImportError:
    winsound = None

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

__all__ = [
    "TradutorRPGGui",
    "ARQUIVO_INI",
    "DIRETORIO_BASE",
    "PLAYWRIGHT_BROWSERS_PATH",
    "JanelaLivrosTraduzidos",
    "JanelaReprocessarPDF",
    "JanelaSelecionarPrompt",
    "SELETOR_INPUT_ARQUIVO",
    "URL_GEMINI",
    "PADRAO_GLOB_PDF",
    "SELETOR_RESPOSTA_MODELO",
    "SELETOR_IMAGENS_GERADAS",
    "SUFIXO_TXT_ORIGINAL",
    "SUFIXO_TXT_PTBR",
    "EXTENSOES_TRADUZIDAS",
    "EXTENSOES_IMAGEM",
    "EXTENSOES_IMAGEM_A4",
    "PROMPT_IMAGEM_PADRAO",
    "PROMPT_TEXTO_PADRAO",
]


class TradutorRPGGui(PromptConfigMixin, PDFOperationsMixin, TranslationWorkflowMixin, ctk.CTk):

    def __init__(self, diretorio_base: Path | None = None):
        super().__init__()

        self.diretorio_base = diretorio_base or DIRETORIO_BASE
        self.arquivo_ini = self.diretorio_base / "tradutor_rpg_gui.ini"
        self.arquivo_log = self.diretorio_base / "tradutor_rpg_gui.log"
        self.arquivo_prompts = self.diretorio_base / "prompts_por_livro.json"
        self._lock_log = threading.Lock()

        self.title("Tradutor Visual de RPG - Gemini Automator")
        self.geometry("880x755")
        self.resizable(False, False)

        self.config_ini = self._carregar_ou_criar_ini()
        self.prompts_por_livro = self._carregar_prompts_por_livro()

        self.pasta_pdf = (self.diretorio_base / self.config_ini["PASTAS"]["pasta_pdf"]).resolve()
        self.pasta_pdf_concluidos = (self.diretorio_base / self.config_ini["PASTAS"]["pasta_pdf_concluidos"]).resolve()
        self.pasta_entrada = (self.diretorio_base / self.config_ini["PASTAS"]["pasta_original"]).resolve()
        self.pasta_saida = (self.diretorio_base / self.config_ini["PASTAS"]["pasta_traduzida"]).resolve()
        self.perfil_chrome = (self.diretorio_base / "perfil_chrome_gemini").resolve()

        for pasta in (self.pasta_pdf, self.pasta_pdf_concluidos, self.pasta_entrada, self.pasta_saida, self.perfil_chrome):
            pasta.mkdir(parents=True, exist_ok=True)

        self.rodando = False
        self.evento_login = threading.Event()
        self.pdfs_disponiveis: list[Path] = []
        self.total_paginas_pdf_atual = 0
        self.falhas_consecutivas = 0
        self.max_falhas_consecutivas = 2

        # Estado em memória dos dois prompts (imagem vs. texto)
        self.prompt_imagem_atual = self.config_ini["CONFIG"]["prompt_imagem"]
        self.prompt_texto_atual = self.config_ini["CONFIG"]["prompt_texto"]
        self.modo_atual = self.config_ini["CONFIG"].get("modo_operacao", "imagem").strip().lower()
        if self.modo_atual not in ("imagem", "texto"):
            self.modo_atual = "imagem"

        self._construir_interface()
        self._verificar_pdf_na_pasta()

    def _tocar_alerta_sonoro(self, tipo: str = "sucesso"):
        """Emite aviso sonoro nativo do Windows ('login', 'sucesso' ou 'alerta')."""
        if not winsound:
            self.after(0, self.bell)
            return

        try:
            if tipo == "login":
                winsound.Beep(660, 150)
                winsound.Beep(880, 220)
            elif tipo == "sucesso":
                winsound.Beep(880, 180)
                winsound.Beep(1175, 300)
            else:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                winsound.Beep(440, 450)
        except RuntimeError:
            self.after(0, self.bell)

    def _construir_interface(self):
        frame_arquivos = ctk.CTkFrame(self)
        frame_arquivos.pack(fill="x", padx=20, pady=(15, 8))

        ctk.CTkLabel(
            frame_arquivos, text="Arquivo PDF (./livro_pdf):", width=165, anchor="w",
            font=ctk.CTkFont(weight="bold")
        ).grid(row=0, column=0, padx=10, pady=(10, 4))

        self.var_nome_pdf = ctk.StringVar(value="Nenhum PDF encontrado")
        self.entry_pdf = ctk.CTkEntry(
            frame_arquivos, textvariable=self.var_nome_pdf, width=410, state="readonly"
        )
        self.dropdown_pdf = ctk.CTkOptionMenu(
            frame_arquivos,
            variable=self.var_nome_pdf,
            values=["Nenhum PDF"],
            width=410,
            command=self._ao_selecionar_pdf_dropdown,
        )
        self.entry_pdf.grid(row=0, column=1, padx=5, pady=(10, 4))

        self.btn_escolher_pdf = ctk.CTkButton(
            frame_arquivos, text="Selecionar PDF...", width=125, command=self._escolher_e_copiar_pdf
        )
        self.btn_escolher_pdf.grid(row=0, column=2, padx=10, pady=(10, 4))

        self.lbl_info_paginas_pdf = ctk.CTkLabel(
            frame_arquivos,
            text="Total de páginas do PDF: 0",
            text_color="#90caf9",
            font=ctk.CTkFont(size=12, weight="bold"),
            anchor="w",
        )
        self.lbl_info_paginas_pdf.grid(row=1, column=0, columnspan=3, padx=10, pady=(0, 1), sticky="w")

        self.lbl_progresso_paginas = ctk.CTkLabel(
            frame_arquivos,
            text="Páginas processadas: Texto [ 0 / 0 ]  |  Imagens [ 0 / 0 ]",
            text_color="#80cbc4",
            font=ctk.CTkFont(size=12, weight="bold"),
            anchor="w",
        )
        self.lbl_progresso_paginas.grid(row=2, column=0, columnspan=3, padx=10, pady=(0, 2), sticky="w")

        info_pastas = (
            f"Originais: {self.config_ini['PASTAS']['pasta_original']}  |  "
            f"Traduzidas: {self.config_ini['PASTAS']['pasta_traduzida']}  |  "
            f"PDFs Prontos: {self.config_ini['PASTAS']['pasta_pdf_concluidos']}"
        )
        ctk.CTkLabel(
            frame_arquivos, text=info_pastas, text_color="#a0a0a0",
            font=ctk.CTkFont(size=11), anchor="w"
        ).grid(row=3, column=0, columnspan=3, padx=10, pady=(0, 8), sticky="w")

        frame_config = ctk.CTkFrame(self)
        frame_config.pack(fill="x", padx=20, pady=5)

        ctk.CTkLabel(frame_config, text="Páginas por lote:").grid(row=0, column=0, padx=(10, 5), pady=(10, 5), sticky="w")
        self.entry_lote = ctk.CTkEntry(frame_config, width=55)
        self.entry_lote.insert(0, self.config_ini["CONFIG"]["tamanho_lote"])
        self.entry_lote.grid(row=0, column=1, padx=5, pady=(10, 5), sticky="w")

        ctk.CTkLabel(frame_config, text="Pausa entre lotes (min):").grid(row=0, column=2, padx=(18, 5), pady=(10, 5), sticky="w")
        self.entry_pausa = ctk.CTkEntry(frame_config, width=55)
        self.entry_pausa.insert(0, self.config_ini["CONFIG"]["minutos_pausa"])
        self.entry_pausa.grid(row=0, column=3, padx=5, pady=(10, 5), sticky="w")

        ctk.CTkLabel(frame_config, text="Timeout geração (s):").grid(row=0, column=4, padx=(18, 5), pady=(10, 5), sticky="w")
        self.entry_timeout = ctk.CTkEntry(frame_config, width=65)
        self.entry_timeout.insert(0, self.config_ini["CONFIG"]["timeout_segundos"])
        self.entry_timeout.grid(row=0, column=5, padx=(5, 10), pady=(10, 5), sticky="w")

        ctk.CTkLabel(
            frame_config, text="Páginas (todas, ex: 5 ou 5-23):", font=ctk.CTkFont(weight="bold")
        ).grid(row=1, column=0, columnspan=2, padx=(10, 5), pady=(5, 5), sticky="w")

        self.entry_paginas = ctk.CTkEntry(frame_config, width=220)
        self.entry_paginas.insert(0, self.config_ini["CONFIG"]["paginas"])
        self.entry_paginas.grid(row=1, column=2, columnspan=2, padx=5, pady=(5, 5), sticky="w")

        ctk.CTkButton(
            frame_config,
            text="Todas",
            width=70,
            fg_color="#455a64",
            hover_color="#263238",
            command=self._definir_todas_paginas,
        ).grid(row=1, column=4, padx=5, pady=(5, 5), sticky="w")

        # Barra do Switch de Modo (Imagem vs. Texto .txt)
        frame_modo = ctk.CTkFrame(frame_config, fg_color="#23272d")
        frame_modo.grid(row=2, column=0, columnspan=6, padx=10, pady=(6, 4), sticky="ew")

        self.var_switch_texto = ctk.IntVar(value=1 if self.modo_atual == "texto" else 0)
        self.switch_modo = ctk.CTkSwitch(
            frame_modo,
            text="Modo Texto (.txt)",
            variable=self.var_switch_texto,
            onvalue=1,
            offvalue=0,
            progress_color="#00897b",
            font=ctk.CTkFont(weight="bold"),
            command=self._ao_alternar_modo_switch,
        )
        self.switch_modo.pack(side="left", padx=(12, 15), pady=7)

        self.var_switch_spread = ctk.IntVar(value=0)
        self.switch_spread = ctk.CTkSwitch(
            frame_modo,
            text="Página Dupla (Spread)",
            variable=self.var_switch_spread,
            onvalue=1,
            offvalue=0,
            progress_color="#1565c0",
            font=ctk.CTkFont(weight="bold"),
        )
        self.switch_spread.pack(side="right", padx=(10, 12), pady=7)

        texto_modo_inicial = (
            "📝 Modo Ativo: Extrair Texto (.txt Original + PT-BR)"
            if self.modo_atual == "texto"
            else "🖼️ Modo Ativo: Gerar Páginas Traduzidas (Imagem PNG)"
        )
        cor_modo_inicial = "#80cbc4" if self.modo_atual == "texto" else "#90caf9"

        self.lbl_modo_ativo = ctk.CTkLabel(
            frame_modo,
            text=texto_modo_inicial,
            text_color=cor_modo_inicial,
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.lbl_modo_ativo.pack(side="left", padx=5, pady=7)

        titulo_prompt_inicial = (
            "Prompt de Extração e Tradução em Texto (.txt):"
            if self.modo_atual == "texto"
            else "Prompt de Tradução Visual (Imagem):"
        )
        self.lbl_titulo_prompt = ctk.CTkLabel(frame_config, text=titulo_prompt_inicial)
        self.lbl_titulo_prompt.grid(row=3, column=0, columnspan=4, padx=10, pady=(4, 0), sticky="w")

        self.txt_prompt = ctk.CTkTextbox(frame_config, height=95, width=715)
        self.txt_prompt.insert(
            "1.0",
            self.prompt_texto_atual if self.modo_atual == "texto" else self.prompt_imagem_atual,
        )
        self.txt_prompt.grid(row=4, column=0, columnspan=6, padx=10, pady=(5, 10))

        ctk.CTkButton(
            frame_config,
            text="💾 Associar prompt",
            width=120,
            command=self._salvar_prompt_do_livro_atual,
        ).grid(row=3, column=4, padx=5, pady=(4, 0), sticky="e")
        ctk.CTkButton(
            frame_config,
            text="🔎 Buscar prompt",
            width=120,
            command=self._abrir_seletor_prompts,
        ).grid(row=3, column=5, padx=(5, 10), pady=(4, 0), sticky="e")

        frame_botoes = ctk.CTkFrame(self, fg_color="transparent")
        frame_botoes.pack(fill="x", padx=20, pady=8)

        self.btn_iniciar = ctk.CTkButton(
            frame_botoes, text="▶ Iniciar", width=105, fg_color="#2e7d32", hover_color="#1b5e20",
            font=ctk.CTkFont(weight="bold"), state="disabled", command=self.iniciar_thread
        )
        self.btn_iniciar.pack(side="left", padx=(0, 5))

        self.btn_confirmar_login = ctk.CTkButton(
            frame_botoes, text="✔ Já fiz Login", width=110, fg_color="#1565c0", hover_color="#0d47a1",
            state="disabled", command=self.confirmar_login
        )
        self.btn_confirmar_login.pack(side="left", padx=5)

        self.btn_livros_prontos = ctk.CTkButton(
            frame_botoes, text="📚 Traduzidos", width=115, fg_color="#455a64", hover_color="#263238",
            command=self._abrir_janela_traduzidos
        )
        self.btn_livros_prontos.pack(side="left", padx=5)

        self.btn_gerar_pdf_a4 = ctk.CTkButton(
            frame_botoes, text="📄 PDF A4", width=95, fg_color="#6a1b9a", hover_color="#4a148c",
            command=self._selecionar_pasta_e_gerar_pdf_a4
        )
        self.btn_gerar_pdf_a4.pack(side="left", padx=5)

        self.btn_reordenar_txt = ctk.CTkButton(
            frame_botoes, text="🔃 Reordenar TXT", width=125, fg_color="#00695c", hover_color="#004d40",
            command=self._selecionar_e_reordenar_txt
        )
        self.btn_reordenar_txt.pack(side="left", padx=5)

        self.btn_reprocessar_pdf = ctk.CTkButton(
            frame_botoes, text="🔄 Reprocessar PDF", width=130, fg_color="#00838f", hover_color="#006064",
            command=self._abrir_modal_reprocessar_pdf
        )
        self.btn_reprocessar_pdf.pack(side="left", padx=5)

        self.btn_parar = ctk.CTkButton(
            frame_botoes, text="⏹ Parar", width=85, fg_color="#c62828", hover_color="#8e0000",
            state="disabled", command=self.parar_execucao
        )
        self.btn_parar.pack(side="right")

        self.lbl_status = ctk.CTkLabel(self, text="Verificando pasta de PDF...", anchor="w")
        self.lbl_status.pack(fill="x", padx=22)

        self.barra_progresso = ctk.CTkProgressBar(self)
        self.barra_progresso.set(0)
        self.barra_progresso.pack(fill="x", padx=20, pady=(2, 8))

        self.console = ctk.CTkTextbox(self, height=200, font=ctk.CTkFont(family="Consolas", size=12))
        self.console.pack(fill="both", expand=True, padx=20, pady=(0, 15))
        self.console.configure(state="disabled")

    def _gravar_linha_arquivo_log(self, texto: str):
        """Anexa a linha com timestamp no arquivo tradutor_rpg_gui.log de forma thread-safe."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        linhas = texto.splitlines() or [""]
        bloco = "".join(f"[{timestamp}] {linha}\n" for linha in linhas)
        with (
            contextlib.suppress(OSError),
            self._lock_log,
            open(self.arquivo_log, "a", encoding="utf-8") as f,
        ):
            f.write(bloco)

    def log(self, mensagem):
        texto = str(mensagem)
        self._gravar_linha_arquivo_log(texto)

        def _append():
            self.console.configure(state="normal")
            self.console.insert("end", texto + "\n")
            self.console.see("end")
            self.console.configure(state="disabled")
        self.after(0, _append)

    def atualizar_status(self, texto, progresso=None):
        def _update():
            self.lbl_status.configure(text=texto)
            if progresso is not None:
                self.barra_progresso.set(progresso)
        self.after(0, _update)

    def confirmar_login(self):
        self.btn_confirmar_login.configure(state="disabled")
        self.evento_login.set()

    def parar_execucao(self):
        self.rodando = False
        self.evento_login.set()
        self.log("[AVISO] Solicitada parada após concluir a ação atual...")
        self.btn_parar.configure(state="disabled")

    def iniciar_thread(self):
        if self.rodando:
            return

        nome_selecionado = self.var_nome_pdf.get()
        pdf_alvo = self.pasta_pdf / nome_selecionado

        if not pdf_alvo.exists():
            self._verificar_pdf_na_pasta()
            return

        self._atualizar_contagem_paginas_pdf(nome_selecionado)
        try:
            paginas_alvo = self._interpretar_selecao_paginas(
                self.entry_paginas.get(), self.total_paginas_pdf_atual
            )
        except ValueError as e:
            self.log(f"[ERRO DE SELEÇÃO] {e}")
            self.atualizar_status(f"Erro: {e}")
            return

        self._salvar_ini()
        modo_execucao = self.modo_atual
        prompt_execucao = self.prompt_texto_atual if modo_execucao == "texto" else self.prompt_imagem_atual

        self.rodando = True
        self.evento_login.clear()
        self.btn_iniciar.configure(state="disabled")
        self.btn_escolher_pdf.configure(state="disabled")
        self.dropdown_pdf.configure(state="disabled")
        self.switch_modo.configure(state="disabled")
        self.btn_parar.configure(state="normal")

        thread = threading.Thread(
            target=self.executar_fluxo,
            args=(pdf_alvo, paginas_alvo, modo_execucao, prompt_execucao),
            daemon=True,
        )
        thread.start()

    def _finalizar_ui(self):
        def _reset():
            self.rodando = False
            self.btn_escolher_pdf.configure(state="normal")
            self.dropdown_pdf.configure(state="normal")
            self.switch_modo.configure(state="normal")
            self.btn_confirmar_login.configure(state="disabled")
            self.btn_parar.configure(state="disabled")
            self._verificar_pdf_na_pasta()
        self.after(0, _reset)


if __name__ == "__main__":
    app = TradutorRPGGui()
    app.mainloop()
