import contextlib
import re
import shutil
import threading
from pathlib import Path
from tkinter import filedialog, messagebox

from PIL import Image, ImageOps
import pymupdf as fitz

from tradutor_rpg_constants import (

    EXTENSOES_IMAGEM,

    EXTENSOES_IMAGEM_A4,

    PADRAO_GLOB_PDF,

    SUFIXO_TXT_ORIGINAL,

    SUFIXO_TXT_PTBR,

)

from tradutor_rpg_dialogs import JanelaLivrosTraduzidos, JanelaReprocessarPDF


class PDFOperationsMixin:
    def _chave_ordenacao_natural(self, caminho: Path):
        """Ordena nomes com números de forma natural (ex.: pagina-2 antes de pagina-10)."""
        return [int(parte) if parte.isdigit() else parte.lower() for parte in re.split(r"(\d+)", caminho.name)]

    def _selecionar_pasta_e_gerar_pdf_a4(self):
        """Seleciona imagens, solicita o tamanho alvo e gera um PDF A4."""
        pasta_escolhida = filedialog.askdirectory(
            title="Selecione a pasta contendo as imagens para gerar o PDF A4",
            initialdir=str(self.pasta_saida),
        )
        if not pasta_escolhida:
            return

        pasta_alvo = Path(pasta_escolhida)
        imagens = sorted(
            [arq for arq in pasta_alvo.iterdir() if arq.is_file() and arq.suffix.lower() in EXTENSOES_IMAGEM_A4],
            key=self._chave_ordenacao_natural,
        )

        if not imagens:
            messagebox.showwarning(
                "Nenhuma imagem encontrada",
                f"A pasta '{pasta_alvo.name}' não possui arquivos de imagem (.png, .jpg, .webp).",
            )
            self.log(f"[AVISO] Nenhuma imagem encontrada em '{pasta_alvo}'.")
            return

        JanelaReprocessarPDF(
            self,
            lambda largura, altura, cor: self._iniciar_geracao_pdf_a4(
                imagens, pasta_alvo, largura, altura, cor
            ),
            titulo="Ajustar imagens e gerar PDF A4",
            texto_botao="Gerar PDF A4",
        )

    def _iniciar_geracao_pdf_a4(
        self, imagens: list[Path], pasta_alvo: Path, largura: int, altura: int, cor_fundo: str
    ):
        nome_limpo = re.sub(r"\(traduzido\)$", "", pasta_alvo.name.rstrip(), flags=re.IGNORECASE).strip() or pasta_alvo.name
        destino_pdf = pasta_alvo / f"{nome_limpo}_A4.pdf"

        self.btn_gerar_pdf_a4.configure(state="disabled")
        threading.Thread(
            target=self._executar_geracao_pdf_a4,
            args=(imagens, destino_pdf, (largura, altura), cor_fundo),
            daemon=True,
        ).start()

    def _executar_geracao_pdf_a4(
        self,
        imagens: list[Path],
        destino_pdf: Path,
        tamanho_alvo: tuple[int, int] = (1664, 2352),
        cor_fundo: str = "white",
    ):
        """Ajusta imagens que diferem do tamanho alvo e monta um PDF A4 sem bordas."""
        sucesso = False
        try:
            total = len(imagens)
            largura_alvo, altura_alvo = tamanho_alvo
            pasta_ajustados = destino_pdf.parent / f"{destino_pdf.parent.name}_ajustados"
            imagens_para_pdf: list[Path] = []
            total_ajustadas = 0

            for idx, img_path in enumerate(imagens, start=1):
                with Image.open(img_path) as img:
                    if img.size != tamanho_alvo:
                        pasta_ajustados.mkdir(parents=True, exist_ok=True)
                        destino_img = pasta_ajustados / f"{img_path.stem}.png"
                        ajustada = ImageOps.pad(
                            img,
                            tamanho_alvo,
                            method=Image.Resampling.LANCZOS,
                            color=cor_fundo,
                        )
                        ajustada.save(destino_img, format="PNG")
                        imagens_para_pdf.append(destino_img)
                        total_ajustadas += 1
                    else:
                        imagens_para_pdf.append(img_path)
                self.atualizar_status(
                    f"Verificando imagens: {idx}/{total}...",
                    (idx / total) * 0.5,
                )

            if total_ajustadas:
                self.log(
                    f"\n[AJUSTE IMAGENS] {total_ajustadas}/{total} imagem(ns) "
                    f"ajustada(s) para {largura_alvo}x{altura_alvo} em '{pasta_ajustados.name}'."
                )
            else:
                self.log(f"\n[AJUSTE IMAGENS] Todas as {total} imagens já estão em {largura_alvo}x{altura_alvo}.")

            self.log(f"\n[PDF A4] Montando '{destino_pdf.name}' com {total} página(s)...")
            self.atualizar_status("Gerando PDF A4...", 0.5)

            largura_a4, altura_a4 = fitz.paper_size("a4")  # 595 x 842 pontos
            retangulo_a4 = fitz.Rect(0, 0, largura_a4, altura_a4)
            largura_px, altura_px = 1654, 2339  # A4 exato em 200 DPI
            doc_saida = fitz.open()

            for idx, img_path in enumerate(imagens_para_pdf, start=1):
                pix_origem = fitz.Pixmap(str(img_path))
                if pix_origem.alpha:
                    pix_origem = fitz.Pixmap(fitz.csRGB, pix_origem)

                pix_a4 = fitz.Pixmap(pix_origem, largura_px, altura_px)
                pagina = doc_saida.new_page(width=largura_a4, height=altura_a4)
                pagina.insert_image(retangulo_a4, pixmap=pix_a4)

                pix_a4 = None
                pix_origem = None
                self.atualizar_status(f"Montando PDF A4: página {idx}/{total}...", 0.5 + (idx / total) * 0.5)

            doc_saida.save(str(destino_pdf), garbage=4, deflate=True)
            doc_saida.close()

            sucesso = True
            self.log(f"[PDF A4] Concluído! Arquivo salvo em:\n  -> {destino_pdf}")
            self.atualizar_status(f"PDF A4 gerado com sucesso ({total} páginas)!", 1.0)
            self.after(
                0,
                lambda: messagebox.showinfo(
                    "PDF A4 Gerado",
                    f"PDF criado com sucesso ({total} páginas A4):\n\n{destino_pdf}",
                ),
            )
        except (RuntimeError, ValueError, OSError) as e:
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

    @staticmethod
    def _cabecalho_pagina(nome_pagina: str) -> str:
        return f"{'=' * 50}\nPÁGINA: {nome_pagina}\n{'=' * 50}\n"

    @staticmethod
    def _eh_separador(linha: str) -> bool:
        s = linha.strip()
        return len(s) >= 20 and set(s) == {"="}

    def _eh_cabecalho_pagina(self, linhas: list[str], i: int) -> bool:
        return (
            i + 2 < len(linhas)
            and self._eh_separador(linhas[i])
            and linhas[i + 1].strip().startswith("PÁGINA:")
            and self._eh_separador(linhas[i + 2])
        )

    def _parsear_blocos_pagina(self, conteudo: str) -> list[tuple[str, str]]:
        """Retorna [(nome_da_pagina, corpo)] na ordem do arquivo (parser linear, sem regex)."""
        linhas = conteudo.splitlines()
        blocos: list[tuple[str, str]] = []
        nome: str | None = None
        corpo: list[str] = []
        i = 0
        while i < len(linhas):
            if self._eh_cabecalho_pagina(linhas, i):
                if nome is not None:
                    blocos.append((nome, "\n".join(corpo).strip()))
                nome = linhas[i + 1].split(":", 1)[1].strip()
                corpo = []
                i += 3
                continue
            if nome is not None:
                corpo.append(linhas[i])
            i += 1
        if nome is not None:
            blocos.append((nome, "\n".join(corpo).strip()))
        return blocos

    def _parsear_blocos_txt(self, arquivo_txt: Path) -> tuple[dict[str, tuple[tuple[int, str], str]], int]:
        """Lê um arquivo .txt extraído e retorna (dict_blocos_unicos, total_blocos_lidos)."""
        conteudo = arquivo_txt.read_text(encoding="utf-8")
        blocos_lidos = self._parsear_blocos_pagina(conteudo)
        blocos_unicos: dict[str, tuple[tuple[int, str], str]] = {}

        # Deduplica mantendo a versão mais recente caso uma página tenha sido reprocessada
        for nome_pag, corpo in blocos_lidos:
            chave_ordem = self._extrair_numero_pagina_bloco(nome_pag)
            blocos_unicos[nome_pag] = (chave_ordem, f"{self._cabecalho_pagina(nome_pag)}{corpo}\n")

        return blocos_unicos, len(blocos_lidos)

    def _salvar_blocos_ordenados_txt(self, arquivo_txt: Path, blocos_unicos: dict[str, tuple[tuple[int, str], str]]):
        """Cria backup .bak.txt e grava os blocos ordenados numericamente no arquivo."""
        blocos_ordenados = sorted(blocos_unicos.values(), key=lambda item: item[0])
        backup_path = arquivo_txt.with_suffix(".bak.txt")
        shutil.copy2(arquivo_txt, backup_path)
        texto_final = "\n" + "\n".join(bloco for _, bloco in blocos_ordenados)
        arquivo_txt.write_text(texto_final, encoding="utf-8")
        return len(blocos_ordenados), backup_path

    @staticmethod
    def _localizar_par_txt(arquivo_txt: Path) -> tuple[Path | None, Path | None]:
        """Retorna (par_org, par_ptbr) existentes na mesma pasta; o arquivo escolhido conta como um dos lados."""
        nome = arquivo_txt.name
        if nome.endswith(SUFIXO_TXT_PTBR):
            candidato = arquivo_txt.with_name(nome.removesuffix(SUFIXO_TXT_PTBR) + SUFIXO_TXT_ORIGINAL)
            return (candidato if candidato.exists() else None), arquivo_txt
        if nome.endswith(SUFIXO_TXT_ORIGINAL):
            candidato = arquivo_txt.with_name(nome.removesuffix(SUFIXO_TXT_ORIGINAL) + SUFIXO_TXT_PTBR)
            return arquivo_txt, (candidato if candidato.exists() else None)
        return None, None

    def _sincronizar_paginas_ilustrativas(self, blocos_org: dict, blocos_ptbr: dict) -> int:
        """Cria no -ptbr os blocos de páginas de arte/sem texto que existem no -org. Retorna quantos foram criados."""
        sincronizadas = 0
        for nome_pag, (chave_ordem, _) in blocos_org.items():
            if nome_pag not in blocos_ptbr:
                blocos_ptbr[nome_pag] = (
                    chave_ordem,
                    f"{self._cabecalho_pagina(nome_pag)}[Página ilustrativa / sem texto para tradução]\n",
                )
                sincronizadas += 1
        return sincronizadas

    def _reordenar_par_txt(
        self, par_org: Path, par_ptbr: Path, arquivo_txt: Path, blocos_alvo: dict, total_lidos: int
    ) -> tuple[int, Path, int, int]:
        """Reordena e sincroniza o par -org/-ptbr. Retorna (total_pags, backup, duplicadas, sincronizadas)."""
        duplicadas_removidas = total_lidos - len(blocos_alvo)  # antes da sincronização alterar blocos_alvo
        blocos_org = blocos_alvo if par_org == arquivo_txt else self._parsear_blocos_txt(par_org)[0]
        blocos_ptbr = blocos_alvo if par_ptbr == arquivo_txt else self._parsear_blocos_txt(par_ptbr)[0]
        sincronizadas = self._sincronizar_paginas_ilustrativas(blocos_org, blocos_ptbr)

        qtd_org, _ = self._salvar_blocos_ordenados_txt(par_org, blocos_org)
        qtd_ptbr, backup_path = self._salvar_blocos_ordenados_txt(par_ptbr, blocos_ptbr)

        self.log(
            f"\n[REORDENAR TXT] Par sincronizado e reordenado: '{par_org.name}' ({qtd_org} págs) "
            f"e '{par_ptbr.name}' ({qtd_ptbr} págs)."
        )
        if sincronizadas > 0:
            self.log(f"  -> {sincronizadas} página(s) ilustrativa(s) sincronizada(s) no '{par_ptbr.name}'.")
        self.log("  -> Backups salvos com sufixo .bak.txt")
        return qtd_ptbr, backup_path, duplicadas_removidas, sincronizadas

    def _reordenar_arquivo_unico_txt(
        self, arquivo_txt: Path, blocos_alvo: dict, total_lidos: int
    ) -> tuple[int, Path, int, int]:
        """Reordena apenas o arquivo escolhido (sem par). Retorna (total_pags, backup, duplicadas, 0)."""
        total_pags, backup_path = self._salvar_blocos_ordenados_txt(arquivo_txt, blocos_alvo)
        self.log(f"\n[REORDENAR TXT] '{arquivo_txt.name}' reordenado com sucesso: {total_pags} página(s).")
        self.log(f"  -> Backup salvo em: {backup_path.name}")
        return total_pags, backup_path, total_lidos - total_pags, 0

    def _selecionar_e_reordenar_txt(self):
        """Reordena numericamente o .txt selecionado e sincroniza/reordena automaticamente o par (-org / -ptbr)."""
        caminho_txt = filedialog.askopenfilename(
            title=f"Selecione o arquivo .txt ({SUFIXO_TXT_PTBR} ou {SUFIXO_TXT_ORIGINAL}) para reordenar",
            initialdir=str(self.pasta_saida),
            filetypes=[("Arquivos de Texto", "*.txt")],
        )
        if not caminho_txt:
            return

        arquivo_txt = Path(caminho_txt)
        try:
            blocos_alvo, total_lidos = self._parsear_blocos_txt(arquivo_txt)
            if not blocos_alvo:
                messagebox.showwarning(
                    "Formato não reconhecido",
                    f"Nenhum bloco no padrão 'PÁGINA: ...' foi encontrado em '{arquivo_txt.name}'.",
                )
                return

            par_org, par_ptbr = self._localizar_par_txt(arquivo_txt)
            if par_org and par_ptbr:
                resultado = self._reordenar_par_txt(par_org, par_ptbr, arquivo_txt, blocos_alvo, total_lidos)
            else:
                resultado = self._reordenar_arquivo_unico_txt(arquivo_txt, blocos_alvo, total_lidos)
            total_pags, backup_path, duplicadas_removidas, sincronizadas_ptbr = resultado

            self._atualizar_contadores_progresso()
            msg_dup = f"\nDuplicatas removidas: {duplicadas_removidas}" if duplicadas_removidas > 0 else ""
            msg_sync = (
                f"\nPáginas sem texto sincronizadas no {SUFIXO_TXT_PTBR}: {sincronizadas_ptbr}"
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
        except (OSError, ValueError) as e:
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
            self.pasta_saida / f"{nome_base}{SUFIXO_TXT_PTBR}",
            self.pasta_saida / f"{nome_base} (traduzido)" / f"{nome_base}{SUFIXO_TXT_PTBR}",
        ]
        for txt_ptbr in candidatos:
            if txt_ptbr.exists():
                with contextlib.suppress(OSError, ValueError):
                    conteudo = txt_ptbr.read_text(encoding="utf-8")
                    paginas_unicas.update(
                        nome
                        for linha in conteudo.splitlines()
                        if linha.startswith("PÁGINA:") and (nome := linha.partition(":")[2].strip())
                    )
        return len(paginas_unicas)

    def _contar_paginas_processadas_imagem(self, nome_base: str) -> int:
        """Conta quantas imagens traduzidas (_pt.*) já existem na pasta saída ou na subpasta arquivada."""
        imagens_unicas: set[str] = set()
        pastas = [
            self.pasta_saida,
            self.pasta_saida / f"{nome_base} (traduzido)",
        ]
        for pasta in pastas:
            if pasta.exists():
                for arq in pasta.glob(f"{nome_base}-pagina-*_pt.*"):
                    if arq.is_file() and arq.suffix.lower() in EXTENSOES_IMAGEM:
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
        except (RuntimeError, ValueError, OSError) as e:
            self.total_paginas_pdf_atual = 0
            self.lbl_info_paginas_pdf.configure(text=f"Erro ao ler páginas do PDF: {e}")
            self._atualizar_contadores_progresso(pdf_path.stem, 0)

    def _ao_selecionar_pdf_dropdown(self, nome_selecionado: str):
        self._atualizar_contagem_paginas_pdf(nome_selecionado)
        self._carregar_prompt_para_livro(nome_selecionado)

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
        self.pdfs_disponiveis = sorted(self.pasta_pdf.glob(PADRAO_GLOB_PDF))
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
            self.dropdown_pdf.grid(row=0, column=1, padx=5, pady=(10, 4))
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

    def _abrir_modal_reprocessar_pdf(self):
        JanelaReprocessarPDF(self, self._selecionar_e_reprocessar_pdf)

    def _selecionar_e_reprocessar_pdf(self, largura: int, altura: int, cor_fundo: str = "white"):
        caminho_pdf = filedialog.askopenfilename(
            title="Selecione o PDF para extrair, redimensionar e remontar",
            initialdir=str(self.pasta_pdf),
            filetypes=[("Arquivos PDF", PADRAO_GLOB_PDF)],
        )
        if not caminho_pdf:
            return

        pdf_origem = Path(caminho_pdf)
        self.btn_reprocessar_pdf.configure(state="disabled")
        threading.Thread(
            target=self._executar_reprocessamento_pdf,
            args=(pdf_origem, (largura, altura), cor_fundo),
            daemon=True,
        ).start()

    def _executar_reprocessamento_pdf(
        self, pdf_origem: Path, tamanho_alvo: tuple[int, int], cor_fundo: str = "white"
    ):
        """Extrai o PDF em imagens, aplica ImageOps.pad no tamanho alvo e remonta em um novo PDF A4."""
        sucesso = False
        try:
            largura, altura = tamanho_alvo
            pasta_temp = pdf_origem.parent / f"{pdf_origem.stem}_{largura}x{altura}"
            pasta_temp.mkdir(parents=True, exist_ok=True)
            destino_pdf = pdf_origem.parent / f"{pdf_origem.stem}_reprocessado.pdf"

            self.log(f"\n[REPROCESSAR PDF] Abrindo '{pdf_origem.name}' -> alvo {largura}x{altura} px ({cor_fundo})...")
            doc_origem = fitz.open(pdf_origem)
            total = len(doc_origem)
            digitos = max(3, len(str(total)))
            imagens_ajustadas: list[Path] = []

            for i, pagina in enumerate(doc_origem, start=1):
                pix = pagina.get_pixmap(dpi=200)
                img_pil = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                ajustada = ImageOps.pad(img_pil, tamanho_alvo, method=Image.Resampling.LANCZOS, color=cor_fundo)

                caminho_img = pasta_temp / f"{pdf_origem.stem}-pagina-{i:0{digitos}d}.png"
                ajustada.save(caminho_img, format="PNG")
                imagens_ajustadas.append(caminho_img)
                pix = None

                self.atualizar_status(f"Reprocessando pág. {i}/{total} ({largura}x{altura})...", (i / total) * 0.7)

            doc_origem.close()

            largura_a4, altura_a4 = fitz.paper_size("a4")
            retangulo_a4 = fitz.Rect(0, 0, largura_a4, altura_a4)
            doc_saida = fitz.open()

            for idx, img_path in enumerate(imagens_ajustadas, start=1):
                pix_origem = fitz.Pixmap(str(img_path))
                if pix_origem.alpha:
                    pix_origem = fitz.Pixmap(fitz.csRGB, pix_origem)
                pagina_nova = doc_saida.new_page(width=largura_a4, height=altura_a4)
                pagina_nova.insert_image(retangulo_a4, pixmap=pix_origem)
                pix_origem = None

                self.atualizar_status(f"Remontando PDF: pág. {idx}/{total}...", 0.7 + (idx / total) * 0.3)

            doc_saida.save(str(destino_pdf), garbage=4, deflate=True)
            doc_saida.close()

            sucesso = True
            self.log(
                f"[REPROCESSAR PDF] Concluído!\n"
                f"  -> Imagens ({largura}x{altura}): {pasta_temp}\n"
                f"  -> Novo PDF: {destino_pdf}"
            )
            self.atualizar_status(f"PDF reprocessado ({total} páginas em {largura}x{altura})!", 1.0)
            self.after(
                0,
                lambda: messagebox.showinfo(
                    "PDF Reprocessado",
                    f"Concluído ({total} páginas em {largura}x{altura} px)!\n\n"
                    f"PDF: {destino_pdf}\nImagens: {pasta_temp}",
                ),
            )
        except (RuntimeError, ValueError, OSError) as e:
            self.log(f"[ERRO REPROCESSAR PDF] {e}")
            self.atualizar_status("Erro ao reprocessar PDF.")
            self.after(0, lambda err=e: messagebox.showerror("Erro ao reprocessar PDF", str(err)))
        finally:
            self._tocar_alerta_sonoro(tipo="sucesso" if sucesso else "alerta")
            self.after(0, lambda: self.btn_reprocessar_pdf.configure(state="normal"))
