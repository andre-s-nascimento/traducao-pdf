"""Automação do Gemini Web via Playwright: upload, envio de prompt, espera e download."""

import base64
import contextlib
import re
import time
from pathlib import Path

import pymupdf as fitz  # PyMuPDF
from playwright.sync_api import Error as PlaywrightError

from tradutor.constantes import (
    SELETOR_CAIXA_TEXTO,
    SELETOR_IMAGENS_GERADAS,
    SELETOR_INPUT_ARQUIVO,
    SELETOR_RESPOSTA_MODELO,
    URL_GEMINI,
)
from tradutor.persistencia import destino_atomico, escrever_bytes_atomico


class NavegadorMixin:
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
            with destino_atomico(destino) as temporario:
                download_info.value.save_as(str(temporario))
            return

        # 3. Último recurso: captura a imagem renderizada em alta resolução diretamente do elemento <img>
        with destino_atomico(destino) as temporario:
            imagem_gerada.screenshot(path=str(temporario), type="png")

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
                    escrever_bytes_atomico(destino, base64.b64decode(bytes_b64))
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
        opcao_upload = page.locator('button[data-test-id="local-images-files-uploader-button"]').first
        btn_mais = page.locator('button[aria-label="Envio e ferramentas"], button[aria-label*="Envio"]').first

        inputs_arquivo = page.locator(SELETOR_INPUT_ARQUIVO)  # locator é lazy: reavalia a cada uso

        for _ in range(3):
            if opcao_upload.is_visible() or inputs_arquivo.count() > 0:
                break
            if btn_mais.count() > 0:
                btn_mais.click()
            time.sleep(1.0)

        if inputs_arquivo.count() == 0 and opcao_upload.is_visible():
            opcao_upload.evaluate("el => el.click()")
            time.sleep(1.0)

        if inputs_arquivo.count() > 0:
            inputs_arquivo.last.set_input_files(str(arquivo.resolve()))
            return

        with page.expect_file_chooser(timeout=10000) as fc_info:
            opcao_upload.click(force=True)
        fc_info.value.set_files(str(arquivo.resolve()))

    def _anexar_e_enviar_prompt(self, page, arquivo: Path, prompt_traducao: str):
        page.goto(URL_GEMINI, wait_until="domcontentloaded")
        time.sleep(3)

        caixa_texto = page.locator('div[role="textbox"]').first
        caixa_texto.wait_for(state="visible", timeout=15000)

        self._anexar_arquivo_direto(page, arquivo)
        time.sleep(4)

        caixa_texto = page.locator(SELETOR_CAIXA_TEXTO).first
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
        caixa_texto = page.locator(SELETOR_CAIXA_TEXTO).first
        caixa_texto.click()
        caixa_texto.fill(prompt_texto)
        time.sleep(1)
        caixa_texto.press("Enter")
        self.log("  -> Aguardando resposta do Gemini (2º turno do spread)...")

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
            escrever_bytes_atomico(destino, fitz.Pixmap(str(arquivo)).tobytes("png"))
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
