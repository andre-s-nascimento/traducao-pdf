"""Arquivos -org.txt / -ptbr.txt: extração por delimitadores, reordenação e sincronização."""

import contextlib
import re
from pathlib import Path
from tkinter import filedialog, messagebox

from tradutor.constantes import SUFIXO_TXT_ORIGINAL, SUFIXO_TXT_PTBR
from tradutor.persistencia import (
    LOCK_ARQUIVOS,
    anexar_texto_atomico,
    copiar_atomico,
    escrever_texto_atomico,
)


class TextoMixin:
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
        copiar_atomico(arquivo_txt, backup_path)
        texto_final = "\n" + "\n".join(bloco for _, bloco in blocos_ordenados)
        escrever_texto_atomico(arquivo_txt, texto_final)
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

    def _localizar_par_txt_livro(self, nome_livro: str) -> tuple[Path, Path] | None:
        nome_base = nome_livro.strip()
        if not nome_base:
            return None

        nome_org = f"{nome_base}{SUFIXO_TXT_ORIGINAL}"
        nome_ptbr = f"{nome_base}{SUFIXO_TXT_PTBR}"
        for pasta in (self.pasta_saida, self.pasta_saida / f"{nome_base} (traduzido)"):
            par_org = pasta / nome_org
            par_ptbr = pasta / nome_ptbr
            if par_org.is_file() and par_ptbr.is_file():
                return par_org, par_ptbr
        return None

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

        with LOCK_ARQUIVOS:
            if not (arquivo_org.exists() and marcador_pagina in arquivo_org.read_text(encoding="utf-8")):
                anexar_texto_atomico(arquivo_org, cabecalho + texto_org + "\n")
                self.log(f"  -> Texto original anexado em: {arquivo_org.name}")

            if not (arquivo_pt.exists() and marcador_pagina in arquivo_pt.read_text(encoding="utf-8")):
                anexar_texto_atomico(arquivo_pt, cabecalho + texto_pt + "\n")
                self.log(f"  -> Texto traduzido anexado em: {arquivo_pt.name}")

        return True
