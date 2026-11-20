# cSpell:disable
import os
import sys
import shutil
import subprocess
import time
import random
import threading
import configparser
from pathlib import Path
from tkinter import filedialog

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

PROMPT_PADRAO = (
    "Gere uma nova imagem editando esta página anexada: traduza todos os textos em inglês "
    "para o português do Brasil, mantendo exatamente o mesmo layout, arte de fundo, texturas, "
    "fontes, cores, silhuetas e números de página. Não responda com texto, apenas gere a imagem traduzida."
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
                text=f"{qtd_imagens} página(s) / imagem(ns) traduzida(s)",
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
    def __init__(self):
        super().__init__()

        self.title("Tradutor Visual de RPG - Gemini Automator")
        self.geometry("780x645")
        self.resizable(False, False)

        self.config_ini = self._carregar_ou_criar_ini()

        self.pasta_pdf = (DIRETORIO_BASE / self.config_ini["PASTAS"]["pasta_pdf"]).resolve()
        self.pasta_pdf_concluidos = (DIRETORIO_BASE / self.config_ini["PASTAS"]["pasta_pdf_concluidos"]).resolve()
        self.pasta_entrada = (DIRETORIO_BASE / self.config_ini["PASTAS"]["pasta_original"]).resolve()
        self.pasta_saida = (DIRETORIO_BASE / self.config_ini["PASTAS"]["pasta_traduzida"]).resolve()
        self.perfil_chrome = (DIRETORIO_BASE / "perfil_chrome_gemini").resolve()

        for pasta in (self.pasta_pdf, self.pasta_pdf_concluidos, self.pasta_entrada, self.pasta_saida, self.perfil_chrome):
            pasta.mkdir(parents=True, exist_ok=True)

        self.rodando = False
        self.evento_login = threading.Event()
        self.pdfs_disponiveis: list[Path] = []
        self.falhas_consecutivas = 0
        self.max_falhas_consecutivas = 2

        self._construir_interface()
        self._verificar_pdf_na_pasta()

    def _carregar_ou_criar_ini(self) -> configparser.ConfigParser:
        config = configparser.ConfigParser()
        if ARQUIVO_INI.exists():
            config.read(ARQUIVO_INI, encoding="utf-8")

        alterado = self._aplicar_defaults_ini(config, "PASTAS", {
            "pasta_pdf": "./livro_pdf",
            "pasta_pdf_concluidos": "./livros_traduzidos_pdf",
            "pasta_original": "./obra_original",
            "pasta_traduzida": "./obra_traduzida",
        })
        alterado |= self._aplicar_defaults_ini(config, "CONFIG", {
            "tamanho_lote": "12",
            "minutos_pausa": "10",
            "prompt": PROMPT_PADRAO,
        })

        if alterado or not ARQUIVO_INI.exists():
            with open(ARQUIVO_INI, "w", encoding="utf-8") as f:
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

    def _salvar_ini(self):
        self.config_ini["CONFIG"]["tamanho_lote"] = self.entry_lote.get().strip()
        self.config_ini["CONFIG"]["minutos_pausa"] = self.entry_pausa.get().strip()
        self.config_ini["CONFIG"]["prompt"] = self.txt_prompt.get("1.0", "end").strip()
        with open(ARQUIVO_INI, "w", encoding="utf-8") as f:
            self.config_ini.write(f)

    def _construir_interface(self):
        frame_arquivos = ctk.CTkFrame(self)
        frame_arquivos.pack(fill="x", padx=20, pady=(15, 10))

        ctk.CTkLabel(
            frame_arquivos, text="Arquivo PDF (./livro_pdf):", width=165, anchor="w",
            font=ctk.CTkFont(weight="bold")
        ).grid(row=0, column=0, padx=10, pady=(10, 6))

        self.var_nome_pdf = ctk.StringVar(value="Nenhum PDF encontrado")
        self.entry_pdf = ctk.CTkEntry(
            frame_arquivos, textvariable=self.var_nome_pdf, width=410, state="readonly"
        )
        self.dropdown_pdf = ctk.CTkOptionMenu(
            frame_arquivos, variable=self.var_nome_pdf, values=["Nenhum PDF"], width=410
        )
        self.entry_pdf.grid(row=0, column=1, padx=5, pady=(10, 6))

        self.btn_escolher_pdf = ctk.CTkButton(
            frame_arquivos, text="Selecionar PDF...", width=125, command=self._escolher_e_copiar_pdf
        )
        self.btn_escolher_pdf.grid(row=0, column=2, padx=10, pady=(10, 6))

        info_pastas = (
            f"Originais: {self.config_ini['PASTAS']['pasta_original']}  |  "
            f"Traduzidas: {self.config_ini['PASTAS']['pasta_traduzida']}  |  "
            f"PDFs Prontos: {self.config_ini['PASTAS']['pasta_pdf_concluidos']}"
        )
        ctk.CTkLabel(
            frame_arquivos, text=info_pastas, text_color="#a0a0a0",
            font=ctk.CTkFont(size=11), anchor="w"
        ).grid(row=1, column=0, columnspan=3, padx=10, pady=(0, 8), sticky="w")

        frame_config = ctk.CTkFrame(self)
        frame_config.pack(fill="x", padx=20, pady=5)

        ctk.CTkLabel(frame_config, text="Páginas por lote:").grid(row=0, column=0, padx=10, pady=10, sticky="w")
        self.entry_lote = ctk.CTkEntry(frame_config, width=60)
        self.entry_lote.insert(0, self.config_ini["CONFIG"]["tamanho_lote"])
        self.entry_lote.grid(row=0, column=1, padx=5, pady=10, sticky="w")

        ctk.CTkLabel(frame_config, text="Pausa entre lotes (min):").grid(row=0, column=2, padx=(20, 10), pady=10, sticky="w")
        self.entry_pausa = ctk.CTkEntry(frame_config, width=60)
        self.entry_pausa.insert(0, self.config_ini["CONFIG"]["minutos_pausa"])
        self.entry_pausa.grid(row=0, column=3, padx=5, pady=10, sticky="w")

        ctk.CTkLabel(frame_config, text="Prompt de Tradução:").grid(row=1, column=0, columnspan=4, padx=10, pady=(5, 0), sticky="w")
        self.txt_prompt = ctk.CTkTextbox(frame_config, height=85, width=715)
        self.txt_prompt.insert("1.0", self.config_ini["CONFIG"]["prompt"])
        self.txt_prompt.grid(row=2, column=0, columnspan=4, padx=10, pady=(5, 10))

        frame_botoes = ctk.CTkFrame(self, fg_color="transparent")
        frame_botoes.pack(fill="x", padx=20, pady=10)

        self.btn_iniciar = ctk.CTkButton(
            frame_botoes, text="▶ Iniciar Tradução", fg_color="#2e7d32", hover_color="#1b5e20",
            font=ctk.CTkFont(weight="bold"), state="disabled", command=self.iniciar_thread
        )
        self.btn_iniciar.pack(side="left", padx=(0, 8))

        self.btn_confirmar_login = ctk.CTkButton(
            frame_botoes, text="✔ Já fiz Login (Continuar)", fg_color="#1565c0", hover_color="#0d47a1",
            state="disabled", command=self.confirmar_login
        )
        self.btn_confirmar_login.pack(side="left", padx=8)

        self.btn_livros_prontos = ctk.CTkButton(
            frame_botoes, text="📚 Livros Traduzidos", fg_color="#455a64", hover_color="#263238",
            command=self._abrir_janela_traduzidos
        )
        self.btn_livros_prontos.pack(side="left", padx=8)

        self.btn_parar = ctk.CTkButton(
            frame_botoes, text="⏹ Parar", fg_color="#c62828", hover_color="#8e0000",
            state="disabled", command=self.parar_execucao
        )
        self.btn_parar.pack(side="right")

        self.lbl_status = ctk.CTkLabel(self, text="Verificando pasta de PDF...", anchor="w")
        self.lbl_status.pack(fill="x", padx=22)

        self.barra_progresso = ctk.CTkProgressBar(self)
        self.barra_progresso.set(0)
        self.barra_progresso.pack(fill="x", padx=20, pady=(2, 10))

        self.console = ctk.CTkTextbox(self, height=230, font=ctk.CTkFont(family="Consolas", size=12))
        self.console.pack(fill="both", expand=True, padx=20, pady=(0, 15))
        self.console.configure(state="disabled")

    def _abrir_janela_traduzidos(self):
        JanelaLivrosTraduzidos(self, self.pasta_saida)

    def _verificar_pdf_na_pasta(self):
        self.pdfs_disponiveis = sorted(self.pasta_pdf.glob("*.pdf"))
        qtd = len(self.pdfs_disponiveis)

        if qtd == 0:
            self.dropdown_pdf.grid_remove()
            self.entry_pdf.grid(row=0, column=1, padx=5, pady=(10, 6))
            self.var_nome_pdf.set("Nenhum PDF encontrado na pasta")
            self.btn_iniciar.configure(state="disabled")
            self.lbl_status.configure(text="Selecione um arquivo PDF para habilitar o início.")
            self.log(f"Pasta '{self.pasta_pdf.name}' está vazia. Clique em 'Selecionar PDF...' para importar um arquivo.")
        elif qtd == 1:
            self.dropdown_pdf.grid_remove()
            self.entry_pdf.grid(row=0, column=1, padx=5, pady=(10, 6))
            nome_unico = self.pdfs_disponiveis[0].name
            self.var_nome_pdf.set(nome_unico)
            self.btn_iniciar.configure(state="normal")
            self.lbl_status.configure(text="Pronto para iniciar (1 PDF encontrado).")
            self.log(f"PDF detectado em '{self.pasta_pdf.name}': {nome_unico}")
        else:
            self.entry_pdf.grid_remove()
            nomes = [p.name for p in self.pdfs_disponiveis]
            self.dropdown_pdf.configure(values=nomes)
            if self.var_nome_pdf.get() not in nomes:
                self.var_nome_pdf.set(nomes[0])
            self.dropdown_pdf.grid(row=0, column=1, padx=5, pady=(10, 6))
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
        except Exception as e:
            self.log(f"[ERRO] Não foi possível copiar o PDF: {e}")

    def log(self, mensagem):
        def _append():
            self.console.configure(state="normal")
            self.console.insert("end", mensagem + "\n")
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

        self._salvar_ini()
        self.rodando = True
        self.evento_login.clear()
        self.btn_iniciar.configure(state="disabled")
        self.btn_escolher_pdf.configure(state="disabled")
        self.dropdown_pdf.configure(state="disabled")
        self.btn_parar.configure(state="normal")

        thread = threading.Thread(target=self.executar_fluxo, args=(pdf_alvo,), daemon=True)
        thread.start()

    def _finalizar_ui(self):
        def _reset():
            self.rodando = False
            self.btn_escolher_pdf.configure(state="normal")
            self.dropdown_pdf.configure(state="normal")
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

    def _arquivar_obra_concluida(self, pdf_path: Path, paginas_originais: list[Path]):
        """Move todas as imagens traduzidas para '<Nome do Livro> (traduzido)' e o PDF para 'livros_traduzidos_pdf'."""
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

        self.log(f"  -> {movidas} páginas traduzidas movidas para '{pasta_destino_imagens.name}'.")

        self.pasta_pdf_concluidos.mkdir(parents=True, exist_ok=True)
        destino_pdf = self.pasta_pdf_concluidos / pdf_path.name
        if destino_pdf.exists():
            destino_pdf.unlink()
        shutil.move(str(pdf_path), str(destino_pdf))
        self.log(f"  -> PDF '{pdf_path.name}' movido para '{self.pasta_pdf_concluidos.name}'.")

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

    def _aguardar_login_usuario(self, page):
        page.goto("https://gemini.google.com/app", wait_until="domcontentloaded")
        self.log("\n" + "=" * 50)
        self.log("Verifique o navegador. Se necessário, faça login.")
        self.log("Depois clique no botão azul 'Já fiz Login (Continuar)'.")
        self.log("=" * 50 + "\n")
        self.atualizar_status("Aguardando confirmação de login na interface...")
        self.after(0, lambda: self.btn_confirmar_login.configure(state="normal"))
        self.evento_login.wait()

    def _anexar_e_enviar_prompt(self, page, arquivo: Path, prompt_traducao: str):
        page.goto("https://gemini.google.com/app", wait_until="domcontentloaded")
        time.sleep(3)

        caixa_texto = page.locator('div[role="textbox"]').first
        caixa_texto.wait_for(state="visible", timeout=15000)

        btn_mais = caixa_texto.locator('xpath=ancestor::*[.//button][1]//button').first
        btn_mais.click()
        time.sleep(1.5)

        with page.expect_file_chooser(timeout=10000) as fc_info:
            opcao_upload = page.locator('[role="menuitem"], button').filter(has_text="Enviar").first
            if opcao_upload.count() == 0:
                opcao_upload = page.locator('[role="menuitem"], button').filter(has_text="Upload").first
            opcao_upload.click()

        fc_info.value.set_files(str(arquivo.resolve()))
        time.sleep(4)

        caixa_texto = page.locator('div[contenteditable="true"], rich-textarea div[role="textbox"]').first
        caixa_texto.click()
        caixa_texto.fill(prompt_traducao)
        time.sleep(1)
        caixa_texto.press("Enter")
        self.log("  -> Aguardando geração da imagem...")

    def _aguardar_e_baixar_imagem(self, page, destino: Path):
        imagem_gerada = page.locator('generated-image img, single-image img, img[src*="googleusercontent.com/gg/"]').last
        gerou = False

        for _ in range(30):
            if not self.rodando:
                return
            if imagem_gerada.is_visible():
                gerou = True
                break
            aviso_limite = self._verificar_limite_atingido(page)
            if aviso_limite:
                raise RuntimeError(f"LIMITE_LLM_DETECTADO: '{aviso_limite}'")
            time.sleep(3)

        if not gerou:
            raise TimeoutError("Timeout de 90s aguardando geração da imagem (possível limite do LLM).")

        time.sleep(2)
        imagem_gerada.hover()
        time.sleep(1)

        btn_download = page.locator('button[aria-label*="Download"], button[aria-label*="Baixar"]').last
        with page.expect_download(timeout=30000) as download_info:
            btn_download.click()

        download_info.value.save_as(str(destino))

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
        """Registra a falha e retorna True se a execução deve ser interrompida."""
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

    def _processar_pagina(self, page, arquivo: Path, destino: Path, prompt: str) -> bool:
        try:
            self._anexar_e_enviar_prompt(page, arquivo, prompt)
            self._aguardar_e_baixar_imagem(page, destino)
            self.falhas_consecutivas = 0
            return True
        except Exception as e:
            self._tratar_erro_pagina(arquivo, e)
            return False

    def _verificar_e_arquivar_obra(self, pdf_path: Path, arquivos: list[Path], pasta_arquivada: Path):
        todas_concluidas = all(
            (self.pasta_saida / f"{img.stem}_pt.png").exists()
            or (pasta_arquivada / f"{img.stem}_pt.png").exists()
            for img in arquivos
        )

        if todas_concluidas and self.rodando:
            self.log(f"\nObra '{pdf_path.stem}' 100% concluída! Organizando arquivos...")
            self._arquivar_obra_concluida(pdf_path, arquivos)
        elif not todas_concluidas:
            self.log(f"\n[AVISO] Obra '{pdf_path.stem}' ainda possui páginas pendentes. Arquivos mantidos para retomada.")

def _processar_lista_paginas(
        self, page, pdf_path: Path, arquivos: list[Path], pasta_arquivada: Path,
        tamanho_lote: int, minutos_pausa: float, prompt_traducao: str
    ) -> int:
        processadas_sessao = 0
        total_arquivos = len(arquivos)

        for index, arquivo in enumerate(arquivos, start=1):
            if not self.rodando:
                break

            progresso = index / total_arquivos
            destino = self.pasta_saida / f"{arquivo.stem}_pt.png"

            if destino.exists() or (pasta_arquivada / f"{arquivo.stem}_pt.png").exists():
                self.log(f"[{index}/{total_arquivos}] Pulando {arquivo.name} (já traduzida).")
                self.atualizar_status(f"[{pdf_path.stem}] Pulando {index}/{total_arquivos}...", progresso)
                continue

            self.log(f"[{index}/{total_arquivos}] Enviando {arquivo.name}...")
            self.atualizar_status(f"[{pdf_path.stem}] Traduzindo {index} de {total_arquivos}...", progresso)

            if self._processar_pagina(page, arquivo, destino, prompt_traducao):
                processadas_sessao += 1
                lote_atual = processadas_sessao % tamanho_lote or tamanho_lote
                self.log(f"  -> Sucesso! Salva em: {destino.name} (Lote: {lote_atual}/{tamanho_lote})")

                if self.rodando and index < total_arquivos:
                    self._executar_pausa_cadencia(processadas_sessao, tamanho_lote, minutos_pausa, progresso)

        return processadas_sessao

def executar_fluxo(self, pdf_path: Path):
        try:
            tamanho_lote = int(self.entry_lote.get())
            minutos_pausa = float(self.entry_pausa.get())
            prompt_traducao = self.txt_prompt.get("1.0", "end").strip()

            if not pdf_path.exists():
                self.log(f"[ERRO] Arquivo PDF não encontrado: {pdf_path.name}")
                return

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
                arquivos = self._extrair_paginas_do_pdf(pdf_path)
                pasta_arquivada = self.pasta_saida / f"{pdf_path.stem} (traduzido)"

                processadas_sessao = self._processar_lista_paginas(
                    page, pdf_path, arquivos, pasta_arquivada, tamanho_lote, minutos_pausa, prompt_traducao
                )

                self._verificar_e_arquivar_obra(pdf_path, arquivos, pasta_arquivada)
                context.close()

                if self.rodando:
                    self.atualizar_status("Processo finalizado!", 1.0)
                self.log(f"\nEncerrado! Total traduzido nesta sessão: {processadas_sessao}")

        except Exception as erro_geral:
            self.log(f"[ERRO CRÍTICO] {erro_geral}")
        finally:
            self._finalizar_ui()

if __name__ == "__main__":
    app = TradutorRPGGui()
    app.mainloop()