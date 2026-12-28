"""Configuração .ini e biblioteca de prompts por livro."""

import configparser
import io
import json
from pathlib import Path

from tradutor.constantes import PROMPT_IMAGEM_PADRAO, PROMPT_TEXTO_PADRAO
from tradutor.persistencia import (
    LOCK_ARQUIVOS,
    escrever_texto_atomico,
    preservar_arquivo_invalido,
)


class ConfigMixin:
    def _registrar_aviso_inicializacao(self, mensagem: str):
        self.__dict__.setdefault("_avisos_inicializacao", []).append(mensagem)

    def _carregar_ou_criar_ini(self) -> configparser.ConfigParser:
        # Sem interpolação: prompts podem conter '%' (ex.: "mantenha 100% do layout")
        config = configparser.ConfigParser(interpolation=None)
        if self.arquivo_ini.exists():
            try:
                config.read(self.arquivo_ini, encoding="utf-8")
            except (configparser.Error, UnicodeDecodeError) as erro:
                copia = preservar_arquivo_invalido(self.arquivo_ini)
                self._registrar_aviso_inicializacao(
                    f"'{self.arquivo_ini.name}' está inválido ({type(erro).__name__}) e foi preservado como "
                    f"'{copia.name}'. As configurações padrão foram restauradas."
                )
                config = configparser.ConfigParser(interpolation=None)

        alterado = self._aplicar_defaults_ini(config, "PASTAS", {
            "pasta_pdf": "./livro_pdf",
            "pasta_pdf_concluidos": "./livros_traduzidos_pdf",
            "pasta_original": "./obra_original",
            "pasta_traduzida": "./obra_traduzida",
        })

        # Migra chave antiga 'prompt' para 'prompt_imagem' caso exista no .ini anterior
        prompt_legado = config["CONFIG"].get("prompt", PROMPT_IMAGEM_PADRAO) if "CONFIG" in config else PROMPT_IMAGEM_PADRAO

        alterado |= self._aplicar_defaults_ini(config, "CONFIG", {
            "tamanho_lote": "12",
            "minutos_pausa": "10",
            "timeout_segundos": "240",
            "paginas": "todas",
            "modo_operacao": "imagem",
            "tema": "dark",
            "prompt_imagem": prompt_legado,
            "prompt_texto": PROMPT_TEXTO_PADRAO,
        })

        if alterado or not self.arquivo_ini.exists():
            self._gravar_ini(config)

        return config

    def _gravar_ini(self, config: configparser.ConfigParser):
        conteudo = io.StringIO()
        config.write(conteudo)
        escrever_texto_atomico(self.arquivo_ini, conteudo.getvalue())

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

    def _carregar_prompts_iniciais(self) -> dict[str, dict[str, str]]:
        """Carrega a biblioteca sem impedir a abertura do app quando o conteúdo do JSON está inválido."""
        try:
            return self._carregar_prompts_por_livro()
        except (ValueError, TypeError) as erro:
            if isinstance(erro.__cause__, OSError):
                raise
            copia = preservar_arquivo_invalido(self.arquivo_prompts)
            self._registrar_aviso_inicializacao(
                f"{erro} O arquivo foi preservado como '{copia.name}' e a biblioteca de prompts começou vazia."
            )
            return {"imagem": {}, "texto": {}}

    def _carregar_prompts_por_livro(self) -> dict[str, dict[str, str]]:
        """Lê a biblioteca de prompts associada a livros, separada por modo."""
        if not self.arquivo_prompts.exists():
            return {"imagem": {}, "texto": {}}

        try:
            dados = json.loads(self.arquivo_prompts.read_text(encoding="utf-8"))
        except (OSError, ValueError) as erro:  # ValueError cobre JSON e UTF-8 inválidos
            raise ValueError(f"Não foi possível carregar '{self.arquivo_prompts.name}': {erro}") from erro

        if not isinstance(dados, dict):
            raise TypeError(f"O arquivo '{self.arquivo_prompts.name}' precisa conter um objeto JSON.")

        resultado: dict[str, dict[str, str]] = {"imagem": {}, "texto": {}}
        for modo in resultado:
            prompts_modo = dados.get(modo, {})
            if not isinstance(prompts_modo, dict) or any(
                not isinstance(nome, str) or not isinstance(prompt, str)
                for nome, prompt in prompts_modo.items()
            ):
                raise TypeError(f"A seção '{modo}' em '{self.arquivo_prompts.name}' está inválida.")
            resultado[modo] = prompts_modo
        return resultado

    def _salvar_prompt_associado(self, nome_livro: str, modo: str, prompt: str):
        """Persiste ou atualiza o prompt de um livro para um modo específico."""
        if modo not in ("imagem", "texto"):
            raise ValueError(f"Modo de operação inválido: {modo}")
        if not nome_livro.strip() or not prompt.strip():
            raise ValueError("O nome do livro e o prompt não podem ficar vazios.")

        with LOCK_ARQUIVOS:
            prompts_modo = self.prompts_por_livro.setdefault(modo, {})
            chave_existente = next(
                (nome for nome in prompts_modo if nome.casefold() == nome_livro.casefold()),
                nome_livro.strip(),
            )
            prompts_modo[chave_existente] = prompt.strip()
            escrever_texto_atomico(
                self.arquivo_prompts,
                json.dumps(self.prompts_por_livro, ensure_ascii=False, indent=2) + "\n",
            )

    def _obter_prompt_associado(self, nome_livro: str, modo: str) -> str | None:
        """Localiza prompt associado sem diferenciar maiúsculas e minúsculas."""
        if modo not in ("imagem", "texto"):
            return None
        return next(
            (
                prompt
                for nome, prompt in self.prompts_por_livro.get(modo, {}).items()
                if nome.casefold() == nome_livro.casefold()
            ),
            None,
        )

    def _listar_livros_com_prompts(self, modo: str, consulta: str = "") -> list[str]:
        """Lista livros com prompt salvo no modo atual, filtrando pelo nome."""
        busca = consulta.strip().casefold()
        return sorted(
            (
                nome
                for nome in self.prompts_por_livro.get(modo, {})
                if busca in nome.casefold()
            ),
            key=str.casefold,
        )

    def _nome_livro_selecionado(self) -> str:
        variavel_nome = self.__dict__.get("var_nome_pdf")
        nome_pdf = variavel_nome.get().strip() if variavel_nome is not None else ""
        return Path(nome_pdf).stem if nome_pdf.lower().endswith(".pdf") else ""

    @staticmethod
    def _eh_opcao_prompt_glossario(nome_prompt: str) -> bool:
        return nome_prompt.casefold().startswith("glossário para imagem do livro ")

    def _sincronizar_prompt_em_memoria(self):
        """Salva na memória o conteúdo atual da caixa de texto antes de alternar ou gravar o .ini."""
        texto_caixa = self.txt_prompt.get("1.0", "end").strip()
        if self.modo_atual == "texto":
            self.prompt_texto_atual = texto_caixa
        else:
            self.prompt_imagem_atual = texto_caixa

    def _salvar_ini(self):
        self._sincronizar_prompt_em_memoria()
        self.config_ini["CONFIG"]["tamanho_lote"] = self.entry_lote.get().strip() or "12"
        self.config_ini["CONFIG"]["minutos_pausa"] = self.entry_pausa.get().strip() or "10"
        self.config_ini["CONFIG"]["timeout_segundos"] = self.entry_timeout.get().strip() or "240"
        self.config_ini["CONFIG"]["paginas"] = self.entry_paginas.get().strip() or "todas"
        self.config_ini["CONFIG"]["modo_operacao"] = self.modo_atual
        self.config_ini["CONFIG"]["tema"] = self.tema_atual
        nome_livro = self._nome_livro_selecionado()
        if not self._obter_prompt_associado(nome_livro, "imagem") and not self.opcao_prompt_glossario_ativa:
            self.config_ini["CONFIG"]["prompt_imagem"] = self.prompt_imagem_atual
        if not self._obter_prompt_associado(nome_livro, "texto"):
            self.config_ini["CONFIG"]["prompt_texto"] = self.prompt_texto_atual
        self._gravar_ini(self.config_ini)
