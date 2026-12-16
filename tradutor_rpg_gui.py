# cSpell:disable
import configparser
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

try:
    import winsound
except ImportError:
    winsound = None

# Garante que o .exe encontre os navegadores instalados no Windows em vez de procurar na pasta temporária _MEI
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path.home() / "AppData" / "Local" / "ms-playwright")

import customtkinter as ctk
import pymupdf as fitz  # PyMuPDF
from playwright.sync_api import sync_playwright

# Configuração visual do CustomTkinter
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# Determina o diretório base onde o .exe ou o .py está rodando
if getattr(sys, "frozen", False):
    DIRETORIO_BASE = Path(sys.executable).resolve().parent
else:
    DIRETORIO_BASE = Path(__file__).resolve().parent

ARQUIVO_INI = DIRETORIO_BASE / "tradutor_rpg_gui.ini"

PROMPT_IMAGEM_PADRAO = (
    "Gere uma nova imagem editando esta página anexada: traduza todos os textos em inglês "
    "para o português do Brasil, mantendo exatamente o mesmo layout, arte de fundo, texturas, "
    "fontes, cores, silhuetas e números de página. Não responda com texto, apenas gere a imagem traduzida."
)

PROMPT_TEXTO_PADRAO = (
    "Extraia todo o texto desta página anexada na língua original e traduza-o fielmente para o português do Brasil, "
    "preservando a estrutura de títulos, tabelas e parágrafos. Não gere imagens. "
    "Responda EXATAMENTE no formato abaixo usando os delimitadores:\n\n"
    "=== ORIGINAL ===\n"
    "[cole aqui o texto extraído na língua original]\n"
    "=== FIM_ORIGINAL ===\n\n"
    "=== TRADUCAO ===\n"
    "[cole aqui o texto traduzido para o português do Brasil]\n"
    "=== FIM_TRADUCAO ==="
)


class JanelaLivrosTraduzidos(ctk.CTkToplevel):
    """Janela secundária que lista as obras já concluídas, contagem de páginas e botão para abrir no Explorer."""

    def __init__(self, parent, pasta_saida: Path):
        super().__init__(parent)
        self.title("Livros Já Traduzidos")
        self.geometry("640x430")
        self.resizable(False, False)
        self.pasta_saida = pasta_saida

        self.transient(parent)
        self.grab_set()

        self._construir_lista()

    def _abrir_no_explorador(self, caminho: Path):
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(caminho))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(caminho)])
            else:
                subprocess.Popen(["xdg-open", str(caminho)])
        except Exception as e:
            print(f"Erro ao abrir pasta: {e}")

    def _construir_lista(self):
        cabecalho = ctk.CTkFrame(self, fg_color="transparent")
        cabecalho.pack(fill="x", padx=20, pady=(15, 5))

        ctk.CTkLabel(
            cabecalho,
            text="Obras Concluídas (./obra_traduzida)",
            font=ctk.CTkFont(size=15, weight="bold"),
            anchor="w",
        ).pack(side="left")

        ctk.CTkButton(
            cabecalho,
            text="Abrir Pasta Raiz",
            width=120,
            fg_color="#455a64",
            hover_color="#263238",
            command=lambda: self._abrir_no_explorador(self.pasta_saida),
        ).pack(side="right")

        scroll_frame = ctk.CTkScrollableFrame(self, width=580, height=310)
        scroll_frame.pack(fill="both", expand=True, padx=20, pady=(5, 15))

        pastas_obras = sorted([p for p in self.pasta_saida.iterdir() if p.is_dir()])
        extensoes_img = {".png", ".jpg", ".jpeg", ".webp"}

        if not pastas_obras:
            ctk.CTkLabel(
                scroll_frame,
                text="Nenhuma obra concluída encontrada ainda.",
                text_color="#a0a0a0",
                font=ctk.CTkFont(size=13),
            ).pack(pady=40)
            return

        for pasta in pastas_obras:
            qtd_imagens = sum(1 for f in pasta.iterdir() if f.is_file() and f.suffix.lower() in extensoes_img)
            tem_txts = any(f.suffix.lower() == ".txt" for f in pasta.iterdir() if f.is_file())
            subtitulo = f"{qtd_imagens} página(s) / imagem(ns) traduzida(s)" + (" + arquivos .txt" if tem_txts else "")

            card = ctk.CTkFrame(scroll_frame)
            card.pack(fill="x", padx=5, pady=5)

            info_frame = ctk.CTkFrame(card, fg_color="transparent")
            info_frame.pack(side="left", fill="x", expand=True, padx=12, pady=8)

            ctk.CTkLabel(
                info_frame,
                text=pasta.name,
                font=ctk.CTkFont(size=13, weight="bold"),
                anchor="w",
            ).pack(fill="x")

            ctk.CTkLabel(
                info_frame,
                text=subtitulo,
                text_color="#90caf9",
                font=ctk.CTkFont(size=11),
                anchor="w",
            ).pack(fill="x")

            ctk.CTkButton(
                card,
                text="📂 Abrir Pasta",
                width=115,
                fg_color="#1565c0",
                hover_color="#0d47a1",
                command=lambda p=pasta: self._abrir_no_explorador(p),
            ).pack(side="right", padx=12, pady=8)


class TradutorRPGGui(ctk.CTk):
    def __init__(self, diretorio_base: Path | None = None):
        super().__init__()

        self.diretorio_base = diretorio_base or DIRETORIO_BASE
        self.arquivo_ini = self.diretorio_base / "tradutor_rpg_gui.ini"
        self.arquivo_log = self.diretorio_base / "tradutor_rpg_gui.log"
        self._lock_log = threading.Lock()

        self.title("Tradutor Visual de RPG - Gemini Automator")
        self.geometry("780x755")
        self.resizable(False, False)

        self.config_ini = self._carregar_ou_criar_ini()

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
        except Exception:
            self.after(0, self.bell)

    def _carregar_ou_criar_ini(self) -> configparser.ConfigParser:
        config = configparser.ConfigParser()
        if self.arquivo_ini.exists():
            config.read(self.arquivo_ini, encoding="utf-8")

        alterado = self._aplicar_defaults_ini(config, "PASTAS", {
            "pasta_pdf": "./livro_pdf",
            "pasta_pdf_concluidos": "./livros_traduzidos_pdf",
            "pasta_original": "./obra_original",
            "pasta_traduzida": "./obra_traduzida",
        })

        # Migra chave antiga 'prompt' para 'prompt_imagem' caso exista no .ini anterior
        prompt_legado = config["CONFIG"].get("prompt", PROMPT_IMAGEM_PADRAO) if "CONFIG" in config else PROMPT_IMAGEM_PADRAO

        alterado |= self._aplicar_defaults_ini(config, "CONFIG", {
            "tamanho_lote": "12",
            "minutos_pausa": "10",
            "timeout_segundos": "240",
            "paginas": "todas",
            "modo_operacao": "imagem",
            "prompt_imagem": prompt_legado,
            "prompt_texto": PROMPT_TEXTO_PADRAO,
        })

        if alterado or not self.arquivo_ini.exists():
            with open(self.arquivo_ini, "w", encoding="utf-8") as f:
                config.write(f)

        return config

    def _aplicar_defaults_ini(self, config: configparser.ConfigParser, secao: str, defaults: dict) -> bool:
        alterado = False
        if secao not in config:
            config[secao] = {}
            alterado = True
        for chave, valor in defaults.items():
            if chave not in config[secao]:
                config[secao][chave] = valor
                alterado = True
        return alterado

    def _sincronizar_prompt_em_memoria(self):
        """Salva na memória o conteúdo atual da caixa de texto antes de alternar ou gravar o .ini."""
        texto_caixa = self.txt_prompt.get("1.0", "end").strip()
        if self.modo_atual == "texto":
            self.prompt_texto_atual = texto_caixa
        else:
            self.prompt_imagem_atual = texto_caixa

    def _salvar_ini(self):
        self._sincronizar_prompt_em_memoria()
        self.config_ini["CONFIG"]["tamanho_lote"] = self.entry_lote.get().strip() or "12"
        self.config_ini["CONFIG"]["minutos_pausa"] = self.entry_pausa.get().strip() or "10"
        self.config_ini["CONFIG"]["timeout_segundos"] = self.entry_timeout.get().strip() or "240"
        self.config_ini["CONFIG"]["paginas"] = self.entry_paginas.get().strip() or "todas"
        self.config_ini["CONFIG"]["modo_operacao"] = self.modo_atual
        self.config_ini["CONFIG"]["prompt_imagem"] = self.prompt_imagem_atual
        self.config_ini["CONFIG"]["prompt_texto"] = self.prompt_texto_atual
        with open(self.arquivo_ini, "w", encoding="utf-8") as f:
            self.config_ini.write(f)

    def _ao_alternar_modo_switch(self):
        """Alterna entre Modo Imagem (PNG) e Modo Texto (.txt Original + PT-BR) trocando o prompt exibido."""
        self._sincronizar_prompt_em_memoria()

        if self.var_switch_texto.get() == 1:
            self.modo_atual = "texto"
            self.lbl_modo_ativo.configure(
                text="📝 Modo Ativo: Extrair Texto (.txt Original + PT-BR)",
                text_color="#80cbc4",
            )
            self.lbl_titulo_prompt.configure(text="Prompt de Extração e Tradução em Texto (.txt):")
            prompt_exibir = self.prompt_texto_atual
        else:
            self.modo_atual = "imagem"
            self.lbl_modo_ativo.configure(
                text="🖼️ Modo Ativo: Gerar Páginas Traduzidas (Imagem PNG)",
                text_color="#90caf9",
            )
            self.lbl_titulo_prompt.configure(text="Prompt de Tradução Visual (Imagem):")
            prompt_exibir = self.prompt_imagem_atual

        self.txt_prompt.delete("1.0", "end")
        self.txt_prompt.insert("1.0", prompt_exibir)
        self._salvar_ini()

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
        self.lbl_titulo_prompt.grid(row=3, column=0, columnspan=6, padx=10, pady=(4, 0), sticky="w")

        self.txt_prompt = ctk.CTkTextbox(frame_config, height=95, width=715)
        self.txt_prompt.insert(
            "1.0",
            self.prompt_texto_atual if self.modo_atual == "texto" else self.prompt_imagem_atual,
        )
        self.txt_prompt.grid(row=4, column=0, columnspan=6, padx=10, pady=(5, 10))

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

    def _chave_ordenacao_natural(self, caminho: Path):
        """Ordena nomes com números de forma natural (ex.: pagina-2 antes de pagina-10)."""
        return [int(parte) if parte.isdigit() else parte.lower() for parte in re.split(r"(\d+)", caminho.name)]

    def _selecionar_pasta_e_gerar_pdf_a4(self):
        """Abre modal para escolher a pasta com imagens e inicia a montagem do PDF A4 em thread separada."""
        pasta_escolhida = filedialog.askdirectory(
            title="Selecione a pasta contendo as imagens para gerar o PDF A4",
            initialdir=str(self.pasta_saida),
        )
        if not pasta_escolhida:
            return

        pasta_alvo = Path(pasta_escolhida)
        extensoes_validas = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
        imagens = sorted(
            [arq for arq in pasta_alvo.iterdir() if arq.is_file() and arq.suffix.lower() in extensoes_validas],
            key=self._chave_ordenacao_natural,
        )

        if not imagens:
            messagebox.showwarning(
                "Nenhuma imagem encontrada",
                f"A pasta '{pasta_alvo.name}' não possui arquivos de imagem (.png, .jpg, .webp).",
            )
            self.log(f"[AVISO] Nenhuma imagem encontrada em '{pasta_alvo}'.")
            return

        nome_limpo = re.sub(r"\s*\(traduzido\)\s*$", "", pasta_alvo.name, flags=re.IGNORECASE).strip() or pasta_alvo.name
        destino_pdf = pasta_alvo / f"{nome_limpo}_A4.pdf"

        self.btn_gerar_pdf_a4.configure(state="disabled")
        threading.Thread(
            target=self._executar_geracao_pdf_a4,
            args=(imagens, destino_pdf),
            daemon=True,
        ).start()

    def _executar_geracao_pdf_a4(self, imagens: list[Path], destino_pdf: Path):
        """Redimensiona cada imagem para o tamanho exato A4 (200 DPI: 1654x2339 px) antes de montar o PDF."""
        sucesso = False
        try:
            total = len(imagens)
            self.log(f"\n[PDF A4] Ajustando {total} imagem(ns) para A4 e gerando '{destino_pdf.name}'...")
            self.atualizar_status(f"Gerando PDF A4: 0/{total}...", 0)

            largura_a4, altura_a4 = fitz.paper_size("a4")  # 595 x 842 pontos
            retangulo_a4 = fitz.Rect(0, 0, largura_a4, altura_a4)
            largura_px, altura_px = 1654, 2339  # A4 exato em 200 DPI
            doc_saida = fitz.open()

            for idx, img_path in enumerate(imagens, start=1):
                pix_origem = fitz.Pixmap(str(img_path))
                if pix_origem.alpha:
                    pix_origem = fitz.Pixmap(fitz.csRGB, pix_origem)

                pix_a4 = fitz.Pixmap(pix_origem, largura_px, altura_px)
                pagina = doc_saida.new_page(width=largura_a4, height=altura_a4)
                pagina.insert_image(retangulo_a4, pixmap=pix_a4)

                pix_a4 = None
                pix_origem = None
                self.atualizar_status(f"Montando PDF A4: página {idx}/{total}...", idx / total)

            doc_saida.save(str(destino_pdf), garbage=4, deflate=True)
            doc_saida.close()

            sucesso = True
            self.log(f"[PDF A4] Concluído! Arquivo salvo em:\n  -> {destino_pdf}")
            self.atualizar_status(f"PDF A4 gerado com sucesso ({total} páginas)!", 1.0)
            self.after(
                0,
                lambda: messagebox.showinfo(
                    "PDF A4 Gerado",
                    f"PDF criado com sucesso ({total} páginas A4 sem bordas):\n\n{destino_pdf}",
                ),
            )
        except Exception as e:
            self.log(f"[ERRO PDF A4] Falha ao gerar o PDF: {e}")
            self.atualizar_status("Erro ao gerar PDF A4.")
            self.after(0, lambda err=e: messagebox.showerror("Erro ao gerar PDF A4", str(err)))
        finally:
            self._tocar_alerta_sonoro(tipo="sucesso" if sucesso else "alerta")
            self.after(0, lambda: self.btn_gerar_pdf_a4.configure(state="normal"))

    def _extrair_numero_pagina_bloco(self, nome_pagina: str) -> tuple[int, str]:
        """Extrai o número da página de 'ARQUIVO-pagina-021.jpg' para ordenação numérica."""
        match = re.search(r"-pagina-(\d+)", nome_pagina, re.IGNORECASE)
        if match:
            return (int(match.group(1)), nome_pagina.lower())
        numeros = re.findall(r"\d+", nome_pagina)
        return (int(numeros[-1]) if numeros else 999999, nome_pagina.lower())

    def _parsear_blocos_txt(self, arquivo_txt: Path) -> tuple[dict[str, tuple[tuple[int, str], str]], int]:
        """Lê um arquivo .txt extraído e retorna (dict_blocos_unicos, total_matches)."""
        conteudo = arquivo_txt.read_text(encoding="utf-8")
        padrao_bloco = re.compile(
            r"(={20,}\s*\r?\nPÁGINA:\s*(.+?)\s*\r?\n={20,}\s*\r?\n)(.*?)(?=\r?\n={20,}\s*\r?\nPÁGINA:|\Z)",
            re.DOTALL,
        )
        matches = list(padrao_bloco.finditer(conteudo))
        blocos_unicos: dict[str, tuple[tuple[int, str], str]] = {}

        for m in matches:
            nome_pag = m.group(2).strip()
            corpo = m.group(3).strip()
            cabecalho_limpo = f"{'=' * 50}\nPÁGINA: {nome_pag}\n{'=' * 50}\n"
            chave_ordem = self._extrair_numero_pagina_bloco(nome_pag)
            blocos_unicos[nome_pag] = (chave_ordem, f"{cabecalho_limpo}{corpo}\n")

        return blocos_unicos, len(matches)

    def _salvar_blocos_ordenados_txt(self, arquivo_txt: Path, blocos_unicos: dict[str, tuple[tuple[int, str], str]]):
        """Cria backup .bak.txt e grava os blocos ordenados numericamente no arquivo."""
        blocos_ordenados = sorted(blocos_unicos.values(), key=lambda item: item[0])
        backup_path = arquivo_txt.with_suffix(".bak.txt")
        shutil.copy2(arquivo_txt, backup_path)
        texto_final = "\n" + "\n".join(bloco for _, bloco in blocos_ordenados)
        arquivo_txt.write_text(texto_final, encoding="utf-8")
        return len(blocos_ordenados), backup_path

    def _selecionar_e_reordenar_txt(self):
        """Reordena numericamente o .txt selecionado e sincroniza/reordena automaticamente o par (-org / -ptbr)."""
        caminho_txt = filedialog.askopenfilename(
            title="Selecione o arquivo .txt (-ptbr.txt ou -org.txt) para reordenar",
            initialdir=str(self.pasta_saida),
            filetypes=[("Arquivos de Texto", "*.txt")],
        )
        if not caminho_txt:
            return

        arquivo_txt = Path(caminho_txt)
        try:
            blocos_alvo, total_matches = self._parsear_blocos_txt(arquivo_txt)
            if not blocos_alvo:
                messagebox.showwarning(
                    "Formato não reconhecido",
                    f"Nenhum bloco no padrão 'PÁGINA: ...' foi encontrado em '{arquivo_txt.name}'.",
                )
                return

            sincronizadas_ptbr = 0
            # Verifica se existe o par correspondente (-org.txt / -ptbr.txt) na mesma pasta
            par_org: Path | None = None
            par_ptbr: Path | None = None

            if arquivo_txt.name.endswith("-ptbr.txt"):
                par_ptbr = arquivo_txt
                candidato_org = arquivo_txt.with_name(arquivo_txt.name[:-9] + "-org.txt")
                if candidato_org.exists():
                    par_org = candidato_org
            elif arquivo_txt.name.endswith("-org.txt"):
                par_org = arquivo_txt
                candidato_ptbr = arquivo_txt.with_name(arquivo_txt.name[:-8] + "-ptbr.txt")
                if candidato_ptbr.exists():
                    par_ptbr = candidato_ptbr

            if par_org and par_ptbr:
                blocos_org = blocos_alvo if par_org == arquivo_txt else self._parsear_blocos_txt(par_org)[0]
                blocos_ptbr = blocos_alvo if par_ptbr == arquivo_txt else self._parsear_blocos_txt(par_ptbr)[0]

                # Sincroniza páginas de arte/sem texto que existam no -org.txt mas faltaram no -ptbr.txt
                for nome_pag, (chave_ordem, _) in blocos_org.items():
                    if nome_pag not in blocos_ptbr:
                        cabecalho_limpo = f"{'=' * 50}\nPÁGINA: {nome_pag}\n{'=' * 50}\n"
                        blocos_ptbr[nome_pag] = (
                            chave_ordem,
                            f"{cabecalho_limpo}[Página ilustrativa / sem texto para tradução]\n",
                        )
                        sincronizadas_ptbr += 1

                qtd_org, _ = self._salvar_blocos_ordenados_txt(par_org, blocos_org)
                qtd_ptbr, backup_path = self._salvar_blocos_ordenados_txt(par_ptbr, blocos_ptbr)
                total_pags = qtd_ptbr
                duplicadas_removidas = total_matches - len(blocos_alvo)

                self.log(
                    f"\n[REORDENAR TXT] Par sincronizado e reordenado: '{par_org.name}' ({qtd_org} págs) "
                    f"e '{par_ptbr.name}' ({qtd_ptbr} págs)."
                )
                if sincronizadas_ptbr > 0:
                    self.log(f"  -> {sincronizadas_ptbr} página(s) ilustrativa(s) sincronizada(s) no '{par_ptbr.name}'.")
                self.log(f"  -> Backups salvos com sufixo .bak.txt")
            else:
                total_pags, backup_path = self._salvar_blocos_ordenados_txt(arquivo_txt, blocos_alvo)
                duplicadas_removidas = total_matches - total_pags
                self.log(f"\n[REORDENAR TXT] '{arquivo_txt.name}' reordenado com sucesso: {total_pags} página(s).")
                self.log(f"  -> Backup salvo em: {backup_path.name}")

            self._atualizar_contadores_progresso()
            msg_dup = f"\nDuplicatas removidas: {duplicadas_removidas}" if duplicadas_removidas > 0 else ""
            msg_sync = (
                f"\nPáginas sem texto sincronizadas no -ptbr.txt: {sincronizadas_ptbr}"
                if sincronizadas_ptbr > 0
                else ""
            )

            self.atualizar_status(f"TXT reordenado: {total_pags} páginas em ordem crescente.")
            self._tocar_alerta_sonoro(tipo="sucesso")
            messagebox.showinfo(
                "TXT Reordenado",
                f"Reordenação concluída com sucesso!\n\n"
                f"Total de páginas ordenadas: {total_pags}{msg_dup}{msg_sync}\n"
                f"Backup anterior salvo como: {backup_path.name}",
            )
        except Exception as e:
            self.log(f"[ERRO REORDENAR TXT] Falha ao reordenar '{arquivo_txt.name}': {e}")
            self._tocar_alerta_sonoro(tipo="alerta")
            messagebox.showerror("Erro ao reordenar TXT", str(e))

    def _definir_todas_paginas(self):
        self.entry_paginas.delete(0, "end")
        self.entry_paginas.insert(0, "todas")

    def _contar_paginas_processadas_texto(self, nome_base: str) -> int:
        """Conta quantas páginas únicas já constam no -ptbr.txt (na pasta saída ou subpasta arquivada)."""
        paginas_unicas: set[str] = set()
        candidatos = [
            self.pasta_saida / f"{nome_base}-ptbr.txt",
            self.pasta_saida / f"{nome_base} (traduzido)" / f"{nome_base}-ptbr.txt",
        ]
        for txt_ptbr in candidatos:
            if txt_ptbr.exists():
                try:
                    conteudo = txt_ptbr.read_text(encoding="utf-8")
                    paginas_unicas.update(re.findall(r"^PÁGINA:\s*(.+)$", conteudo, flags=re.MULTILINE))
                except Exception:
                    pass
        return len(paginas_unicas)

    def _contar_paginas_processadas_imagem(self, nome_base: str) -> int:
        """Conta quantas imagens traduzidas (_pt.*) já existem na pasta saída ou na subpasta arquivada."""
        imagens_unicas: set[str] = set()
        extensoes = {".png", ".jpg", ".jpeg", ".webp"}
        pastas = [
            self.pasta_saida,
            self.pasta_saida / f"{nome_base} (traduzido)",
        ]
        for pasta in pastas:
            if pasta.exists():
                for arq in pasta.glob(f"{nome_base}-pagina-*_pt.*"):
                    if arq.is_file() and arq.suffix.lower() in extensoes:
                        imagens_unicas.add(arq.stem)
        return len(imagens_unicas)

    def _atualizar_contadores_progresso(self, nome_base: str | None = None, total_paginas: int | None = None):
        """Atualiza o label 'Páginas processadas: Texto [ X / N ] | Imagens [ Y / N ]' na interface."""
        if not hasattr(self, "lbl_progresso_paginas"):
            return

        if nome_base is None:
            nome_pdf = self.var_nome_pdf.get() if hasattr(self, "var_nome_pdf") else ""
            if nome_pdf and nome_pdf.lower().endswith(".pdf"):
                nome_base = Path(nome_pdf).stem
            elif self.pdfs_disponiveis:
                nome_base = self.pdfs_disponiveis[0].stem
            else:
                self.after(
                    0,
                    lambda: self.lbl_progresso_paginas.configure(
                        text="Páginas processadas: Texto [ 0 / 0 ]  |  Imagens [ 0 / 0 ]"
                    ),
                )
                return

        if total_paginas is None:
            total_paginas = self.total_paginas_pdf_atual

        qtd_texto = self._contar_paginas_processadas_texto(nome_base)
        qtd_imagem = self._contar_paginas_processadas_imagem(nome_base)

        texto_label = (
            f"Páginas processadas: Texto [ {qtd_texto} / {total_paginas} ]  |  "
            f"Imagens [ {qtd_imagem} / {total_paginas} ]"
        )
        self.after(0, lambda t=texto_label: self.lbl_progresso_paginas.configure(text=t))

    def _atualizar_contagem_paginas_pdf(self, nome_pdf: str):
        pdf_path = self.pasta_pdf / nome_pdf
        if not nome_pdf or not pdf_path.exists():
            self.total_paginas_pdf_atual = 0
            self.lbl_info_paginas_pdf.configure(text="Total de páginas do PDF: 0")
            self._atualizar_contadores_progresso("", 0)
            return

        try:
            with fitz.open(pdf_path) as doc:
                self.total_paginas_pdf_atual = len(doc)
            self.lbl_info_paginas_pdf.configure(
                text=f"Total de páginas do PDF: {self.total_paginas_pdf_atual} (páginas 1 a {self.total_paginas_pdf_atual})"
            )
            self._atualizar_contadores_progresso(pdf_path.stem, self.total_paginas_pdf_atual)
        except Exception as e:
            self.total_paginas_pdf_atual = 0
            self.lbl_info_paginas_pdf.configure(text=f"Erro ao ler páginas do PDF: {e}")
            self._atualizar_contadores_progresso(pdf_path.stem, 0)

    def _ao_selecionar_pdf_dropdown(self, nome_selecionado: str):
        self._atualizar_contagem_paginas_pdf(nome_selecionado)

    def _interpretar_selecao_paginas(self, texto_selecao: str, total_paginas: int) -> list[int]:
        """Converte 'todas', '5' ou '5-23' (inclusive combinações como '1, 5-23') em índices 1-based ordenados."""
        limpo = texto_selecao.strip().lower()
        if not limpo or limpo in ("todas", "all", "*"):
            return list(range(1, total_paginas + 1))

        selecionadas: set[int] = set()
        for parte in limpo.split(","):
            token = parte.strip()
            if not token:
                continue
            self._adicionar_token_pagina(token, total_paginas, selecionadas)

        if not selecionadas:
            raise ValueError("Nenhuma página válida informada no filtro.")

        return sorted(selecionadas)

    def _adicionar_token_pagina(self, token: str, total_paginas: int, destino: set[int]):
        if "-" in token:
            partes = token.split("-", maxsplit=1)
            if len(partes) != 2 or not partes[0].strip().isdigit() or not partes[1].strip().isdigit():
                raise ValueError(f"Intervalo inválido: '{token}'. Use o formato ex: 5-23.")
            inicio = int(partes[0].strip())
            fim = int(partes[1].strip())
            if inicio < 1 or fim > total_paginas or inicio > fim:
                raise ValueError(f"Intervalo '{token}' fora dos limites do PDF (1 a {total_paginas}).")
            destino.update(range(inicio, fim + 1))
            return

        if not token.isdigit():
            raise ValueError(f"Valor de página inválido: '{token}'. Use 'todas', um número (5) ou intervalo (5-23).")

        num = int(token)
        if num < 1 or num > total_paginas:
            raise ValueError(f"Página {num} fora dos limites do PDF (1 a {total_paginas}).")
        destino.add(num)

    def _abrir_janela_traduzidos(self):
        JanelaLivrosTraduzidos(self, self.pasta_saida)

    def _verificar_pdf_na_pasta(self):
        self.pdfs_disponiveis = sorted(self.pasta_pdf.glob("*.pdf"))
        qtd = len(self.pdfs_disponiveis)

        if qtd == 0:
            self.dropdown_pdf.grid_remove()
            self.entry_pdf.grid(row=0, column=1, padx=5, pady=(10, 4))
            self.var_nome_pdf.set("Nenhum PDF encontrado na pasta")
            self.btn_iniciar.configure(state="disabled")
            self.lbl_status.configure(text="Selecione um arquivo PDF para habilitar o início.")
            self._atualizar_contagem_paginas_pdf("")
            self.log(f"Pasta '{self.pasta_pdf.name}' está vazia. Clique em 'Selecionar PDF...' para importar um arquivo.")
        elif qtd == 1:
            self.dropdown_pdf.grid_remove()
            self.entry_pdf.grid(row=0, column=1, padx=5, pady=(10, 4))
            nome_unico = self.pdfs_disponiveis[0].name
            self.var_nome_pdf.set(nome_unico)
            self._atualizar_contagem_paginas_pdf(nome_unico)
            self.btn_iniciar.configure(state="normal")
            self.lbl_status.configure(text=f"Pronto para iniciar ({self.total_paginas_pdf_atual} páginas detectadas).")
            self.log(f"PDF detectado em '{self.pasta_pdf.name}': {nome_unico} ({self.total_paginas_pdf_atual} páginas)")
        else:
            self.entry_pdf.grid_remove()
            nomes = [p.name for p in self.pdfs_disponiveis]
            self.dropdown_pdf.configure(values=nomes)
            if self.var_nome_pdf.get() not in nomes:
                self.var_nome_pdf.set(nomes[0])
            self.dropdown_pdf.grid(row=0, column=1, padx=5, pady=(10, 4))
            self._atualizar_contagem_paginas_pdf(self.var_nome_pdf.get())
            self.btn_iniciar.configure(state="normal")
            self.lbl_status.configure(text=f"{qtd} PDFs encontrados. Escolha 1 no menu acima para iniciar.")
            self.log(f"{qtd} PDFs encontrados em '{self.pasta_pdf.name}'. Selecione qual deseja processar no dropdown.")

    def _escolher_e_copiar_pdf(self):
        caminho_origem = filedialog.askopenfilename(
            title="Selecione o arquivo PDF do livro",
            filetypes=[("Arquivos PDF", "*.pdf")]
        )
        if not caminho_origem:
            return

        origem = Path(caminho_origem)
        destino = self.pasta_pdf / origem.name

        try:
            if origem.resolve() != destino.resolve():
                shutil.copy2(origem, destino)
                self.log(f"Arquivo '{origem.name}' copiado para '{self.pasta_pdf.name}'.")
            self._verificar_pdf_na_pasta()
            self.var_nome_pdf.set(origem.name)
            self._atualizar_contagem_paginas_pdf(origem.name)
        except Exception as e:
            self.log(f"[ERRO] Não foi possível copiar o PDF: {e}")

    def _gravar_linha_arquivo_log(self, texto: str):
        """Anexa a linha com timestamp no arquivo tradutor_rpg_gui.log de forma thread-safe."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        linhas = texto.splitlines() or [""]
        bloco = "".join(f"[{timestamp}] {linha}\n" for linha in linhas)
        try:
            with self._lock_log:
                with open(self.arquivo_log, "a", encoding="utf-8") as f:
                    f.write(bloco)
        except Exception:
            pass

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

    def _extrair_paginas_do_pdf(self, pdf_path: Path) -> list[Path]:
        self.log(f"\nConvertendo PDF: {pdf_path.name}...")
        doc = fitz.open(pdf_path)
        total = len(doc)
        digitos = max(3, len(str(total)))
        novas = 0
        paginas_do_livro = []

        for i, page in enumerate(doc, start=1):
            if not self.rodando:
                break
            nome_img = f"{pdf_path.stem}-pagina-{i:0{digitos}d}.jpg"
            destino_img = self.pasta_entrada / nome_img
            paginas_do_livro.append(destino_img)

            if not destino_img.exists():
                pix = page.get_pixmap(dpi=200)
                pix.save(str(destino_img), output="jpeg", jpg_quality=95)
                novas += 1
                self.atualizar_status(f"Extraindo PDF: página {i}/{total}", i / total)

        doc.close()
        self.log(f"  -> {novas} novas páginas extraídas (Total do livro: {total}).")
        return paginas_do_livro

    def _pagina_ja_processada(
        self, pdf_path: Path, arquivo: Path, pasta_arquivada: Path, modo: str = "imagem"
    ) -> bool:
        """Verifica se a página já foi concluída no modo atual ('imagem' -> _pt.png; 'texto' -> -ptbr.txt)."""
        if modo == "texto":
            marcador = f"PÁGINA: {arquivo.name}"
            for caminho_txt in (
                self.pasta_saida / f"{pdf_path.stem}-ptbr.txt",
                pasta_arquivada / f"{pdf_path.stem}-ptbr.txt",
            ):
                if caminho_txt.exists() and marcador in caminho_txt.read_text(encoding="utf-8"):
                    return True
            return False

        if (self.pasta_saida / f"{arquivo.stem}_pt.png").exists():
            return True
        return bool((pasta_arquivada / f"{arquivo.stem}_pt.png").exists())

    def _arquivar_obra_concluida(self, pdf_path: Path, paginas_originais: list[Path]):
        """Move imagens traduzidas e arquivos .txt para '<Nome do Livro> (traduzido)' e o PDF para 'livros_traduzidos_pdf'."""
        nome_pasta_livro = f"{pdf_path.stem} (traduzido)"
        pasta_destino_imagens = self.pasta_saida / nome_pasta_livro
        pasta_destino_imagens.mkdir(parents=True, exist_ok=True)

        movidas = 0
        for img_orig in paginas_originais:
            for ext in [".png", ".jpg", ".jpeg"]:
                img_traduzida = self.pasta_saida / f"{img_orig.stem}_pt{ext}"
                if img_traduzida.exists():
                    shutil.move(str(img_traduzida), str(pasta_destino_imagens / img_traduzida.name))
                    movidas += 1

        for sufixo_txt in ["-org.txt", "-ptbr.txt"]:
            arquivo_txt = self.pasta_saida / f"{pdf_path.stem}{sufixo_txt}"
            if arquivo_txt.exists():
                shutil.move(str(arquivo_txt), str(pasta_destino_imagens / arquivo_txt.name))

        self.log(f"  -> {movidas} páginas e arquivos da obra movidos para '{pasta_destino_imagens.name}'.")

        self.pasta_pdf_concluidos.mkdir(parents=True, exist_ok=True)
        destino_pdf = self.pasta_pdf_concluidos / pdf_path.name
        if destino_pdf.exists():
            destino_pdf.unlink()
        shutil.move(str(pdf_path), str(destino_pdf))
        self.log(f"  -> PDF '{pdf_path.name}' movido para '{self.pasta_pdf_concluidos.name}'.")

    def _imagem_em_branco(self, caminho_img: Path, limiar_branco: float = 0.992) -> bool:
        """Verifica rapidamente via PyMuPDF se a página é uma folha em branco (mais de 99,2% pixels claros)."""
        try:
            pix = fitz.Pixmap(str(caminho_img))
            if pix.alpha:
                pix = fitz.Pixmap(fitz.csRGB, pix)
            mini = fitz.Pixmap(fitz.csGRAY, fitz.Pixmap(pix, 100, 140))
            amostras = mini.samples
            pixels_brancos = sum(1 for b in amostras if b >= 245)
            proporcao = pixels_brancos / len(amostras)
            mini = None
            pix = None
            return proporcao >= limiar_branco
        except Exception:
            return False

    def _tratar_pagina_em_branco(self, pdf_path: Path, arquivo: Path, destino: Path, modo: str, motivo: str):
        """Registra/preserva a folha em branco conforme o modo ativo ('imagem' ou 'texto') e avança."""
        if modo == "texto":
            cabecalho = f"\n{'=' * 50}\nPÁGINA: {arquivo.name}\n{'=' * 50}\n[PÁGINA EM BRANCO]\n"
            for sufixo in ("-org.txt", "-ptbr.txt"):
                with open(self.pasta_saida / f"{pdf_path.stem}{sufixo}", "a", encoding="utf-8") as f:
                    f.write(cabecalho)
            self.log(f"  -> [PÁGINA EM BRANCO] {motivo} Registrada nos arquivos .txt e avançando.")
        else:
            shutil.copy2(arquivo, destino)
            self.log(f"  -> [PÁGINA EM BRANCO] {motivo} Mantida como '{destino.name}' e avançando.")

    def _verificar_limite_atingido(self, page) -> str | None:
        """Verifica se o Gemini exibiu mensagem de limite de geração de imagens na tela."""
        termos_limite = [
            "atingiu o limite",
            "limite de geração",
            "limite diário",
            "não consigo gerar mais imagens",
            "não posso gerar mais imagens",
            "tente novamente mais tarde",
            "reached the limit",
            "image generation limit",
            "daily limit",
            "try again later",
        ]
        try:
            ultima_resposta = page.locator("message-content, model-response").last
            if ultima_resposta.count() > 0:
                texto = ultima_resposta.inner_text(timeout=2000).lower()
                for termo in termos_limite:
                    if termo in texto:
                        return termo
        except Exception:
            pass
        return None

    def _salvar_textos_das_tags(self, texto_completo: str, pdf_path: Path, nome_pagina: str) -> bool:
        """Extrai blocos entre delimitadores e salva em -org.txt e -ptbr.txt (garantindo sincronia)."""
        match_org = re.search(r"=+\s*ORIGINAL\s*=+(.*?)=+\s*FIM_ORIGINAL\s*=+", texto_completo, re.DOTALL | re.IGNORECASE)
        match_pt = re.search(r"=+\s*TRADUCAO\s*=+(.*?)=+\s*FIM_TRADUCAO\s*=+", texto_completo, re.DOTALL | re.IGNORECASE)

        if not match_org and not match_pt:
            return False

        cabecalho = f"\n{'=' * 50}\nPÁGINA: {nome_pagina}\n{'=' * 50}\n"
        arquivo_org = self.pasta_saida / f"{pdf_path.stem}-org.txt"
        arquivo_pt = self.pasta_saida / f"{pdf_path.stem}-ptbr.txt"

        texto_org = match_org.group(1).strip() if match_org else "[Sem texto original extraído]"
        texto_pt = (
            match_pt.group(1).strip()
            if (match_pt and match_pt.group(1).strip())
            else "[Página ilustrativa / sem texto para tradução]"
        )

        # Evita duplicar entrada se a página já constar no arquivo
        marcador_pagina = f"PÁGINA: {nome_pagina}"

        if not (arquivo_org.exists() and marcador_pagina in arquivo_org.read_text(encoding="utf-8")):
            with open(arquivo_org, "a", encoding="utf-8") as f:
                f.write(cabecalho + texto_org + "\n")
            self.log(f"  -> Texto original anexado em: {arquivo_org.name}")

        if not (arquivo_pt.exists() and marcador_pagina in arquivo_pt.read_text(encoding="utf-8")):
            with open(arquivo_pt, "a", encoding="utf-8") as f:
                f.write(cabecalho + texto_pt + "\n")
            self.log(f"  -> Texto traduzido anexado em: {arquivo_pt.name}")

        return True

    def _baixar_via_botao_ui(self, page, imagem_gerada, destino: Path):
        """Fallback: abre o menu '...' sobre a imagem (ou clica no download direto) e salva o arquivo."""
        card_imagem = page.locator("generated-image, single-image").last
        alvo_hover = card_imagem if card_imagem.count() > 0 else imagem_gerada

        alvo_hover.scroll_into_view_if_needed()
        alvo_hover.hover(force=True)
        time.sleep(1.0)

        # 1. Tenta clicar no botão '...' (Mais opções) no canto superior direito da imagem, se existir
        btn_mais_opcoes = alvo_hover.locator(
            'button[aria-label*="Mais"], button[aria-label*="More"], '
            'button:has(mat-icon[fonticon="more_vert"]), button:has-text("...")'
        ).last
        if btn_mais_opcoes.count() > 0 and btn_mais_opcoes.is_visible():
            btn_mais_opcoes.click(force=True)
            time.sleep(0.8)

        # 2. Procura o botão ou item de menu de Download (inclusive dentro de overlays/cdk-overlay-container)
        btn_download = page.locator(
            'button[data-test-id*="download"]:visible, '
            'button[aria-label*="Download"]:visible, '
            'button[aria-label*="Baixar"]:visible, '
            'button[aria-label*="download"]:visible, '
            '[role="menuitem"]:has-text("Baixar"):visible, '
            '[role="menuitem"]:has-text("Download"):visible, '
            'button:has(mat-icon[fonticon="download"]):visible'
        ).last

        if btn_download.count() > 0:
            btn_download.wait_for(state="visible", timeout=8000)
            with page.expect_download(timeout=60000) as download_info:
                btn_download.click(force=True)
            download_info.value.save_as(str(destino))
            return

        # 3. Último recurso: captura a imagem renderizada em alta resolução diretamente do elemento <img>
        imagem_gerada.screenshot(path=str(destino), type="png")

    def _baixar_imagem_visivel(self, page, imagem_gerada, destino: Path):
        """Aguarda a imagem renderizar por completo e extrai os bytes via navegador (com fallback de UI)."""
        for _ in range(15):
            largura = imagem_gerada.evaluate("img => img.complete ? img.naturalWidth : 0")
            if largura and largura > 100:
                break
            time.sleep(1)

        src = imagem_gerada.get_attribute("src") or ""

        # Tenta baixar via fetch no contexto da página (funciona tanto para https:// quanto para blob:)
        if src.startswith("http") or src.startswith("blob:"):
            try:
                bytes_b64 = imagem_gerada.evaluate("""async (img) => {
                    const resp = await fetch(img.src);
                    const blob = await resp.blob();
                    return await new Promise((resolve) => {
                        const reader = new FileReader();
                        reader.onloadend = () => resolve(reader.result.split(',')[1]);
                        reader.readAsDataURL(blob);
                    });
                }""")
                if bytes_b64:
                    import base64
                    destino.write_bytes(base64.b64decode(bytes_b64))
                    return
            except Exception:
                pass

        self._baixar_via_botao_ui(page, imagem_gerada, destino)

    def _aguardar_login_usuario(self, page):
        page.goto("https://gemini.google.com/app", wait_until="domcontentloaded")
        self.log("\n" + "=" * 50)
        self.log("Verifique o navegador. Se necessário, faça login.")
        self.log("Depois clique no botão azul 'Já fiz Login'.")
        self.log("=" * 50 + "\n")
        self.atualizar_status("Aguardando confirmação de login na interface...")
        self.after(0, lambda: self.btn_confirmar_login.configure(state="normal"))
        self._tocar_alerta_sonoro(tipo="login")
        self.evento_login.wait()

    def _anexar_arquivo_direto(self, page, arquivo: Path):
        """Abre o menu de upload (se necessário) e injeta o arquivo diretamente no input[type='file'] do Gemini."""
        opcao_upload = page.locator('button[data-test-id="local-images-files-uploader-button"]').first
        btn_mais = page.locator('button[aria-label="Envio e ferramentas"], button[aria-label*="Envio"]').first

        for _ in range(3):
            if opcao_upload.is_visible() or page.locator('input[type="file"]').count() > 0:
                break
            if btn_mais.count() > 0:
                btn_mais.click()
            time.sleep(1.0)

        if page.locator('input[type="file"]').count() == 0 and opcao_upload.is_visible():
            opcao_upload.evaluate("el => el.click()")
            time.sleep(1.0)

        input_arquivo = page.locator('input[type="file"]').last
        if input_arquivo.count() > 0:
            input_arquivo.set_input_files(str(arquivo.resolve()))
            return

        with page.expect_file_chooser(timeout=10000) as fc_info:
            opcao_upload.click(force=True)
        fc_info.value.set_files(str(arquivo.resolve()))

    def _anexar_e_enviar_prompt(self, page, arquivo: Path, prompt_traducao: str):
        page.goto("https://gemini.google.com/app", wait_until="domcontentloaded")
        time.sleep(3)

        caixa_texto = page.locator('div[role="textbox"]').first
        caixa_texto.wait_for(state="visible", timeout=15000)

        self._anexar_arquivo_direto(page, arquivo)
        time.sleep(4)

        caixa_texto = page.locator('div[contenteditable="true"], rich-textarea div[role="textbox"]').first
        caixa_texto.click()
        caixa_texto.fill(prompt_traducao)
        time.sleep(1)
        caixa_texto.press("Enter")
        self.log("  -> Aguardando resposta do Gemini...")

    def _verificar_resposta_textual(
        self, page, ultima_resposta, pdf_path: Path, arquivo: Path, destino: Path, modo: str
    ) -> bool:
        """Verifica limite, aviso de página em branco ou tags de texto finalizadas. Retorna True se concluiu."""
        if ultima_resposta.count() == 0:
            return False

        texto = ultima_resposta.inner_text(timeout=2000)
        aviso_limite = self._verificar_limite_atingido(page)
        if aviso_limite:
            raise RuntimeError(f"LIMITE_LLM_DETECTADO: '{aviso_limite}'")

        if re.search(r"=+\s*FIM_(TRADUCAO|ORIGINAL)\s*=+", texto, re.IGNORECASE):
            time.sleep(1.5)
            texto_final = ultima_resposta.inner_text(timeout=2000)
            self._salvar_textos_das_tags(texto_final, pdf_path, arquivo.name)
            return True

        termos_branco = [
            "em branco",
            "página vazia",
            "imagem vazia",
            "não há texto",
            "nenhum texto",
            "sem texto",
            "totalmente branca",
            "completely blank",
            "blank page",
            "empty page",
            "no text",
        ]
        if any(termo in texto.lower() for termo in termos_branco):
            time.sleep(2.0)
            self._tratar_pagina_em_branco(
                pdf_path, arquivo, destino, modo, "Gemini informou que a página está em branco."
            )
            return True

        return False

    def _aguardar_e_processar_resposta(
        self, page, pdf_path: Path, arquivo: Path, destino: Path, timeout_segundos: int, modo: str
    ):
        """Aguarda a resposta do Gemini pelo tempo configurado e trata imagem, texto ou folha em branco."""
        imagem_gerada = page.locator('generated-image img, single-image img, img[src*="googleusercontent.com/gg/"]').last
        ultima_resposta = page.locator("message-content, model-response").last
        tentativas = max(1, timeout_segundos // 3)

        for _ in range(tentativas):
            if not self.rodando:
                return

            if modo == "imagem" and imagem_gerada.is_visible():
                self._baixar_imagem_visivel(page, imagem_gerada, destino)
                if ultima_resposta.count() > 0:
                    self._salvar_textos_das_tags(ultima_resposta.inner_text(timeout=3000), pdf_path, arquivo.name)
                return

            if self._verificar_resposta_textual(page, ultima_resposta, pdf_path, arquivo, destino, modo):
                return

            time.sleep(3)

        raise TimeoutError(f"Timeout de {timeout_segundos}s aguardando resposta ({modo}) do Gemini.")

    def _executar_pausa_cadencia(self, processadas: int, tamanho_lote: int, minutos_pausa: float, progresso: float):
        if processadas % tamanho_lote == 0:
            segundos_pausa = int(minutos_pausa * 60)
            self.log(f"\n--- LOTE DE {tamanho_lote} CONCLUÍDO. Pausando por {minutos_pausa} min ---")
            for s in range(segundos_pausa, 0, -1):
                if not self.rodando:
                    break
                mins, secs = divmod(s, 60)
                self.atualizar_status(f"Pausa de lote: retomando em {mins:02d}:{secs:02d}...", progresso)
                time.sleep(1)
        else:
            pausa = random.uniform(20, 35)
            self.log(f"  -> Aguardando {pausa:.1f}s...")
            time.sleep(pausa)

    def _tratar_erro_pagina(self, arquivo: Path, erro: Exception) -> bool:
        erro_str = str(erro)
        self.falhas_consecutivas += 1

        if "LIMITE_LLM_DETECTADO" in erro_str:
            self.log(f"\n[LIMITE ATINGIDO] O Gemini informou que o limite foi alcançado ({erro_str}).")
            self.log("Interrompendo execução automaticamente para retomar mais tarde.")
            self.atualizar_status("Interrompido: Limite de geração do Gemini atingido.")
            self.rodando = False
            return True

        is_timeout = isinstance(erro, TimeoutError) or "Timeout" in erro_str
        self.log(f"  -> [ERRO {self.falhas_consecutivas}/{self.max_falhas_consecutivas}] Falha em {arquivo.name}: {erro}")

        if self.falhas_consecutivas >= self.max_falhas_consecutivas:
            motivo = "Timeouts consecutivos (limite de cota provável)" if is_timeout else "Falhas consecutivas"
            self.log(f"\n[EXECUÇÃO INTERROMPIDA] {motivo} atingido. Encerrando para evitar bloqueio.")
            self.atualizar_status(f"Interrompido automaticamente: {motivo}.")
            self.rodando = False
            return True

        time.sleep(30)
        return False

    def _processar_pagina(
        self, page, pdf_path: Path, arquivo: Path, destino: Path, prompt: str, timeout_segundos: int, modo: str
    ) -> bool:
        try:
            self._anexar_e_enviar_prompt(page, arquivo, prompt)
            self._aguardar_e_processar_resposta(page, pdf_path, arquivo, destino, timeout_segundos, modo)
            self.falhas_consecutivas = 0
            return True
        except Exception as e:
            self._tratar_erro_pagina(arquivo, e)
            return False

    def _processar_lista_paginas(
        self, page, pdf_path: Path, arquivos_alvo: list[tuple[int, Path]], total_livro: int,
        pasta_arquivada: Path, tamanho_lote: int, minutos_pausa: float, timeout_segundos: int,
        prompt_traducao: str, modo: str
    ) -> int:
        processadas_sessao = 0
        total_selecionadas = len(arquivos_alvo)

        for pos, (num_pagina, arquivo) in enumerate(arquivos_alvo, start=1):
            if not self.rodando:
                break

            progresso = pos / total_selecionadas
            destino = self.pasta_saida / f"{arquivo.stem}_pt.png"

            if self._pagina_ja_processada(pdf_path, arquivo, pasta_arquivada, modo):
                self.log(f"[{pos}/{total_selecionadas} | Pág. {num_pagina}/{total_livro}] Pulando {arquivo.name} (já processada no modo {modo}).")
                self.atualizar_status(f"[{pdf_path.stem}] Pulando pág. {num_pagina} ({pos}/{total_selecionadas})...", progresso)
                continue

            if self._imagem_em_branco(arquivo):
                self._tratar_pagina_em_branco(
                    pdf_path, arquivo, destino, modo, "Folha em branco detectada automaticamente."
                )
                self._atualizar_contadores_progresso(pdf_path.stem, total_livro)
                self.atualizar_status(f"[{pdf_path.stem}] Pág. {num_pagina} em branco (pulando)...", progresso)
                continue

            self.log(f"[{pos}/{total_selecionadas} | Pág. {num_pagina}/{total_livro}] Enviando {arquivo.name} (modo: {modo})...")
            self.atualizar_status(f"[{pdf_path.stem}] Processando pág. {num_pagina} ({pos} de {total_selecionadas})...", progresso)

            if self._processar_pagina(page, pdf_path, arquivo, destino, prompt_traducao, timeout_segundos, modo):
                processadas_sessao += 1
                self._atualizar_contadores_progresso(pdf_path.stem, total_livro)
                lote_atual = processadas_sessao % tamanho_lote or tamanho_lote
                self.log(f"  -> Sucesso! Página {num_pagina} concluída (Lote: {lote_atual}/{tamanho_lote})")

                if self.rodando and pos < total_selecionadas:
                    self._executar_pausa_cadencia(processadas_sessao, tamanho_lote, minutos_pausa, progresso)

        return processadas_sessao

    def _verificar_e_arquivar_obra(
        self, pdf_path: Path, arquivos: list[Path], pasta_arquivada: Path, modo: str
    ):
        todas_concluidas = all(
            self._pagina_ja_processada(pdf_path, img, pasta_arquivada, modo)
            for img in arquivos
        )

        if todas_concluidas and self.rodando:
            self.log(f"\nObra '{pdf_path.stem}' 100% concluída no modo '{modo}'! Organizando arquivos...")
            self._arquivar_obra_concluida(pdf_path, arquivos)
        elif not todas_concluidas:
            self.log(f"\n[AVISO] Obra '{pdf_path.stem}' ainda possui páginas pendentes no livro completo. Arquivos mantidos para retomada.")

    def executar_fluxo(
        self, pdf_path: Path, paginas_alvo: list[int] | None = None,
        modo: str = "imagem", prompt_traducao: str = PROMPT_IMAGEM_PADRAO
    ):
        concluiu_sem_erro = False
        try:
            tamanho_lote = int(self.entry_lote.get())
            minutos_pausa = float(self.entry_pausa.get())
            timeout_segundos = int(self.entry_timeout.get())

            if not pdf_path.exists():
                self.log(f"[ERRO] Arquivo PDF não encontrado: {pdf_path.name}")
                return

            self.log(f"\n=== Iniciando processamento em MODO {modo.upper()} ===")
            self.atualizar_status("Abrindo navegador...", 0)

            with sync_playwright() as p:
                context = p.chromium.launch_persistent_context(
                    user_data_dir=str(self.perfil_chrome),
                    headless=False,
                    accept_downloads=True,
                    args=["--disable-blink-features=AutomationControlled"]
                )
                page = context.pages[0] if context.pages else context.new_page()
                self._aguardar_login_usuario(page)

                if not self.rodando:
                    context.close()
                    return

                self.falhas_consecutivas = 0
                todos_arquivos = self._extrair_paginas_do_pdf(pdf_path)
                total_livro = len(todos_arquivos)
                self._atualizar_contadores_progresso(pdf_path.stem, total_livro)

                if paginas_alvo:
                    arquivos_filtrados = [(n, todos_arquivos[n - 1]) for n in paginas_alvo if 1 <= n <= total_livro]
                    self.log(f"Filtro ativo: processando {len(arquivos_filtrados)} página(s) selecionada(s): {paginas_alvo}")
                else:
                    arquivos_filtrados = list(enumerate(todos_arquivos, start=1))

                pasta_arquivada = self.pasta_saida / f"{pdf_path.stem} (traduzido)"

                processadas_sessao = self._processar_lista_paginas(
                    page, pdf_path, arquivos_filtrados, total_livro,
                    pasta_arquivada, tamanho_lote, minutos_pausa, timeout_segundos, prompt_traducao, modo
                )

                self._verificar_e_arquivar_obra(pdf_path, todos_arquivos, pasta_arquivada, modo)
                context.close()

                if self.rodando:
                    concluiu_sem_erro = True
                    self.atualizar_status("Processo finalizado!", 1.0)
                self.log(f"\nEncerrado! Total processado nesta sessão: {processadas_sessao}")

        except Exception as erro_geral:
            self.log(f"[ERRO CRÍTICO] {erro_geral}")
        finally:
            self._tocar_alerta_sonoro(tipo="sucesso" if concluiu_sem_erro else "alerta")
            self._finalizar_ui()


if __name__ == "__main__":
    app = TradutorRPGGui()
    app.mainloop()