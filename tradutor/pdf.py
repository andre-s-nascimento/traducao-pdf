"""Extração de páginas, seleção de intervalos, PDF A4 e reprocessamento."""

import re
import threading
from pathlib import Path
from tkinter import filedialog, messagebox

import pymupdf as fitz  # PyMuPDF
from PIL import Image, ImageOps

from tradutor.constantes import EXTENSOES_IMAGEM_A4, PADRAO_GLOB_PDF
from tradutor.persistencia import destino_atomico
from tradutor.ui.janelas import JanelaReprocessarPDF


class PdfMixin:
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

            with destino_atomico(destino_pdf) as temporario:
                doc_saida.save(str(temporario), garbage=4, deflate=True)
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

    def _extrair_paginas_do_pdf(self, pdf_path: Path) -> list[Path] | None:
        """Extrai o livro inteiro. Retorna None se interrompido: uma lista parcial nunca representa a obra."""
        self.log(f"\nConvertendo PDF: {pdf_path.name}...")
        novas = 0
        paginas_do_livro = []

        with fitz.open(pdf_path) as doc:
            total = len(doc)
            digitos = max(3, len(str(total)))

            for i, page in enumerate(doc, start=1):
                if not self.rodando:
                    self.log(f"  -> Extração interrompida na página {i}/{total}.")
                    return None
                nome_img = f"{pdf_path.stem}-pagina-{i:0{digitos}d}.jpg"
                destino_img = self.pasta_entrada / nome_img
                paginas_do_livro.append(destino_img)

                if not destino_img.exists():
                    pix = page.get_pixmap(dpi=200)
                    with destino_atomico(destino_img) as temporario:
                        pix.save(str(temporario), output="jpeg", jpg_quality=95)
                    novas += 1
                    self.atualizar_status(f"Extraindo PDF: página {i}/{total}", i / total)

        self.log(f"  -> {novas} novas páginas extraídas (Total do livro: {total}).")
        return paginas_do_livro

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
        except (RuntimeError, ValueError, OSError):
            return False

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

            with destino_atomico(destino_pdf) as temporario:
                doc_saida.save(str(temporario), garbage=4, deflate=True)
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
