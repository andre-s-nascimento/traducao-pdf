import os
import subprocess
import sys
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

from tradutor_rpg_constants import (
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
            fg_color="#455a64",
            hover_color="#263238",
            command=lambda: self._abrir_no_explorador(self.pasta_saida),
        ).pack(side="right")

        scroll_frame = ctk.CTkScrollableFrame(self, width=580, height=310)
        scroll_frame.pack(fill="both", expand=True, padx=20, pady=(5, 15))

        pastas_obras = sorted([p for p in self.pasta_saida.iterdir() if p.is_dir()])

        if not pastas_obras:
            ctk.CTkLabel(
                scroll_frame,
                text="Nenhuma obra concluída encontrada ainda.",
                text_color="#a0a0a0",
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
            text="Pesquisar prompt pelo nome do livro:",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(fill="x", padx=16, pady=(16, 8))

        self.entry_busca = ctk.CTkEntry(self, placeholder_text="Digite o nome do livro...")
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
            fg_color="#00838f",
            hover_color="#006064",
            command=self._confirmar,
        ).pack(side="left", padx=6)

        ctk.CTkButton(
            frame_btns,
            text="Cancelar",
            width=90,
            fg_color="#455a64",
            hover_color="#263238",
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
