import configparser
import json
from pathlib import Path
from tkinter import messagebox

from tradutor_rpg_constants import PROMPT_IMAGEM_PADRAO, PROMPT_TEXTO_PADRAO

from tradutor_rpg_dialogs import JanelaSelecionarPrompt


class PromptConfigMixin:
    def _carregar_ou_criar_ini(self) -> configparser.ConfigParser:
        config = configparser.ConfigParser()
        if self.arquivo_ini.exists():
            config.read(self.arquivo_ini, encoding="utf-8")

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
            "prompt_imagem": prompt_legado,
            "prompt_texto": PROMPT_TEXTO_PADRAO,
        })

        if alterado or not self.arquivo_ini.exists():
            with open(self.arquivo_ini, "w", encoding="utf-8") as f:
                config.write(f)

        return config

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

    def _carregar_prompts_por_livro(self) -> dict[str, dict[str, str]]:
        """Lê a biblioteca de prompts associada a livros, separada por modo."""
        if not self.arquivo_prompts.exists():
            return {"imagem": {}, "texto": {}}

        try:
            dados = json.loads(self.arquivo_prompts.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as erro:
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
                raise ValueError(f"A seção '{modo}' em '{self.arquivo_prompts.name}' está inválida.")
            resultado[modo] = prompts_modo
        return resultado

    def _salvar_prompt_associado(self, nome_livro: str, modo: str, prompt: str):
        """Persiste ou atualiza o prompt de um livro para um modo específico."""
        if modo not in ("imagem", "texto"):
            raise ValueError(f"Modo de operação inválido: {modo}")
        if not nome_livro.strip() or not prompt.strip():
            raise ValueError("O nome do livro e o prompt não podem ficar vazios.")

        prompts_modo = self.prompts_por_livro.setdefault(modo, {})
        chave_existente = next(
            (nome for nome in prompts_modo if nome.casefold() == nome_livro.casefold()),
            nome_livro.strip(),
        )
        prompts_modo[chave_existente] = prompt.strip()
        self.arquivo_prompts.write_text(
            json.dumps(self.prompts_por_livro, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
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

    def _carregar_prompt_para_livro(self, nome_pdf: str):
        """Exibe o prompt salvo para o livro selecionado ou restaura o padrão do modo."""
        caixa_prompt = self.__dict__.get("txt_prompt")
        if caixa_prompt is None or not nome_pdf.lower().endswith(".pdf"):
            return

        nome_livro = Path(nome_pdf).stem
        chave_prompt = f"prompt_{self.modo_atual}"
        prompt = self._obter_prompt_associado(nome_livro, self.modo_atual)
        if prompt is None:
            prompt = self.config_ini["CONFIG"].get(
                chave_prompt,
                self.prompt_texto_atual if self.modo_atual == "texto" else self.prompt_imagem_atual,
            )

        if self.modo_atual == "texto":
            self.prompt_texto_atual = prompt
        else:
            self.prompt_imagem_atual = prompt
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
        self.txt_prompt.delete("1.0", "end")
        self.txt_prompt.insert("1.0", prompt)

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
        nome_livro = self._nome_livro_selecionado()
        if not self._obter_prompt_associado(nome_livro, "imagem"):
            self.config_ini["CONFIG"]["prompt_imagem"] = self.prompt_imagem_atual
        if not self._obter_prompt_associado(nome_livro, "texto"):
            self.config_ini["CONFIG"]["prompt_texto"] = self.prompt_texto_atual
        with open(self.arquivo_ini, "w", encoding="utf-8") as f:
            self.config_ini.write(f)

    def _ao_alternar_modo_switch(self):
        """Alterna entre Modo Imagem (PNG) e Modo Texto (.txt Original + PT-BR) trocando o prompt exibido."""
        self._sincronizar_prompt_em_memoria()

        if self.var_switch_texto.get() == 1:
            self.modo_atual = "texto"
            self.lbl_modo_ativo.configure(
                text="📝 Modo Ativo: Extrair Texto (.txt Original + PT-BR)",
                text_color="#80cbc4",
            )
            self.lbl_titulo_prompt.configure(text="Prompt de Extração e Tradução em Texto (.txt):")
            prompt_exibir = self.prompt_texto_atual
        else:
            self.modo_atual = "imagem"
            self.lbl_modo_ativo.configure(
                text="🖼️ Modo Ativo: Gerar Páginas Traduzidas (Imagem PNG)",
                text_color="#90caf9",
            )
            self.lbl_titulo_prompt.configure(text="Prompt de Tradução Visual (Imagem):")
            prompt_exibir = self.prompt_imagem_atual

        self.txt_prompt.delete("1.0", "end")
        self.txt_prompt.insert("1.0", prompt_exibir)
        variavel_nome = self.__dict__.get("var_nome_pdf")
        if variavel_nome is not None:
            self._carregar_prompt_para_livro(variavel_nome.get())
        self._salvar_ini()
