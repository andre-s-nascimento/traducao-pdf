"""Janelas secundárias (modais)."""

import os
import subprocess
import sys
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

from tradutor.constantes import (
    COR_BOTAO_AZUL,
    COR_BOTAO_AZUL_HOVER,
    COR_BOTAO_CIANO,
    COR_BOTAO_CIANO_HOVER,
    COR_BOTAO_SECUNDARIO,
    COR_BOTAO_SECUNDARIO_HOVER,
    COR_BOTAO_TEAL,
    COR_BOTAO_TEAL_HOVER,
    COR_TEXTO_AZUL,
    COR_TEXTO_SECUNDARIO,
    EXTENSOES_IMAGEM,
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
        except OSError as e:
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
            fg_color=COR_BOTAO_SECUNDARIO,
            hover_color=COR_BOTAO_SECUNDARIO_HOVER,
            command=lambda: self._abrir_no_explorador(self.pasta_saida),
        ).pack(side="right")

        scroll_frame = ctk.CTkScrollableFrame(self, width=580, height=310)
        scroll_frame.pack(fill="both", expand=True, padx=20, pady=(5, 15))

        pastas_obras = sorted([p for p in self.pasta_saida.iterdir() if p.is_dir()])

        if not pastas_obras:
            ctk.CTkLabel(
                scroll_frame,
                text="Nenhuma obra concluída encontrada ainda.",
                text_color=COR_TEXTO_SECUNDARIO,
                font=ctk.CTkFont(size=13),
            ).pack(pady=40)
            return

        for pasta in pastas_obras:
            qtd_imagens = sum(1 for f in pasta.iterdir() if f.is_file() and f.suffix.lower() in EXTENSOES_IMAGEM)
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
                text_color=COR_TEXTO_AZUL,
                font=ctk.CTkFont(size=11),
                anchor="w",
            ).pack(fill="x")

            ctk.CTkButton(
                card,
                text="📂 Abrir Pasta",
                width=115,
                fg_color=COR_BOTAO_AZUL,
                hover_color=COR_BOTAO_AZUL_HOVER,
                command=lambda p=pasta: self._abrir_no_explorador(p),
            ).pack(side="right", padx=12, pady=8)


class JanelaSelecionarPrompt(ctk.CTkToplevel):
    """Modal pesquisável para selecionar um prompt salvo pelo nome do livro."""

    def __init__(self, parent, nomes_livros: list[str], callback_selecionar):
        super().__init__(parent)
        self.title("Selecionar prompt salvo")
        self.geometry("460x480")
        self.minsize(380, 320)
        self.callback_selecionar = callback_selecionar
        self.nomes_livros = nomes_livros

        self.transient(parent)
        self.grab_set()

        ctk.CTkLabel(
            self,
            text="Pesquisar prompt pelo nome do livro ou da opção:",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(fill="x", padx=16, pady=(16, 8))

        self.entry_busca = ctk.CTkEntry(self, placeholder_text="Digite o nome do livro ou da opção...")
        self.entry_busca.pack(fill="x", padx=16, pady=(0, 10))
        self.entry_busca.bind("<KeyRelease>", self._ao_pesquisar)

        self.lista_livros = ctk.CTkScrollableFrame(self, label_text="Prompts salvos")
        self.lista_livros.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self._renderizar_lista(nomes_livros)

    def _ao_pesquisar(self, _evento=None):
        consulta = self.entry_busca.get().strip().casefold()
        correspondencias = [nome for nome in self.nomes_livros if consulta in nome.casefold()]
        self._renderizar_lista(correspondencias)

    def _renderizar_lista(self, nomes_livros: list[str]):
        for widget in self.lista_livros.winfo_children():
            widget.destroy()

        if not nomes_livros:
            ctk.CTkLabel(self.lista_livros, text="Nenhum prompt encontrado.").pack(pady=18)
            return

        for nome_livro in nomes_livros:
            ctk.CTkButton(
                self.lista_livros,
                text=nome_livro,
                anchor="w",
                command=lambda nome=nome_livro: self._selecionar(nome),
            ).pack(fill="x", padx=5, pady=4)

    def _selecionar(self, nome_livro: str):
        self.destroy()
        self.callback_selecionar(nome_livro)


class JanelaFuncoesTexto(ctk.CTkToplevel):
    """Modal com as ferramentas disponíveis para arquivos de texto."""

    def __init__(self, parent, callback_reordenar, callback_analisar):
        super().__init__(parent)
        self.title("Funções de texto")
        self.geometry("420x230")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        ctk.CTkLabel(
            self,
            text="Escolha uma função para os arquivos de texto:",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(fill="x", padx=20, pady=(20, 12))

        ctk.CTkButton(
            self,
            text="Reorganizar páginas",
            command=lambda: self._executar(callback_reordenar),
        ).pack(fill="x", padx=24, pady=6)

        ctk.CTkButton(
            self,
            text="Criar/continuar Rosetta Stone",
            fg_color=COR_BOTAO_TEAL,
            hover_color=COR_BOTAO_TEAL_HOVER,
            command=lambda: self._executar(callback_analisar),
        ).pack(fill="x", padx=24, pady=6)

        ctk.CTkButton(self, text="Fechar", fg_color=COR_BOTAO_SECUNDARIO, command=self.destroy).pack(
            anchor="e", padx=24, pady=(8, 14)
        )

    def _executar(self, callback):
        self.destroy()
        callback()


class JanelaRevisarGlossario(ctk.CTkToplevel):
    """Permite revisar e editar os termos sugeridos antes de salvá-los no prompt visual."""

    def __init__(self, parent, nome_livro: str, sugestoes: str, callback_salvar):
        super().__init__(parent)
        self.title(f"Revisar glossário — {nome_livro}")
        self.geometry("760x620")
        self.minsize(580, 420)
        self.transient(parent)
        self.grab_set()
        self.nome_livro = nome_livro
        self.callback_salvar = callback_salvar

        ctk.CTkLabel(
            self,
            text=(
                f"Revise as sugestões de termos para {nome_livro}.\n"
                f"Será salva como opção: Glossário para imagem do livro {nome_livro}.\n"
                "O prompt de imagem atual não será alterado."
            ),
            font=ctk.CTkFont(size=14, weight="bold"),
            anchor="w",
            justify="left",
        ).pack(fill="x", padx=18, pady=(16, 8))

        self.txt_sugestoes = ctk.CTkTextbox(self, wrap="word")
        self.txt_sugestoes.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        self.txt_sugestoes.insert("1.0", sugestoes)

        botoes = ctk.CTkFrame(self, fg_color="transparent")
        botoes.pack(fill="x", padx=18, pady=(0, 16))
        ctk.CTkButton(
            botoes,
            text="Salvar opção de glossário",
            width=210,
            fg_color=COR_BOTAO_TEAL,
            hover_color=COR_BOTAO_TEAL_HOVER,
            command=self._confirmar,
        ).pack(side="right", padx=(6, 0))
        ctk.CTkButton(
            botoes, text="Cancelar", width=100, fg_color=COR_BOTAO_SECUNDARIO, command=self.destroy
        ).pack(side="right")

    def _confirmar(self):
        sugestoes = self.txt_sugestoes.get("1.0", "end").strip()
        if not sugestoes:
            messagebox.showwarning("Glossário vazio", "Revise ou insira termos antes de aplicar.")
            return
        self.destroy()
        self.callback_salvar(self.nome_livro, sugestoes)


class JanelaReprocessarPDF(ctk.CTkToplevel):
    """Modal para informar dimensões alvo e cor de preenchimento das imagens."""

    def __init__(
        self,
        parent,
        callback_confirmar,
        titulo="Reprocessar PDF",
        texto_botao="Selecionar PDF e Reprocessar",
    ):
        super().__init__(parent)
        self.title(titulo)
        self.geometry("390x235")
        self.resizable(False, False)
        self.callback_confirmar = callback_confirmar

        self.transient(parent)
        self.grab_set()

        ctk.CTkLabel(
            self,
            text="Tamanho alvo das imagens (px):",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(pady=(18, 10))

        frame_dim = ctk.CTkFrame(self, fg_color="transparent")
        frame_dim.pack(pady=4)

        ctk.CTkLabel(frame_dim, text="Largura:").grid(row=0, column=0, padx=(0, 6))
        self.entry_largura = ctk.CTkEntry(frame_dim, width=90)
        self.entry_largura.insert(0, "1664")
        self.entry_largura.grid(row=0, column=1, padx=(0, 16))

        ctk.CTkLabel(frame_dim, text="Altura:").grid(row=0, column=2, padx=(0, 6))
        self.entry_altura = ctk.CTkEntry(frame_dim, width=90)
        self.entry_altura.insert(0, "2352")
        self.entry_altura.grid(row=0, column=3)

        frame_cor = ctk.CTkFrame(self, fg_color="transparent")
        frame_cor.pack(pady=10)
        ctk.CTkLabel(frame_cor, text="Cor de preenchimento (pad):").pack(side="left", padx=(0, 8))
        self.var_cor = ctk.StringVar(value="Branco")
        ctk.CTkOptionMenu(
            frame_cor,
            variable=self.var_cor,
            values=["Branco", "Preto"],
            width=100,
        ).pack(side="left")

        frame_btns = ctk.CTkFrame(self, fg_color="transparent")
        frame_btns.pack(pady=(14, 10))

        ctk.CTkButton(
            frame_btns,
            text=texto_botao,
            width=205,
            fg_color=COR_BOTAO_CIANO,
            hover_color=COR_BOTAO_CIANO_HOVER,
            command=self._confirmar,
        ).pack(side="left", padx=6)

        ctk.CTkButton(
            frame_btns,
            text="Cancelar",
            width=90,
            fg_color=COR_BOTAO_SECUNDARIO,
            hover_color=COR_BOTAO_SECUNDARIO_HOVER,
            command=self.destroy,
        ).pack(side="left", padx=6)

    def _confirmar(self):
        try:
            largura = int(self.entry_largura.get().strip())
            altura = int(self.entry_altura.get().strip())
            if largura <= 0 or altura <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Dimensões inválidas", "Informe números inteiros positivos para largura e altura.")
            return

        cor_fundo = "white" if self.var_cor.get() == "Branco" else "black"
        self.destroy()
        self.callback_confirmar(largura, altura, cor_fundo)
