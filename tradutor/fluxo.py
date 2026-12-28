"""Orquestração da tradução: retomada, lotes, spreads, erros e arquivamento da obra."""

import random
import shutil
import time
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from tradutor.constantes import (
    EXTENSOES_IMAGEM,
    EXTENSOES_TRADUZIDAS,
    PROMPT_IMAGEM_PADRAO,
    SELETOR_IMAGENS_GERADAS,
    SUFIXO_TXT_ORIGINAL,
    SUFIXO_TXT_PTBR,
    URL_GEMINI,
)
from tradutor.persistencia import anexar_texto_atomico, copiar_atomico


class FluxoMixin:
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

    def _tratar_pagina_em_branco(self, pdf_path: Path, arquivo: Path, destino: Path, modo: str, motivo: str):
        """Registra/preserva a folha em branco conforme o modo ativo ('imagem' ou 'texto') e avança."""
        if modo == "texto":
            cabecalho = f"\n{'=' * 50}\nPÁGINA: {arquivo.name}\n{'=' * 50}\n[PÁGINA EM BRANCO]\n"
            for sufixo in (SUFIXO_TXT_ORIGINAL, SUFIXO_TXT_PTBR):
                anexar_texto_atomico(self.pasta_saida / f"{pdf_path.stem}{sufixo}", cabecalho)
            self.log(f"  -> [PÁGINA EM BRANCO] {motivo} Registrada nos arquivos .txt e avançando.")
        else:
            copiar_atomico(arquivo, destino)
            self.log(f"  -> [PÁGINA EM BRANCO] {motivo} Mantida como '{destino.name}' e avançando.")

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

    def _executar_pausa_cadencia(
        self, processadas: int, tamanho_lote: int, minutos_pausa: float, progresso: float,
        anteriores: int | None = None,
    ):
        """Pausa longa quando o total cruza um múltiplo do lote (no spread o total avança de 2 em 2)."""
        if anteriores is None:
            anteriores = processadas - 1
        if processadas // tamanho_lote > anteriores // tamanho_lote:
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

    def _filtrar_pendentes_do_spread(
        self, pdf_path: Path, par: list[tuple[int, Path]], total_livro: int, pasta_arquivada: Path
    ) -> list[tuple[int, Path]]:
        """Descarta páginas do spread já traduzidas e resolve folhas em branco sem consultar o Gemini."""
        pendentes: list[tuple[int, Path]] = []
        for num_pagina, arquivo in par:
            if self._pagina_ja_processada(pdf_path, arquivo, pasta_arquivada, "imagem"):
                self.log(f"[Pág. {num_pagina}/{total_livro}] Pulando {arquivo.name} (já processada no modo imagem).")
            elif self._imagem_em_branco(arquivo):
                destino = self.pasta_saida / f"{arquivo.stem}_pt.png"
                self._tratar_pagina_em_branco(
                    pdf_path, arquivo, destino, "imagem", "Folha em branco detectada automaticamente."
                )
                self._atualizar_contadores_progresso(pdf_path.stem, total_livro)
            else:
                pendentes.append((num_pagina, arquivo))
        return pendentes

    def _processar_lista_spreads(
        self, page, pdf_path: Path, arquivos_filtrados: list[tuple[int, Path]], total_livro: int,
        pasta_arquivada: Path, tamanho_lote: int, minutos_pausa: float, timeout_segundos: int,
        prompt_traducao: str
    ) -> int:
        """Processa a obra em pares de página dupla (spread) no modo imagem."""
        grupos = self._agrupar_em_spreads(arquivos_filtrados, total_livro)
        processadas_sessao = 0
        for idx_grupo, par in enumerate(grupos, start=1):
            if not self.rodando:
                break
            pendentes = self._filtrar_pendentes_do_spread(pdf_path, par, total_livro, pasta_arquivada)
            if not pendentes:
                continue
            self.log(f"[SPREAD {idx_grupo}/{len(grupos)}] Processando {[n for n, _ in pendentes]}...")
            anteriores = processadas_sessao
            processadas_sessao += self._processar_spread_imagens(
                page, pdf_path, pendentes, prompt_traducao, timeout_segundos
            )
            self._atualizar_contadores_progresso(pdf_path.stem, total_livro)
            if self.rodando and processadas_sessao > anteriores and idx_grupo < len(grupos):
                self._executar_pausa_cadencia(
                    processadas_sessao, tamanho_lote, minutos_pausa, idx_grupo / len(grupos), anteriores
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
                if todos_arquivos is None:
                    context.close()
                    return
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
                        pasta_arquivada, tamanho_lote, minutos_pausa, timeout_segundos, prompt_traducao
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
