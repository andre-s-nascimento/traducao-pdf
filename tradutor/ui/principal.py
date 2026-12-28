"""Montagem dos widgets da janela principal."""

import customtkinter as ctk

from tradutor.constantes import (
    COR_BOTAO_AZUL,
    COR_BOTAO_AZUL_HOVER,
    COR_BOTAO_CIANO,
    COR_BOTAO_CIANO_HOVER,
    COR_BOTAO_ROXO,
    COR_BOTAO_ROXO_HOVER,
    COR_BOTAO_SECUNDARIO,
    COR_BOTAO_SECUNDARIO_HOVER,
    COR_BOTAO_TEAL,
    COR_BOTAO_TEAL_HOVER,
    COR_BOTAO_VERDE,
    COR_BOTAO_VERDE_HOVER,
    COR_BOTAO_VERMELHO,
    COR_BOTAO_VERMELHO_HOVER,
    COR_FRAME_MODO,
    COR_TEXTO_AZUL,
    COR_TEXTO_SECUNDARIO,
    COR_TEXTO_VERDE,
)


class InterfaceMixin:
    def _construir_interface(self):
        frame_arquivos = ctk.CTkFrame(self)
        frame_arquivos.pack(fill="x", padx=20, pady=(15, 8))

        ctk.CTkLabel(
            frame_arquivos, text="Arquivo PDF (./livro_pdf):", width=165, anchor="w",
            font=ctk.CTkFont(weight="bold")
        ).grid(row=0, column=0, padx=10, pady=(10, 4))

        self.var_nome_pdf = ctk.StringVar(value="Nenhum PDF encontrado")
        self.entry_pdf = ctk.CTkEntry(
            frame_arquivos, textvariable=self.var_nome_pdf, width=410, state="readonly"
        )
        self.dropdown_pdf = ctk.CTkOptionMenu(
            frame_arquivos,
            variable=self.var_nome_pdf,
            values=["Nenhum PDF"],
            width=410,
            command=self._ao_selecionar_pdf_dropdown,
        )
        self.entry_pdf.grid(row=0, column=1, padx=5, pady=(10, 4), sticky="ew")

        self.btn_escolher_pdf = ctk.CTkButton(
            frame_arquivos, text="Selecionar PDF...", width=125, command=self._escolher_e_copiar_pdf
        )
        self.btn_escolher_pdf.grid(row=0, column=2, padx=10, pady=(10, 4))

        texto_tema = "🌙 Tema escuro" if self.tema_atual == "light" else "☀️ Tema claro"
        self.btn_tema = ctk.CTkButton(
            frame_arquivos,
            text=texto_tema,
            width=120,
            command=self._alternar_tema,
        )
        self.btn_tema.grid(row=0, column=3, padx=(0, 10), pady=(10, 4))
        frame_arquivos.grid_columnconfigure(1, weight=1)

        self.lbl_info_paginas_pdf = ctk.CTkLabel(
            frame_arquivos,
            text="Total de páginas do PDF: 0",
            text_color=COR_TEXTO_AZUL,
            font=ctk.CTkFont(size=12, weight="bold"),
            anchor="w",
        )
        self.lbl_info_paginas_pdf.grid(row=1, column=0, columnspan=4, padx=10, pady=(0, 1), sticky="w")

        self.lbl_progresso_paginas = ctk.CTkLabel(
            frame_arquivos,
            text="Páginas processadas: Texto [ 0 / 0 ]  |  Imagens [ 0 / 0 ]",
            text_color=COR_TEXTO_VERDE,
            font=ctk.CTkFont(size=12, weight="bold"),
            anchor="w",
        )
        self.lbl_progresso_paginas.grid(row=2, column=0, columnspan=4, padx=10, pady=(0, 2), sticky="w")

        info_pastas = (
            f"Originais: {self.config_ini['PASTAS']['pasta_original']}  |  "
            f"Traduzidas: {self.config_ini['PASTAS']['pasta_traduzida']}  |  "
            f"PDFs Prontos: {self.config_ini['PASTAS']['pasta_pdf_concluidos']}"
        )
        ctk.CTkLabel(
            frame_arquivos, text=info_pastas, text_color=COR_TEXTO_SECUNDARIO,
            font=ctk.CTkFont(size=11), anchor="w"
        ).grid(row=3, column=0, columnspan=4, padx=10, pady=(0, 8), sticky="w")

        frame_config = ctk.CTkFrame(self)
        frame_config.pack(fill="x", padx=20, pady=5)

        ctk.CTkLabel(frame_config, text="Páginas por lote:").grid(row=0, column=0, padx=(10, 5), pady=(10, 5), sticky="w")
        self.entry_lote = ctk.CTkEntry(frame_config, width=55)
        self.entry_lote.insert(0, self.config_ini["CONFIG"]["tamanho_lote"])
        self.entry_lote.grid(row=0, column=1, padx=5, pady=(10, 5), sticky="w")

        ctk.CTkLabel(frame_config, text="Pausa entre lotes (min):").grid(row=0, column=2, padx=(18, 5), pady=(10, 5), sticky="w")
        self.entry_pausa = ctk.CTkEntry(frame_config, width=55)
        self.entry_pausa.insert(0, self.config_ini["CONFIG"]["minutos_pausa"])
        self.entry_pausa.grid(row=0, column=3, padx=5, pady=(10, 5), sticky="w")

        ctk.CTkLabel(frame_config, text="Timeout geração (s):").grid(row=0, column=4, padx=(18, 5), pady=(10, 5), sticky="w")
        self.entry_timeout = ctk.CTkEntry(frame_config, width=65)
        self.entry_timeout.insert(0, self.config_ini["CONFIG"]["timeout_segundos"])
        self.entry_timeout.grid(row=0, column=5, padx=(5, 10), pady=(10, 5), sticky="w")

        ctk.CTkLabel(
            frame_config, text="Páginas (todas, ex: 5 ou 5-23):", font=ctk.CTkFont(weight="bold")
        ).grid(row=1, column=0, columnspan=2, padx=(10, 5), pady=(5, 5), sticky="w")

        self.entry_paginas = ctk.CTkEntry(frame_config, width=220)
        self.entry_paginas.insert(0, self.config_ini["CONFIG"]["paginas"])
        self.entry_paginas.grid(row=1, column=2, columnspan=2, padx=5, pady=(5, 5), sticky="w")

        ctk.CTkButton(
            frame_config,
            text="Todas",
            width=70,
            fg_color=COR_BOTAO_SECUNDARIO,
            hover_color=COR_BOTAO_SECUNDARIO_HOVER,
            command=self._definir_todas_paginas,
        ).grid(row=1, column=4, padx=5, pady=(5, 5), sticky="w")

        # Barra do Switch de Modo (Imagem vs. Texto .txt)
        frame_modo = ctk.CTkFrame(frame_config, fg_color=COR_FRAME_MODO)
        frame_modo.grid(row=2, column=0, columnspan=6, padx=10, pady=(6, 4), sticky="ew")

        self.var_switch_texto = ctk.IntVar(value=1 if self.modo_atual == "texto" else 0)
        self.switch_modo = ctk.CTkSwitch(
            frame_modo,
            text="Modo Texto (.txt)",
            variable=self.var_switch_texto,
            onvalue=1,
            offvalue=0,
            progress_color=COR_BOTAO_TEAL,
            font=ctk.CTkFont(weight="bold"),
            command=self._ao_alternar_modo_switch,
        )
        self.switch_modo.pack(side="left", padx=(12, 15), pady=7)

        self.var_switch_spread = ctk.IntVar(value=0)
        self.switch_spread = ctk.CTkSwitch(
            frame_modo,
            text="Página Dupla (Spread)",
            variable=self.var_switch_spread,
            onvalue=1,
            offvalue=0,
            progress_color=COR_BOTAO_AZUL,
            font=ctk.CTkFont(weight="bold"),
        )
        self.switch_spread.pack(side="right", padx=(10, 12), pady=7)

        texto_modo_inicial = (
            "📝 Modo Ativo: Extrair Texto (.txt Original + PT-BR)"
            if self.modo_atual == "texto"
            else "🖼️ Modo Ativo: Gerar Páginas Traduzidas (Imagem PNG)"
        )
        cor_modo_inicial = COR_TEXTO_VERDE if self.modo_atual == "texto" else COR_TEXTO_AZUL

        self.lbl_modo_ativo = ctk.CTkLabel(
            frame_modo,
            text=texto_modo_inicial,
            text_color=cor_modo_inicial,
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.lbl_modo_ativo.pack(side="left", padx=5, pady=7)

        frame_prompt = ctk.CTkFrame(self)
        frame_prompt.pack(fill="both", expand=True, padx=20, pady=(5, 6))

        barra_prompt = ctk.CTkFrame(frame_prompt, fg_color="transparent")
        barra_prompt.pack(fill="x", padx=12, pady=(10, 5))

        titulo_prompt_inicial = (
            "Prompt de Extração e Tradução em Texto (.txt):"
            if self.modo_atual == "texto"
            else "Prompt de Tradução Visual (Imagem):"
        )
        self.lbl_titulo_prompt = ctk.CTkLabel(
            barra_prompt,
            text=titulo_prompt_inicial,
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.lbl_titulo_prompt.pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            barra_prompt,
            text="🔎 Buscar prompt",
            width=120,
            command=self._abrir_seletor_prompts,
        ).pack(side="right", padx=(5, 0))
        ctk.CTkButton(
            barra_prompt,
            text="💾 Associar prompt",
            width=120,
            command=self._salvar_prompt_do_livro_atual,
        ).pack(side="right", padx=5)

        self.txt_prompt = ctk.CTkTextbox(frame_prompt, height=180)
        self.txt_prompt.insert(
            "1.0",
            self.prompt_texto_atual if self.modo_atual == "texto" else self.prompt_imagem_atual,
        )
        self.txt_prompt.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        frame_botoes = ctk.CTkFrame(self, fg_color="transparent")
        frame_botoes.pack(fill="x", padx=20, pady=8)

        self.btn_iniciar = ctk.CTkButton(
            frame_botoes, text="▶ Iniciar", width=105, fg_color=COR_BOTAO_VERDE, hover_color=COR_BOTAO_VERDE_HOVER,
            font=ctk.CTkFont(weight="bold"), state="disabled", command=self.iniciar_thread
        )
        self.btn_iniciar.pack(side="left", padx=(0, 5))

        self.btn_confirmar_login = ctk.CTkButton(
            frame_botoes, text="✔ Já fiz Login", width=110, fg_color=COR_BOTAO_AZUL, hover_color=COR_BOTAO_AZUL_HOVER,
            state="disabled", command=self.confirmar_login
        )
        self.btn_confirmar_login.pack(side="left", padx=5)

        self.btn_livros_prontos = ctk.CTkButton(
            frame_botoes, text="📚 Traduzidos", width=115, fg_color=COR_BOTAO_SECUNDARIO, hover_color=COR_BOTAO_SECUNDARIO_HOVER,
            command=self._abrir_janela_traduzidos
        )
        self.btn_livros_prontos.pack(side="left", padx=5)

        self.btn_gerar_pdf_a4 = ctk.CTkButton(
            frame_botoes, text="📄 PDF A4", width=95, fg_color=COR_BOTAO_ROXO, hover_color=COR_BOTAO_ROXO_HOVER,
            command=self._selecionar_pasta_e_gerar_pdf_a4
        )
        self.btn_gerar_pdf_a4.pack(side="left", padx=5)

        self.btn_funcoes_texto = ctk.CTkButton(
            frame_botoes, text="📝 Funções de texto", width=145, fg_color=COR_BOTAO_TEAL, hover_color=COR_BOTAO_TEAL_HOVER,
            command=self._abrir_funcoes_texto
        )
        self.btn_funcoes_texto.pack(side="left", padx=5)

        self.btn_reprocessar_pdf = ctk.CTkButton(
            frame_botoes, text="🔄 Reprocessar PDF", width=130, fg_color=COR_BOTAO_CIANO, hover_color=COR_BOTAO_CIANO_HOVER,
            command=self._abrir_modal_reprocessar_pdf
        )
        self.btn_reprocessar_pdf.pack(side="left", padx=5)

        self.btn_parar = ctk.CTkButton(
            frame_botoes, text="⏹ Parar", width=85, fg_color=COR_BOTAO_VERMELHO, hover_color=COR_BOTAO_VERMELHO_HOVER,
            state="disabled", command=self.parar_execucao
        )
        self.btn_parar.pack(side="right")

        self.lbl_status = ctk.CTkLabel(self, text="Verificando pasta de PDF...", anchor="w")
        self.lbl_status.pack(fill="x", padx=22)

        self.barra_progresso = ctk.CTkProgressBar(self)
        self.barra_progresso.set(0)
        self.barra_progresso.pack(fill="x", padx=20, pady=(2, 8))

        self.console = ctk.CTkTextbox(self, height=240, font=ctk.CTkFont(family="Consolas", size=12))
        self.console.pack(fill="both", expand=True, padx=20, pady=(0, 15))
        self.console.configure(state="disabled")
