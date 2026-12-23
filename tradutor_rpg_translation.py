import base64
import contextlib
import random
import re
import shutil
import time
from pathlib import Path

import pymupdf as fitz
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from tradutor_rpg_constants import (

    EXTENSOES_TRADUZIDAS,

    PROMPT_IMAGEM_PADRAO,

    SELETOR_IMAGENS_GERADAS,

    SELETOR_INPUT_ARQUIVO,

    SELETOR_RESPOSTA_MODELO,

    SUFIXO_TXT_ORIGINAL,

    SUFIXO_TXT_PTBR,

    URL_GEMINI,

)


class TranslationWorkflowMixin:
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
                self.pasta_saida / f"{pdf_path.stem}{SUFIXO_TXT_PTBR}",
                pasta_arquivada / f"{pdf_path.stem}{SUFIXO_TXT_PTBR}",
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
            for ext in EXTENSOES_TRADUZIDAS:
                img_traduzida = self.pasta_saida / f"{img_orig.stem}_pt{ext}"
                if img_traduzida.exists():
                    shutil.move(str(img_traduzida), str(pasta_destino_imagens / img_traduzida.name))
                    movidas += 1

        for sufixo_txt in (SUFIXO_TXT_ORIGINAL, SUFIXO_TXT_PTBR):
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
        except (RuntimeError, ValueError, OSError):
            return False

    def _tratar_pagina_em_branco(self, pdf_path: Path, arquivo: Path, destino: Path, modo: str, motivo: str):
        """Registra/preserva a folha em branco conforme o modo ativo ('imagem' ou 'texto') e avança."""
        if modo == "texto":
            cabecalho = f"\n{'=' * 50}\nPÁGINA: {arquivo.name}\n{'=' * 50}\n[PÁGINA EM BRANCO]\n"
            for sufixo in (SUFIXO_TXT_ORIGINAL, SUFIXO_TXT_PTBR):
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
        with contextlib.suppress(PlaywrightError):
            ultima_resposta = page.locator(SELETOR_RESPOSTA_MODELO).last
            if ultima_resposta.count() > 0:
                texto = ultima_resposta.inner_text(timeout=2000).lower()
                return next((termo for termo in termos_limite if termo in texto), None)
        return None

    @staticmethod
    def _extrair_bloco_delimitado(texto: str, nome: str) -> str | None:
        """Extrai o conteúdo entre '=== NOME ===' e '=== FIM_NOME ===' (tolera espaços e caixa)."""
        ini = re.search(rf"\b{nome}[ \t]*=+", texto, re.IGNORECASE)
        fim = re.search(rf"FIM_{nome}[ \t]*=+", texto, re.IGNORECASE)
        if not ini or not fim or fim.start() < ini.end():
            return None
        return texto[ini.end():fim.start()].rstrip(" \t=").strip()

    def _salvar_textos_das_tags(self, texto_completo: str, pdf_path: Path, nome_pagina: str) -> bool:
        """Extrai blocos entre delimitadores e salva em -org.txt e -ptbr.txt (garantindo sincronia)."""
        bloco_org = self._extrair_bloco_delimitado(texto_completo, "ORIGINAL")
        bloco_pt = self._extrair_bloco_delimitado(texto_completo, "TRADUCAO")

        if bloco_org is None and bloco_pt is None:
            return False

        cabecalho = f"\n{'=' * 50}\nPÁGINA: {nome_pagina}\n{'=' * 50}\n"
        arquivo_org = self.pasta_saida / f"{pdf_path.stem}{SUFIXO_TXT_ORIGINAL}"
        arquivo_pt = self.pasta_saida / f"{pdf_path.stem}{SUFIXO_TXT_PTBR}"

        texto_org = bloco_org if bloco_org is not None else "[Sem texto original extraído]"
        texto_pt = bloco_pt or "[Página ilustrativa / sem texto para tradução]"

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
        if src.startswith(("http", "blob:")):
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
                    destino.write_bytes(base64.b64decode(bytes_b64))
                    return
            except (PlaywrightError, ValueError, OSError) as e:
                self.log(f"  -> fetch direto falhou ({e}); usando fallback de UI.")

        self._baixar_via_botao_ui(page, imagem_gerada, destino)

    def _aguardar_login_usuario(self, page):
        page.goto(URL_GEMINI, wait_until="domcontentloaded")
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
        self._anexar_multiplos_arquivos(page, [arquivo])

    def _anexar_e_enviar_prompt(self, page, arquivo: Path, prompt_traducao: str):
        page.goto(URL_GEMINI, wait_until="domcontentloaded")
        time.sleep(3)

        caixa_texto = page.locator('div[role="textbox"]').first
        caixa_texto.wait_for(state="visible", timeout=15000)

        self._anexar_arquivo_direto(page, arquivo)
        time.sleep(4)
        self._enviar_prompt(
            page,
            prompt_traducao,
            "  -> Aguardando resposta do Gemini...",
        )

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

        if re.search(r"FIM_(?:TRADUCAO|ORIGINAL)[ \t]*=", texto, re.IGNORECASE):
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

    @staticmethod
    def _agrupar_em_spreads(arquivos_alvo: list[tuple[int, Path]], total_livro: int) -> list[list[tuple[int, Path]]]:
        """Agrupa páginas como livro: Capa (1) sozinha, depois pares (2,3), (4,5)... e contracapa se sobrar."""
        mapa = dict(arquivos_alvo)
        grupos: list[list[tuple[int, Path]]] = []

        if 1 in mapa:
            grupos.append([(1, mapa[1])])

        num = 2
        while num <= total_livro:
            par: list[tuple[int, Path]] = []
            if num in mapa:
                par.append((num, mapa[num]))
            if (num + 1) in mapa:
                par.append((num + 1, mapa[num + 1]))
            if par:
                grupos.append(par)
            num += 2

        return grupos

    def _processar_spread_imagens(
        self, page, pdf_path: Path, par: list[tuple[int, Path]], prompt_base: str, timeout_segundos: int
    ) -> int:
        """Envia as 2 páginas juntas para contexto e gera/baixa 1 imagem por turno no mesmo chat."""
        if len(par) == 1:
            _, arq = par[0]
            destino = self.pasta_saida / f"{arq.stem}_pt.png"
            ok = self._processar_pagina(page, pdf_path, arq, destino, prompt_base, timeout_segundos, "imagem")
            return 1 if ok else 0

        (num_esq, arq_esq), (num_dir, arq_dir) = par
        dest_esq = self.pasta_saida / f"{arq_esq.stem}_pt.png"
        dest_dir = self.pasta_saida / f"{arq_dir.stem}_pt.png"

        try:
            page.goto(URL_GEMINI, wait_until="domcontentloaded")
            time.sleep(3)
            page.locator('div[role="textbox"]').first.wait_for(state="visible", timeout=15000)

            self._anexar_multiplos_arquivos(page, [arq_esq, arq_dir])
            time.sleep(5)

            prompt_esq = (
                "Estas duas imagens formam uma página dupla (spread) de um livro de RPG: "
                "a 1ª é a página da ESQUERDA (par) e a 2ª é a página da DIREITA (ímpar). "
                "Analise ambas juntas para manter o contexto, glossário e continuidade de frases/banners.\n"
                "PASSO 1: Gere APENAS a imagem traduzida da página da ESQUERDA (1ª imagem).\n\n"
                f"{prompt_base}"
            )
            self._enviar_prompt_mesmo_chat(page, prompt_esq)
            self._aguardar_nova_imagem_turno(page, qtd_imagens_antes=0, destino=dest_esq, timeout_segundos=timeout_segundos)
            self.log(f"  -> [SPREAD] Página esquerda ({num_esq}) salva: {dest_esq.name}")

            if not self.rodando:
                return 1

            time.sleep(random.uniform(10, 18))

            imgs_locator = page.locator(SELETOR_IMAGENS_GERADAS)
            qtd_antes_dir = imgs_locator.count()

            prompt_dir = (
                "Agora, mantendo exatamente o mesmo contexto, termos e estilo da página anterior, "
                "PASSO 2: Gere APENAS a imagem traduzida da página da DIREITA (2ª imagem anexada)."
            )
            self._enviar_prompt_mesmo_chat(page, prompt_dir)
            self._aguardar_nova_imagem_turno(page, qtd_imagens_antes=qtd_antes_dir, destino=dest_dir, timeout_segundos=timeout_segundos)
            self.log(f"  -> [SPREAD] Página direita ({num_dir}) salva: {dest_dir.name}")

            self.falhas_consecutivas = 0
            return 2
        except (PlaywrightError, RuntimeError, OSError) as e:
            self._tratar_erro_pagina(arq_esq, e)
            return 0

    def _anexar_multiplos_arquivos(self, page, arquivos: list[Path]):
        """Anexa 1 ou 2 imagens de uma vez no input[type='file'] do Gemini."""
        opcao_upload = page.locator('button[data-test-id="local-images-files-uploader-button"]').first
        btn_mais = page.locator('button[aria-label="Envio e ferramentas"], button[aria-label*="Envio"]').first
        inputs_arquivo = page.locator(SELETOR_INPUT_ARQUIVO)

        for _ in range(3):
            if opcao_upload.is_visible() or inputs_arquivo.count() > 0:
                break
            if btn_mais.count() > 0:
                btn_mais.click()
            time.sleep(1.0)

        if inputs_arquivo.count() == 0 and opcao_upload.is_visible():
            opcao_upload.evaluate("el => el.click()")
            time.sleep(1.0)

        caminhos = [str(a.resolve()) for a in arquivos]
        if inputs_arquivo.count() > 0:
            inputs_arquivo.last.set_input_files(caminhos)
            return

        with page.expect_file_chooser(timeout=10000) as fc_info:
            opcao_upload.click(force=True)
        fc_info.value.set_files(caminhos)

    def _enviar_prompt_mesmo_chat(self, page, prompt_texto: str):
        """Envia um novo prompt na conversa já aberta (usado no 2º turno do spread)."""
        self._enviar_prompt(page, prompt_texto, "  -> Aguardando resposta do Gemini (2º turno do spread)...")

    def _enviar_prompt(self, page, prompt_texto: str, mensagem_status: str):
        """Escreve e envia um prompt no chat atual."""
        caixa_texto = page.locator('div[contenteditable="true"], rich-textarea div[role="textbox"]').first
        caixa_texto.click()
        caixa_texto.fill(prompt_texto)
        time.sleep(1)
        caixa_texto.press("Enter")
        self.log(mensagem_status)

    def _aguardar_nova_imagem_turno(
        self, page, qtd_imagens_antes: int, destino: Path, timeout_segundos: int
    ):
        """No 2º turno do spread, espera aparecer uma imagem NOVA além da que já foi gerada no 1º turno."""
        imgs_locator = page.locator(SELETOR_IMAGENS_GERADAS)
        ultima_resposta = page.locator(SELETOR_RESPOSTA_MODELO).last
        tentativas = max(1, timeout_segundos // 3)

        for _ in range(tentativas):
            if not self.rodando:
                return

            if imgs_locator.count() > qtd_imagens_antes and imgs_locator.last.is_visible():
                self._baixar_imagem_visivel(page, imgs_locator.last, destino)
                return

            if ultima_resposta.count() > 0:
                aviso_limite = self._verificar_limite_atingido(page)
                if aviso_limite:
                    raise RuntimeError(f"LIMITE_LLM_DETECTADO: '{aviso_limite}'")

            time.sleep(3)

        raise TimeoutError(f"Timeout de {timeout_segundos}s aguardando nova imagem do 2º turno.")

    def _verificar_resposta_imagem(
        self, page, imagem_gerada, ultima_resposta, arquivo: Path, destino: Path
    ) -> bool:
        """Verifica se a imagem foi gerada, se houve limite ou se a página não tem texto para traduzir."""
        if imagem_gerada.is_visible():
            self._baixar_imagem_visivel(page, imagem_gerada, destino)
            return True

        if ultima_resposta.count() == 0:
            return False

        texto = ultima_resposta.inner_text(timeout=2000).lower()
        aviso_limite = self._verificar_limite_atingido(page)
        if aviso_limite:
            raise RuntimeError(f"LIMITE_LLM_DETECTADO: '{aviso_limite}'")

        termos_sem_traducao = (
            "em branco", "página vazia", "imagem vazia", "totalmente branca",
            "não há texto", "nenhum texto", "sem texto", "não possui texto",
            "não contém texto", "apenas uma imagem", "apenas ilustração",
            "apenas arte", "nada para traduzir", "nada a traduzir",
            "completely blank", "blank page", "empty page", "no text", "nothing to translate",
        )
        if any(termo in texto for termo in termos_sem_traducao):
            time.sleep(2.0)
            fitz.Pixmap(str(arquivo)).save(str(destino))
            self.log(
                f"  -> [SEM TEXTO / ARTE] Gemini informou que não há texto para traduzir. "
                f"Original copiada como '{destino.name}' e avançando."
            )
            return True

        return False

    def _aguardar_e_processar_resposta(
        self, page, pdf_path: Path, arquivo: Path, destino: Path, timeout_segundos: int, modo: str
    ):
        """Aguarda a resposta do Gemini pelo tempo configurado e trata imagem, texto ou folha em branco/sem texto."""
        imagem_gerada = page.locator(SELETOR_IMAGENS_GERADAS).last
        ultima_resposta = page.locator(SELETOR_RESPOSTA_MODELO).last
        tentativas = max(1, timeout_segundos // 3)

        for _ in range(tentativas):
            if not self.rodando:
                return

            concluido = (
                self._verificar_resposta_imagem(page, imagem_gerada, ultima_resposta, arquivo, destino)
                if modo == "imagem"
                else self._verificar_resposta_textual(page, ultima_resposta, pdf_path, arquivo, destino, modo)
            )
            if concluido:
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
        except (PlaywrightError, RuntimeError, OSError) as e:  # TimeoutError nativo já é subclasse de OSError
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

    def _processar_lista_spreads(
        self, page, pdf_path: Path, arquivos_filtrados: list[tuple[int, Path]], total_livro: int,
        tamanho_lote: int, minutos_pausa: float, timeout_segundos: int, prompt_traducao: str
    ) -> int:
        """Processa a obra em pares de página dupla (spread) no modo imagem."""
        grupos = self._agrupar_em_spreads(arquivos_filtrados, total_livro)
        processadas_sessao = 0
        for idx_grupo, par in enumerate(grupos, start=1):
            if not self.rodando:
                break
            self.log(f"[SPREAD {idx_grupo}/{len(grupos)}] Processando {[n for n, _ in par]}...")
            processadas_sessao += self._processar_spread_imagens(
                page, pdf_path, par, prompt_traducao, timeout_segundos
            )
            self._atualizar_contadores_progresso(pdf_path.stem, total_livro)
            if self.rodando and idx_grupo < len(grupos):
                self._executar_pausa_cadencia(
                    processadas_sessao, tamanho_lote, minutos_pausa, idx_grupo / len(grupos)
                )
        return processadas_sessao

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

                if modo == "imagem" and self.var_switch_spread.get() == 1:
                    processadas_sessao = self._processar_lista_spreads(
                        page, pdf_path, arquivos_filtrados, total_livro,
                        tamanho_lote, minutos_pausa, timeout_segundos, prompt_traducao
                    )
                else:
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

        except Exception as erro_geral:  # noqa: BLE001 - guarda final: a thread nunca deve morrer em silêncio
            self.log(f"[ERRO CRÍTICO] {erro_geral!r}")
        finally:
            self._tocar_alerta_sonoro(tipo="sucesso" if concluiu_sem_erro else "alerta")
            self._finalizar_ui()
