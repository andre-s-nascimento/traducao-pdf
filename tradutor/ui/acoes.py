"""Reações da janela principal: botões, prompts, seleção de PDF, log e threads."""

import contextlib
import shutil
import threading
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
import pymupdf as fitz  # PyMuPDF

from tradutor.constantes import COR_TEXTO_AZUL, COR_TEXTO_VERDE, PADRAO_GLOB_PDF
from tradutor.ui.janelas import (
    JanelaFuncoesTexto,
    JanelaLivrosTraduzidos,
    JanelaReprocessarPDF,
    JanelaSelecionarPrompt,
)

try:
    import winsound
except ImportError:
    winsound = None


class AcoesMixin:
    def _exibir_avisos_inicializacao(self):
        avisos = self._avisos_inicializacao
        if not avisos:
            return
        for aviso in avisos:
            self.log(f"[AVISO] {aviso}")
        texto = "\n\n".join(avisos)
        self.after(200, lambda: messagebox.showwarning("Arquivos de configuração inválidos", texto))

    def _operacao_em_andamento(self) -> bool:
        """Verdadeiro enquanto há thread de tradução/análise viva, mesmo depois de clicar em Parar."""
        return self.rodando or self.__dict__.get("_operacao_ativa", False)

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

    def _carregar_prompt_para_livro(self, nome_pdf: str):
        """Exibe o prompt salvo para o livro selecionado ou restaura o padrão do modo."""
        caixa_prompt = self.__dict__.get("txt_prompt")
        if caixa_prompt is None or not nome_pdf.lower().endswith(".pdf"):
            return

        nome_livro = Path(nome_pdf).stem
        self.opcao_prompt_glossario_ativa = False
        for modo in ("imagem", "texto"):
            prompt = self._obter_prompt_associado(nome_livro, modo)
            if prompt is None:
                padrao_atual = self.prompt_texto_atual if modo == "texto" else self.prompt_imagem_atual
                prompt = self.config_ini["CONFIG"].get(f"prompt_{modo}", padrao_atual)
            if modo == "texto":
                self.prompt_texto_atual = prompt
            else:
                self.prompt_imagem_atual = prompt
        prompt = self.prompt_texto_atual if self.modo_atual == "texto" else self.prompt_imagem_atual
        caixa_prompt.delete("1.0", "end")
        caixa_prompt.insert("1.0", prompt)

    def _salvar_prompt_do_livro_atual(self):
        nome_livro = self._nome_livro_selecionado()
        if not nome_livro:
            messagebox.showwarning("Livro não selecionado", "Selecione um PDF antes de associar um prompt.")
            return

        self._sincronizar_prompt_em_memoria()
        prompt = self.prompt_texto_atual if self.modo_atual == "texto" else self.prompt_imagem_atual
        if not prompt.strip():
            messagebox.showwarning("Prompt vazio", "Escreva um prompt antes de associá-lo ao livro.")
            return

        try:
            self._salvar_prompt_associado(nome_livro, self.modo_atual, prompt)
        except OSError as erro:
            messagebox.showerror("Erro ao salvar prompt", str(erro))
            return
        if self.modo_atual == "imagem":
            self.opcao_prompt_glossario_ativa = False

        messagebox.showinfo(
            "Prompt associado",
            f"Prompt do modo {self.modo_atual} salvo para o livro:\n{nome_livro}",
        )

    def _abrir_seletor_prompts(self):
        nomes_livros = self._listar_livros_com_prompts(self.modo_atual)
        if not nomes_livros:
            messagebox.showinfo("Nenhum prompt salvo", f"Não há prompts salvos para o modo {self.modo_atual}.")
            return
        JanelaSelecionarPrompt(self, nomes_livros, self._aplicar_prompt_salvo)

    def _aplicar_prompt_salvo(self, nome_livro: str):
        prompt = self._obter_prompt_associado(nome_livro, self.modo_atual)
        if prompt is None:
            messagebox.showwarning("Prompt não encontrado", f"Não há prompt salvo para '{nome_livro}'.")
            return

        self._sincronizar_prompt_em_memoria()
        if self.modo_atual == "texto":
            self.prompt_texto_atual = prompt
        else:
            self.prompt_imagem_atual = prompt
            self.opcao_prompt_glossario_ativa = self._eh_opcao_prompt_glossario(nome_livro)
        self.txt_prompt.delete("1.0", "end")
        self.txt_prompt.insert("1.0", prompt)

    def _alternar_tema(self):
        self.tema_atual = "light" if self.tema_atual == "dark" else "dark"
        ctk.set_appearance_mode(self.tema_atual)
        texto_tema = "🌙 Tema escuro" if self.tema_atual == "light" else "☀️ Tema claro"
        self.btn_tema.configure(text=texto_tema)
        self._salvar_ini()

    def _ao_alternar_modo_switch(self):
        """Alterna entre Modo Imagem (PNG) e Modo Texto (.txt Original + PT-BR) trocando o prompt exibido."""
        self._sincronizar_prompt_em_memoria()

        if self.var_switch_texto.get() == 1:
            self.modo_atual = "texto"
            self.lbl_modo_ativo.configure(
                text="📝 Modo Ativo: Extrair Texto (.txt Original + PT-BR)",
                text_color=COR_TEXTO_VERDE,
            )
            self.lbl_titulo_prompt.configure(text="Prompt de Extração e Tradução em Texto (.txt):")
            prompt_exibir = self.prompt_texto_atual
        else:
            self.modo_atual = "imagem"
            self.lbl_modo_ativo.configure(
                text="🖼️ Modo Ativo: Gerar Páginas Traduzidas (Imagem PNG)",
                text_color=COR_TEXTO_AZUL,
            )
            self.lbl_titulo_prompt.configure(text="Prompt de Tradução Visual (Imagem):")
            prompt_exibir = self.prompt_imagem_atual

        self.txt_prompt.delete("1.0", "end")
        self.txt_prompt.insert("1.0", prompt_exibir)
        variavel_nome = self.__dict__.get("var_nome_pdf")
        if variavel_nome is not None:
            self._carregar_prompt_para_livro(variavel_nome.get())
        self._salvar_ini()

    def _definir_todas_paginas(self):
        self.entry_paginas.delete(0, "end")
        self.entry_paginas.insert(0, "todas")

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
        except (RuntimeError, ValueError, OSError) as e:
            self.total_paginas_pdf_atual = 0
            self.lbl_info_paginas_pdf.configure(text=f"Erro ao ler páginas do PDF: {e}")
            self._atualizar_contadores_progresso(pdf_path.stem, 0)

    def _ao_selecionar_pdf_dropdown(self, nome_selecionado: str):
        self._atualizar_contagem_paginas_pdf(nome_selecionado)
        self._carregar_prompt_para_livro(nome_selecionado)

    def _abrir_janela_traduzidos(self):
        JanelaLivrosTraduzidos(self, self.pasta_saida)

    def _verificar_pdf_na_pasta(self):
        self.pdfs_disponiveis = sorted(self.pasta_pdf.glob(PADRAO_GLOB_PDF))
        qtd = len(self.pdfs_disponiveis)

        if qtd == 0:
            self.dropdown_pdf.grid_remove()
            self.entry_pdf.grid(row=0, column=1, padx=5, pady=(10, 4), sticky="ew")
            self.var_nome_pdf.set("Nenhum PDF encontrado na pasta")
            self.btn_iniciar.configure(state="disabled")
            self.lbl_status.configure(text="Selecione um arquivo PDF para habilitar o início.")
            self._atualizar_contagem_paginas_pdf("")
            self.log(f"Pasta '{self.pasta_pdf.name}' está vazia. Clique em 'Selecionar PDF...' para importar um arquivo.")
        elif qtd == 1:
            self.dropdown_pdf.grid_remove()
            self.entry_pdf.grid(row=0, column=1, padx=5, pady=(10, 4), sticky="ew")
            nome_unico = self.pdfs_disponiveis[0].name
            self.var_nome_pdf.set(nome_unico)
            self._atualizar_contagem_paginas_pdf(nome_unico)
            self._carregar_prompt_para_livro(nome_unico)
            self.btn_iniciar.configure(state="normal")
            self.lbl_status.configure(text=f"Pronto para iniciar ({self.total_paginas_pdf_atual} páginas detectadas).")
            self.log(f"PDF detectado em '{self.pasta_pdf.name}': {nome_unico} ({self.total_paginas_pdf_atual} páginas)")
        else:
            self.entry_pdf.grid_remove()
            nomes = [p.name for p in self.pdfs_disponiveis]
            self.dropdown_pdf.configure(values=nomes)
            if self.var_nome_pdf.get() not in nomes:
                self.var_nome_pdf.set(nomes[0])
            self.dropdown_pdf.grid(row=0, column=1, padx=5, pady=(10, 4), sticky="ew")
            self._atualizar_contagem_paginas_pdf(self.var_nome_pdf.get())
            self._carregar_prompt_para_livro(self.var_nome_pdf.get())
            self.btn_iniciar.configure(state="normal")
            self.lbl_status.configure(text=f"{qtd} PDFs encontrados. Escolha 1 no menu acima para iniciar.")
            self.log(f"{qtd} PDFs encontrados em '{self.pasta_pdf.name}'. Selecione qual deseja processar no dropdown.")

    def _escolher_e_copiar_pdf(self):
        caminho_origem = filedialog.askopenfilename(
            title="Selecione o arquivo PDF do livro",
            filetypes=[("Arquivos PDF", PADRAO_GLOB_PDF)]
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
            self._carregar_prompt_para_livro(origem.name)
        except OSError as e:
            self.log(f"[ERRO] Não foi possível copiar o PDF: {e}")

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
        timestamp = datetime.now().strftime("%d/%m/%y|%H:%M:%S")
        linhas = texto.strip("\n").splitlines() or [""]
        texto_tela = "\n".join(f"{timestamp} - {linha}" for linha in linhas)

        def _append():
            self.console.configure(state="normal")
            self.console.insert("end", texto_tela + "\n")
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
        if self._operacao_em_andamento():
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
        self._operacao_ativa = True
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
            self._operacao_ativa = False
            self.btn_escolher_pdf.configure(state="normal")
            self.dropdown_pdf.configure(state="normal")
            self.switch_modo.configure(state="normal")
            self.btn_funcoes_texto.configure(state="normal")
            self.btn_confirmar_login.configure(state="disabled")
            self.btn_parar.configure(state="disabled")
            self._verificar_pdf_na_pasta()
        self.after(0, _reset)

    def _abrir_funcoes_texto(self):
        if self._operacao_em_andamento():
            messagebox.showwarning("Processo em andamento", "Aguarde o processo atual terminar antes de abrir as funções de texto.")
            return
        JanelaFuncoesTexto(
            self,
            self._selecionar_e_reordenar_txt,
            self._iniciar_analise_terminologia,
        )

    def _abrir_modal_reprocessar_pdf(self):
        JanelaReprocessarPDF(self, self._selecionar_e_reprocessar_pdf)
