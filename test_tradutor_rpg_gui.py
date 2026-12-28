import configparser
import os
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pymupdf as fitz
import pytest
from PIL import Image
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from tradutor.persistencia import destino_atomico
from tradutor_rpg_gui import (
    PROMPT_IMAGEM_PADRAO,
    SUFIXO_TXT_ORIGINAL,
    SUFIXO_TXT_PTBR,
    TradutorRPGGui,
    _determinar_caminho_navegadores,
)


@pytest.fixture
def app_fake(tmp_path: Path):
    """Cria uma instância de TradutorRPGGui sem abrir janela gráfica."""
    app = TradutorRPGGui.__new__(TradutorRPGGui)
    app.diretorio_base = tmp_path
    app.pasta_pdf = tmp_path / "livro_pdf"
    app.pasta_pdf_concluidos = tmp_path / "livros_traduzidos_pdf"
    app.pasta_entrada = tmp_path / "obra_original"
    app.pasta_saida = tmp_path / "obra_traduzida"
    app.perfil_chrome = tmp_path / "perfil_chrome_gemini"
    app.arquivo_prompts = tmp_path / "prompts_por_livro.json"
    app.arquivo_progresso_glossario = tmp_path / "progresso_glossario.json"
    app.prompts_por_livro = {"imagem": {}, "texto": {}}
    app.prompt_imagem_atual = ""
    app.prompt_texto_atual = ""
    app.opcao_prompt_glossario_ativa = False

    for p in (
        app.pasta_pdf,
        app.pasta_pdf_concluidos,
        app.pasta_entrada,
        app.pasta_saida,
        app.perfil_chrome,
    ):
        p.mkdir(parents=True, exist_ok=True)

    app.rodando = True
    app.tema_atual = "dark"
    app.falhas_consecutivas = 0
    app.max_falhas_consecutivas = 2
    app.pdfs_disponiveis = []
    app.total_paginas_pdf_atual = 10

    # Silencia logs, alertas e atualizações de UI
    app.log = MagicMock()
    app.atualizar_status = MagicMock()
    app._tocar_alerta_sonoro = MagicMock()
    app._atualizar_contadores_progresso = MagicMock()
    app.after = lambda _delay, fn=None: fn() if fn else None
    app.btn_gerar_pdf_a4 = MagicMock()

    return app


def _criar_imagem(caminho: Path, cor=(255, 255, 255), largura=100, altura=140):
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, largura, altura), False)
    pix.set_rect(pix.irect, cor)
    pix.save(str(caminho))


def test_usa_chromium_incluido_no_diretorio_portatil(tmp_path: Path):
    caminho_padrao = tmp_path / "perfil" / "ms-playwright"
    caminho_portatil = tmp_path / "app" / "ms-playwright"
    caminho_portatil.mkdir(parents=True)

    assert _determinar_caminho_navegadores(caminho_portatil.parent, caminho_padrao) == caminho_portatil


def test_usa_chromium_instalado_no_perfil_quando_nao_ha_bundle(tmp_path: Path):
    caminho_padrao = tmp_path / "perfil" / "ms-playwright"

    assert _determinar_caminho_navegadores(tmp_path / "app", caminho_padrao) == caminho_padrao


@pytest.mark.parametrize(
    ("tema_atual", "tema_esperado", "texto_botao"),
    [
        ("dark", "light", "🌙 Tema escuro"),
        ("light", "dark", "☀️ Tema claro"),
    ],
)
def test_alternar_tema(app_fake, tema_atual, tema_esperado, texto_botao):
    app_fake.tema_atual = tema_atual
    app_fake.btn_tema = MagicMock()
    app_fake._salvar_ini = MagicMock()

    with patch("tradutor_rpg_gui.ctk.set_appearance_mode") as set_appearance_mode:
        app_fake._alternar_tema()

    assert app_fake.tema_atual == tema_esperado
    set_appearance_mode.assert_called_once_with(tema_esperado)
    app_fake.btn_tema.configure.assert_called_once_with(text=texto_botao)
    app_fake._salvar_ini.assert_called_once_with()


def test_log_ao_vivo_inclui_timestamp_em_cada_linha(app_fake):
    app_fake.console = MagicMock()
    app_fake._gravar_linha_arquivo_log = MagicMock()

    TradutorRPGGui.log(app_fake, "Processando página 1\nPágina concluída")

    texto = app_fake.console.insert.call_args.args[1]
    linhas = texto.splitlines()
    assert len(linhas) == 2
    assert all(
        re.match(r"^\d{2}/\d{2}/\d{2}\|\d{2}:\d{2}:\d{2} - ", linha)
        for linha in linhas
    )
    assert linhas[0].endswith("Processando página 1")
    assert linhas[1].endswith("Página concluída")


# --- 1. Seleção de páginas ---
@pytest.mark.parametrize(
    "entrada,total,esperado",
    [
        ("todas", 5, [1, 2, 3, 4, 5]),
        ("", 3, [1, 2, 3]),
        ("5", 10, [5]),
        ("2-4", 10, [2, 3, 4]),
        ("1, 3-5, 2", 10, [1, 2, 3, 4, 5]),
    ],
)
def test_interpretar_selecao_paginas_validas(app_fake, entrada, total, esperado):
    assert app_fake._interpretar_selecao_paginas(entrada, total) == esperado


@pytest.mark.parametrize("entrada,total", [("0", 10), ("11", 10), ("5-3", 10), ("abc", 10), ("2-x", 10)])
def test_interpretar_selecao_paginas_invalidas(app_fake, entrada, total):
    with pytest.raises(ValueError):
        app_fake._interpretar_selecao_paginas(entrada, total)


# --- 2. Delimitadores e salvamento de TXT ---
def test_extrair_bloco_delimitado_e_salvar_textos(app_fake):
    pdf_path = app_fake.pasta_pdf / "Livro.pdf"
    resposta = (
        "=== ORIGINAL ===\nHello World\n=== FIM_ORIGINAL ===\n\n"
        "=== TRADUCAO ===\nOlá Mundo\n=== FIM_TRADUCAO ==="
    )

    assert app_fake._salvar_textos_das_tags(resposta, pdf_path, "Livro-pagina-001.jpg") is True
    # Segunda chamada com a mesma página não deve duplicar
    assert app_fake._salvar_textos_das_tags(resposta, pdf_path, "Livro-pagina-001.jpg") is True

    org = (app_fake.pasta_saida / f"Livro{SUFIXO_TXT_ORIGINAL}").read_text(encoding="utf-8")
    pt = (app_fake.pasta_saida / f"Livro{SUFIXO_TXT_PTBR}").read_text(encoding="utf-8")

    assert org.count("PÁGINA: Livro-pagina-001.jpg") == 1
    assert pt.count("PÁGINA: Livro-pagina-001.jpg") == 1
    assert "Hello World" in org
    assert "Olá Mundo" in pt


def test_salvar_textos_sem_traducao_preenche_placeholder_ilustrativa(app_fake):
    pdf_path = app_fake.pasta_pdf / "Arte.pdf"
    resposta = "=== ORIGINAL ===\n\n=== FIM_ORIGINAL ==="

    assert app_fake._salvar_textos_das_tags(resposta, pdf_path, "Arte-pagina-002.jpg") is True
    pt = (app_fake.pasta_saida / f"Arte{SUFIXO_TXT_PTBR}").read_text(encoding="utf-8")
    assert "[Página ilustrativa / sem texto para tradução]" in pt


# --- 3. Reordenação, deduplicação e sincronização de TXT ---
def test_reordenar_e_sincronizar_par_txt(app_fake):
    arq_org = app_fake.pasta_saida / f"Pirate{SUFIXO_TXT_ORIGINAL}"
    arq_pt = app_fake.pasta_saida / f"Pirate{SUFIXO_TXT_PTBR}"

    arq_org.write_text(
        f"\n{app_fake._cabecalho_pagina('Pirate-pagina-010.jpg')}Texto 10\n"
        f"\n{app_fake._cabecalho_pagina('Pirate-pagina-002.jpg')}Texto 2\n"
        f"\n{app_fake._cabecalho_pagina('Pirate-pagina-002.jpg')}Texto 2 atualizado\n",
        encoding="utf-8",
    )
    arq_pt.write_text(
        f"\n{app_fake._cabecalho_pagina('Pirate-pagina-002.jpg')}Tradução 2\n",
        encoding="utf-8",
    )

    blocos_alvo, total_lidos = app_fake._parsear_blocos_txt(arq_org)
    par_org, par_ptbr = app_fake._localizar_par_txt(arq_org)
    assert par_org == arq_org
    assert par_ptbr == arq_pt

    qtd_ptbr, backup_path, duplicadas, sincronizadas = app_fake._reordenar_par_txt(
        par_org, par_ptbr, arq_org, blocos_alvo, total_lidos
    )

    assert duplicadas == 1
    assert sincronizadas == 1
    assert qtd_ptbr == 2
    assert backup_path.exists()

    conteudo_org = arq_org.read_text(encoding="utf-8")
    assert conteudo_org.index("pagina-002") < conteudo_org.index("pagina-010")
    assert "Texto 2 atualizado" in conteudo_org

    conteudo_pt = arq_pt.read_text(encoding="utf-8")
    assert "[Página ilustrativa / sem texto para tradução]" in conteudo_pt


def test_obter_paginas_pareadas_terminologia_usa_paginas_em_comum(app_fake):
    arq_org = app_fake.pasta_saida / f"Glossario{SUFIXO_TXT_ORIGINAL}"
    arq_pt = app_fake.pasta_saida / f"Glossario{SUFIXO_TXT_PTBR}"
    arq_org.write_text(
        app_fake._cabecalho_pagina("Glossario-pagina-001.jpg") + "Texto original sem tradução.\n"
        + app_fake._cabecalho_pagina("Glossario-pagina-002.jpg") + "A skill is tested.\n"
        + app_fake._cabecalho_pagina("Glossario-pagina-003.jpg") + "Unpaired source page.\n",
        encoding="utf-8",
    )
    arq_pt.write_text(
        app_fake._cabecalho_pagina("Glossario-pagina-001.jpg")
        + "[Página ilustrativa / sem texto para tradução]\n"
        + app_fake._cabecalho_pagina("Glossario-pagina-002.jpg")
        + "Uma perícia é testada.\n",
        encoding="utf-8",
    )

    paginas, paginas_sem_par = app_fake._obter_paginas_pareadas_terminologia(
        arq_org, arq_pt
    )

    assert len(paginas) == 1
    assert paginas_sem_par == 1
    assert paginas == [("Glossario-pagina-002.jpg", "A skill is tested.", "Uma perícia é testada.")]


def test_dividir_paginas_terminologia_em_lotes(app_fake):
    paginas = [(f"p-{indice}.jpg", "original", "tradução") for indice in range(45)]

    lotes = app_fake._dividir_paginas_terminologia(paginas)

    assert [len(lote) for lote in lotes] == [20, 20, 5]
    assert lotes[0][0][0] == "p-0.jpg"
    assert lotes[-1][-1][0] == "p-44.jpg"


def test_salvar_e_remover_checkpoint_glossario(app_fake):
    progresso = {
        "versao": 1,
        "fingerprint": "abc",
        "paginas": ["p-001.jpg"],
        "proxima_pagina": 0,
        "resultados_lotes": [],
        "status": "analisando",
    }

    app_fake._salvar_progresso_glossario("Livro RPG", progresso)
    dados = app_fake._carregar_progresso_glossario()
    assert dados["livros"]["livro rpg"] == progresso

    app_fake._remover_progresso_glossario("Livro RPG")
    assert not app_fake.arquivo_progresso_glossario.exists()


def test_validar_checkpoint_glossario_exige_paginas_concluidas_coerentes(app_fake):
    paginas = [
        (f"p-{indice:03}.jpg", "original", "tradução")
        for indice in range(22)
    ]
    progresso = app_fake._criar_progresso_glossario("abc", paginas)
    progresso["proxima_pagina"] = 20
    progresso["resultados_lotes"] = [
        {
            "paginas": [pagina for pagina, _, _ in paginas[:20]],
            "sugestoes": "Primeiro lote analisado.",
        }
    ]

    assert app_fake._validar_progresso_glossario(progresso, "abc", paginas)
    assert not app_fake._validar_progresso_glossario(progresso, "outro hash", paginas)

    progresso["proxima_pagina"] = 21
    assert not app_fake._validar_progresso_glossario(progresso, "abc", paginas)


def test_analise_glossario_pode_continuar_do_lote_salvo(app_fake, tmp_path):
    paginas = [(f"p-{indice:03}.jpg", "original", "tradução") for indice in range(25)]
    progresso = app_fake._criar_progresso_glossario("abc", paginas)
    app_fake._salvar_progresso_glossario("Livro RPG", progresso)
    app_fake.perfil_chrome = tmp_path / "perfil"
    app_fake.rodando = True
    app_fake.log = MagicMock()
    app_fake.atualizar_status = MagicMock()
    app_fake.after = MagicMock()
    app_fake._aguardar_login_usuario = MagicMock()
    app_fake._finalizar_ui = MagicMock()

    primeiro_contexto, segundo_contexto = MagicMock(), MagicMock()
    primeiro_playwright, segundo_playwright = MagicMock(), MagicMock()
    primeiro_contexto.pages = [MagicMock()]
    segundo_contexto.pages = [MagicMock()]
    primeiro_playwright.chromium.launch_persistent_context.return_value = primeiro_contexto
    segundo_playwright.chromium.launch_persistent_context.return_value = segundo_contexto
    primeiro_manager, segundo_manager = MagicMock(), MagicMock()
    primeiro_manager.__enter__.return_value = primeiro_playwright
    segundo_manager.__enter__.return_value = segundo_playwright

    primeira_chamada = 0

    def interromper_no_segundo_lote(_page, _prompt, _timeout):
        nonlocal primeira_chamada
        primeira_chamada += 1
        if primeira_chamada == 1:
            return "Sugestões do lote 1"
        app_fake.rodando = False
        return ""

    with (
        patch("tradutor_rpg_gui.sync_playwright", side_effect=[primeiro_manager, segundo_manager]),
        patch.object(
            app_fake,
            "_consultar_gemini_terminologia",
            side_effect=interromper_no_segundo_lote,
        ),
    ):
        app_fake._executar_analise_terminologia("Livro RPG", paginas, progresso, 600)

        salvo = app_fake._carregar_progresso_glossario()["livros"]["livro rpg"]
        assert salvo["proxima_pagina"] == 20
        assert len(salvo["resultados_lotes"]) == 1

        app_fake.rodando = True

        def responder_lotes_restantes(_page, prompt, _timeout):
            return "Sugestões do lote 2" if "Analise o lote 2" in prompt else "Glossário consolidado"

        app_fake._consultar_gemini_terminologia.side_effect = responder_lotes_restantes
        app_fake._executar_analise_terminologia("Livro RPG", paginas, salvo, 600)

    concluido = app_fake._carregar_progresso_glossario()["livros"]["livro rpg"]
    assert concluido["proxima_pagina"] == 25
    assert concluido["status"] == "revisar"
    assert concluido["resultado_final"] == "Glossário consolidado"
    assert [lote["paginas"] for lote in concluido["resultados_lotes"]] == [
        [pagina for pagina, _, _ in paginas[:20]],
        [pagina for pagina, _, _ in paginas[20:]],
    ]


def test_resposta_terminologia_exige_tres_leituras_estaveis_consecutivas():
    respostas = MagicMock()
    respostas.count.return_value = 1
    respostas.last.inner_text.side_effect = ["Termo", "Termo", "Mudou", "Mudou", "Mudou", "Mudou"]
    texto_anterior = ""
    leituras_estaveis = 0

    for _ in range(5):
        texto_anterior, leituras_estaveis, resposta = (
            TradutorRPGGui._atualizar_resposta_estavel_terminologia(
                respostas, 0, texto_anterior, leituras_estaveis
            )
        )
        assert resposta is None

    texto_anterior, leituras_estaveis, resposta = (
        TradutorRPGGui._atualizar_resposta_estavel_terminologia(
            respostas, 0, texto_anterior, leituras_estaveis
        )
    )

    assert resposta == "Mudou"


def test_mesclar_glossario_prompt_adiciona_e_atualiza_bloco():
    prompt = "Traduza a página mantendo a arte."
    prompt = TradutorRPGGui._mesclar_glossario_prompt(prompt, "skill = perícia")
    prompt = TradutorRPGGui._mesclar_glossario_prompt(prompt, "skill = habilidade")

    assert prompt.startswith("Traduza a página mantendo a arte.")
    assert prompt.count("=== GLOSSÁRIO DO LIVRO: INÍCIO ===") == 1
    assert "skill = perícia" not in prompt
    assert "skill = habilidade" in prompt
    assert "Use as traduções padronizadas abaixo" in prompt


def test_mesclar_glossario_prompt_rejeita_marcadores_incompletos():
    with pytest.raises(ValueError, match="marcadores de glossário"):
        TradutorRPGGui._mesclar_glossario_prompt(
            "Prompt\n=== GLOSSÁRIO DO LIVRO: INÍCIO ===\nsem fim",
            "skill = perícia",
        )


def test_salvar_glossario_cria_opcao_separada_sem_alterar_prompt_atual(app_fake):
    app_fake.prompts_por_livro = {
        "imagem": {"Livro RPG": "Prompt visual personalizado"},
        "texto": {},
    }
    app_fake.prompt_imagem_atual = "Prompt atualmente aberto"
    app_fake.txt_prompt = MagicMock()
    nome_opcao = "Glossário para imagem do livro Livro RPG"

    with patch("tradutor_rpg_gui.messagebox.showinfo"):
        app_fake._salvar_glossario_como_opcao("Livro RPG", "skill: perícia")

    opcao = app_fake._obter_prompt_associado(nome_opcao, "imagem")
    assert opcao.startswith("Prompt visual personalizado")
    assert "skill: perícia" in opcao
    assert app_fake._obter_prompt_associado("Livro RPG", "imagem") == "Prompt visual personalizado"
    assert app_fake.prompt_imagem_atual == "Prompt atualmente aberto"
    app_fake.txt_prompt.delete.assert_not_called()
    app_fake.txt_prompt.insert.assert_not_called()

    with patch("tradutor_rpg_gui.messagebox.showinfo"):
        app_fake._salvar_glossario_como_opcao("Livro RPG", "skill: habilidade")

    opcao_atualizada = app_fake._obter_prompt_associado(nome_opcao, "imagem")
    assert opcao_atualizada.count("=== GLOSSÁRIO DO LIVRO: INÍCIO ===") == 1
    assert "skill: perícia" not in opcao_atualizada
    assert "skill: habilidade" in opcao_atualizada
    assert app_fake._obter_prompt_associado("Livro RPG", "imagem") == "Prompt visual personalizado"


def test_salvar_glossario_usa_prompt_imagem_padrao_quando_livro_nao_tem_prompt(app_fake):
    app_fake.prompts_por_livro = {"imagem": {}, "texto": {}}
    nome_opcao = "Glossário para imagem do livro Livro Novo"

    with patch("tradutor_rpg_gui.messagebox.showinfo"):
        app_fake._salvar_glossario_como_opcao("Livro Novo", "term: tradução")

    opcao = app_fake._obter_prompt_associado(nome_opcao, "imagem")
    assert opcao.startswith(PROMPT_IMAGEM_PADRAO)
    assert "term: tradução" in opcao


def test_selecionar_opcao_glossario_nao_associa_automaticamente_ao_livro(app_fake):
    nome_opcao = "Glossário para imagem do livro Livro RPG"
    app_fake.prompts_por_livro["imagem"][nome_opcao] = "Prompt visual com glossário"
    app_fake.modo_atual = "imagem"
    app_fake.txt_prompt = MagicMock()

    app_fake._aplicar_prompt_salvo(nome_opcao)

    assert app_fake.opcao_prompt_glossario_ativa is True
    assert app_fake.prompt_imagem_atual == "Prompt visual com glossário"
    assert app_fake._obter_prompt_associado("Livro RPG", "imagem") is None
    app_fake.txt_prompt.insert.assert_called_with("1.0", "Prompt visual com glossário")


# --- 4. Contadores e retomada ---
def test_contadores_e_pagina_ja_processada(app_fake):
    pdf_path = app_fake.pasta_pdf / "Zine.pdf"
    arquivo = app_fake.pasta_entrada / "Zine-pagina-001.jpg"
    pasta_arq = app_fake.pasta_saida / "Zine (traduzido)"
    pasta_arq.mkdir()

    assert app_fake._pagina_ja_processada(pdf_path, arquivo, pasta_arq, "imagem") is False
    assert app_fake._pagina_ja_processada(pdf_path, arquivo, pasta_arq, "texto") is False

    (pasta_arq / "Zine-pagina-001_pt.png").write_bytes(b"png")
    (pasta_arq / f"Zine{SUFIXO_TXT_PTBR}").write_text(
        f"{app_fake._cabecalho_pagina('Zine-pagina-001.jpg')}Traduzido\n",
        encoding="utf-8",
    )

    assert app_fake._pagina_ja_processada(pdf_path, arquivo, pasta_arq, "imagem") is True
    assert app_fake._pagina_ja_processada(pdf_path, arquivo, pasta_arq, "texto") is True
    assert app_fake._contar_paginas_processadas_imagem("Zine") == 1
    assert app_fake._contar_paginas_processadas_texto("Zine") == 1


# --- 5. Detecção de imagem em branco ---
def test_imagem_em_branco(app_fake, tmp_path):
    branca = tmp_path / "branca.jpg"
    preta = tmp_path / "preta.jpg"
    _criar_imagem(branca, cor=(255, 255, 255))
    _criar_imagem(preta, cor=(10, 10, 10))

    assert app_fake._imagem_em_branco(branca) is True
    assert app_fake._imagem_em_branco(preta) is False


# --- 6. Geração de PDF A4 ---
def test_executar_geracao_pdf_a4(app_fake, tmp_path):
    img1 = tmp_path / "p-1.png"
    img2 = tmp_path / "p-2.png"
    _criar_imagem(img1, cor=(200, 50, 50), largura=100, altura=140)
    _criar_imagem(img2, cor=(50, 50, 200), largura=200, altura=300)
    destino_pdf = tmp_path / "saida_A4.pdf"

    with patch("tradutor_rpg_gui.messagebox.showinfo"):
        app_fake._executar_geracao_pdf_a4([img1, img2], destino_pdf, (100, 140), "black")

    assert destino_pdf.exists()
    with fitz.open(destino_pdf) as doc:
        assert len(doc) == 2
        assert round(doc[0].rect.width) == 595
        assert round(doc[0].rect.height) == 842
    pasta_ajustados = tmp_path / f"{tmp_path.name}_ajustados"
    assert sorted(path.name for path in pasta_ajustados.iterdir()) == ["p-2.png"]
    with Image.open(pasta_ajustados / "p-2.png") as ajustada:
        assert ajustada.size == (100, 140)
    with Image.open(img2) as original:
        assert original.size == (200, 300)


# --- 7. Aguardar resposta: Modo Imagem ignora texto, copia arte sem texto e detecta limite ---
def _mock_page_para_resposta(texto: str, imagem_visivel: bool = False):
    page = MagicMock()
    img_locator = MagicMock()
    img_locator.is_visible.return_value = imagem_visivel

    resp_locator = MagicMock()
    resp_locator.count.return_value = 1
    resp_locator.inner_text.return_value = texto

    def locator_side_effect(seletor):
        m = MagicMock()
        m.last = img_locator if "img" in seletor else resp_locator
        return m

    page.locator.side_effect = locator_side_effect
    return page


def test_modo_imagem_copia_original_quando_sem_texto(app_fake):
    pdf_path = app_fake.pasta_pdf / "Arte.pdf"
    origem = app_fake.pasta_entrada / "Arte-pagina-001.jpg"
    destino = app_fake.pasta_saida / "Arte-pagina-001_pt.png"
    _criar_imagem(origem, cor=(30, 120, 60))

    page = _mock_page_para_resposta("Esta página é apenas uma imagem, não há texto para traduzir.")
    with patch("tradutor_rpg_gui.time.sleep"):
        app_fake._aguardar_e_processar_resposta(page, pdf_path, origem, destino, timeout_segundos=6, modo="imagem")

    assert destino.exists()
    assert not (app_fake.pasta_saida / f"Arte{SUFIXO_TXT_PTBR}").exists()


def test_modo_imagem_detecta_limite_cota(app_fake):
    pdf_path = app_fake.pasta_pdf / "Arte.pdf"
    origem = app_fake.pasta_entrada / "Arte-pagina-001.jpg"
    destino = app_fake.pasta_saida / "Arte-pagina-001_pt.png"

    page = _mock_page_para_resposta("Você atingiu o limite diário de geração de imagens.")
    with pytest.raises(RuntimeError, match="LIMITE_LLM_DETECTADO"):
        app_fake._aguardar_e_processar_resposta(page, pdf_path, origem, destino, timeout_segundos=6, modo="imagem")


# --- 8. Tratamento de falhas consecutivas ---
def test_tratar_erro_pagina_para_apos_max_falhas(app_fake):
    arq = app_fake.pasta_entrada / "p1.jpg"
    with patch("tradutor_rpg_gui.time.sleep"):
        assert app_fake._tratar_erro_pagina(arq, TimeoutError("Timeout")) is False
        assert app_fake.rodando is True
        assert app_fake._tratar_erro_pagina(arq, TimeoutError("Timeout")) is True
        assert app_fake.rodando is False

# --- 9. Configuração .ini e troca de prompts ---
def test_salvar_carregar_e_pesquisar_prompts_por_livro(app_fake, tmp_path):
    app_fake.arquivo_prompts = tmp_path / "prompts_por_livro.json"
    app_fake.prompts_por_livro = {"imagem": {}, "texto": {}}

    app_fake._salvar_prompt_associado("Livro Um", "imagem", "Prompt visual")
    app_fake._salvar_prompt_associado("Livro Um", "texto", "Prompt textual")
    app_fake._salvar_prompt_associado("livro um", "imagem", "Prompt visual atualizado")
    app_fake._salvar_prompt_associado("Livro Dois", "imagem", "Outro prompt")

    assert app_fake._obter_prompt_associado("LIVRO UM", "imagem") == "Prompt visual atualizado"
    assert app_fake._obter_prompt_associado("Livro Um", "texto") == "Prompt textual"
    assert app_fake._listar_livros_com_prompts("imagem", "dois") == ["Livro Dois"]

    app_recarregado = TradutorRPGGui.__new__(TradutorRPGGui)
    app_recarregado.arquivo_prompts = app_fake.arquivo_prompts
    app_recarregado.prompts_por_livro = app_recarregado._carregar_prompts_por_livro()
    assert app_recarregado._obter_prompt_associado("Livro Um", "imagem") == "Prompt visual atualizado"
    assert app_recarregado._obter_prompt_associado("Livro Um", "texto") == "Prompt textual"


def test_carregar_prompt_do_livro_ou_prompt_padrao(app_fake):
    app_fake.config_ini = configparser.ConfigParser()
    app_fake.config_ini["CONFIG"] = {
        "prompt_imagem": "Prompt padrão",
        "prompt_texto": "Prompt texto padrão",
    }
    app_fake.prompts_por_livro = {"imagem": {"Livro": "Prompt do livro"}, "texto": {}}
    app_fake.modo_atual = "imagem"
    app_fake.prompt_imagem_atual = "Prompt padrão"
    app_fake.txt_prompt = MagicMock()

    app_fake._carregar_prompt_para_livro("Livro.pdf")
    assert app_fake.prompt_imagem_atual == "Prompt do livro"
    app_fake.txt_prompt.insert.assert_called_with("1.0", "Prompt do livro")

    app_fake._carregar_prompt_para_livro("Outro.pdf")
    assert app_fake.prompt_imagem_atual == "Prompt padrão"
    app_fake.txt_prompt.insert.assert_called_with("1.0", "Prompt padrão")


def test_salvar_prompt_atual_associa_ao_livro_selecionado(app_fake, tmp_path):
    app_fake.arquivo_prompts = tmp_path / "prompts_por_livro.json"
    app_fake.prompts_por_livro = {"imagem": {}, "texto": {}}
    app_fake.var_nome_pdf = MagicMock(get=MagicMock(return_value="Livro RPG.pdf"))
    app_fake.modo_atual = "imagem"
    app_fake.opcao_prompt_glossario_ativa = True
    app_fake.txt_prompt = MagicMock()
    app_fake.txt_prompt.get.return_value = "Prompt personalizado"

    with patch("tradutor_rpg_gui.messagebox.showinfo"):
        app_fake._salvar_prompt_do_livro_atual()

    assert app_fake._obter_prompt_associado("Livro RPG", "imagem") == "Prompt personalizado"
    assert app_fake.arquivo_prompts.exists()
    assert app_fake.opcao_prompt_glossario_ativa is False


def test_salvar_ini_nao_transforma_opcao_de_glossario_em_prompt_padrao(app_fake, tmp_path):
    app_fake.config_ini = configparser.ConfigParser()
    app_fake.config_ini["CONFIG"] = {
        "prompt_imagem": "Prompt padrão",
        "prompt_texto": "Prompt de texto",
    }
    app_fake.var_nome_pdf = MagicMock(get=MagicMock(return_value="Livro RPG.pdf"))
    app_fake.modo_atual = "imagem"
    app_fake.opcao_prompt_glossario_ativa = True
    app_fake.prompt_imagem_atual = "Opção de glossário selecionada"
    app_fake.prompt_texto_atual = "Prompt de texto"
    app_fake.txt_prompt = MagicMock()
    app_fake.txt_prompt.get.return_value = "Opção de glossário selecionada"
    app_fake.entry_lote = MagicMock(get=MagicMock(return_value="12"))
    app_fake.entry_pausa = MagicMock(get=MagicMock(return_value="10"))
    app_fake.entry_timeout = MagicMock(get=MagicMock(return_value="240"))
    app_fake.entry_paginas = MagicMock(get=MagicMock(return_value="todas"))
    app_fake.arquivo_ini = tmp_path / "tradutor_rpg_gui.ini"

    app_fake._salvar_ini()

    assert app_fake.config_ini["CONFIG"]["prompt_imagem"] == "Prompt padrão"
    assert app_fake.prompt_imagem_atual == "Opção de glossário selecionada"


def test_carregar_prompts_por_livro_rejeita_json_invalido(app_fake, tmp_path):
    app_fake.arquivo_prompts = tmp_path / "prompts_por_livro.json"
    app_fake.arquivo_prompts.write_text("{ inválido", encoding="utf-8")

    with pytest.raises(ValueError, match="Não foi possível carregar"):
        app_fake._carregar_prompts_por_livro()


@pytest.mark.parametrize("conteudo", ['[]', '{"imagem":{"Livro":42}}'])
def test_carregar_prompts_por_livro_rejeita_tipos_invalidos(app_fake, tmp_path, conteudo):
    app_fake.arquivo_prompts = tmp_path / "prompts_por_livro.json"
    app_fake.arquivo_prompts.write_text(conteudo, encoding="utf-8")

    with pytest.raises(TypeError):
        app_fake._carregar_prompts_por_livro()


def test_carregar_e_salvar_ini(app_fake, tmp_path):
    app_fake.arquivo_ini = tmp_path / "tradutor_rpg_gui.ini"
    config = app_fake._carregar_ou_criar_ini()

    assert app_fake.arquivo_ini.exists()
    assert config["CONFIG"]["modo_operacao"] == "imagem"
    assert "prompt_imagem" in config["CONFIG"]
    assert "prompt_texto" in config["CONFIG"]

    # Testa sincronização e salvamento
    app_fake.config_ini = config
    app_fake.modo_atual = "texto"
    app_fake.prompt_imagem_atual = "Prompt imagem padrão"
    app_fake.prompt_texto_atual = ""
    app_fake.txt_prompt = MagicMock()
    app_fake.txt_prompt.get.return_value = "Prompt texto custom"
    app_fake.entry_lote = MagicMock(get=MagicMock(return_value="8"))
    app_fake.entry_pausa = MagicMock(get=MagicMock(return_value="5"))
    app_fake.entry_timeout = MagicMock(get=MagicMock(return_value="180"))
    app_fake.entry_paginas = MagicMock(get=MagicMock(return_value="1-10"))
    app_fake.tema_atual = "light"

    app_fake._salvar_ini()
    lido = configparser.ConfigParser()
    lido.read(app_fake.arquivo_ini, encoding="utf-8")
    assert lido["CONFIG"]["tamanho_lote"] == "8"
    assert lido["CONFIG"]["modo_operacao"] == "texto"
    assert lido["CONFIG"]["tema"] == "light"
    assert lido["CONFIG"]["prompt_texto"] == "Prompt texto custom"


def test_ao_alternar_modo_switch(app_fake):
    app_fake.config_ini = configparser.ConfigParser()
    app_fake.config_ini["CONFIG"] = {}
    app_fake.modo_atual = "imagem"
    app_fake.prompt_imagem_atual = "IMG_PROMPT"
    app_fake.prompt_texto_atual = "TXT_PROMPT"
    app_fake.var_switch_texto = MagicMock(get=MagicMock(return_value=1))
    app_fake.lbl_modo_ativo = MagicMock()
    app_fake.lbl_titulo_prompt = MagicMock()
    app_fake.txt_prompt = MagicMock()
    app_fake.txt_prompt.get.return_value = "IMG_PROMPT_EDITADO"
    app_fake._salvar_ini = MagicMock()

    app_fake._ao_alternar_modo_switch()
    assert app_fake.modo_atual == "texto"
    assert app_fake.prompt_imagem_atual == "IMG_PROMPT_EDITADO"
    app_fake.txt_prompt.insert.assert_called_with("1.0", "TXT_PROMPT")

    app_fake.var_switch_texto.get.return_value = 0
    app_fake.txt_prompt.get.return_value = "TXT_PROMPT_EDITADO"
    app_fake._ao_alternar_modo_switch()
    assert app_fake.modo_atual == "imagem"
    assert app_fake.prompt_texto_atual == "TXT_PROMPT_EDITADO"
    app_fake.txt_prompt.insert.assert_called_with("1.0", "IMG_PROMPT_EDITADO")


# --- 10. Ordenação natural e TXT único ---
def test_chave_ordenacao_natural_e_numero_pagina(app_fake, tmp_path):
    arquivos = [tmp_path / "p-10.png", tmp_path / "p-2.png", tmp_path / "p-1.png"]
    ordenados = sorted(arquivos, key=app_fake._chave_ordenacao_natural)
    assert [a.name for a in ordenados] == ["p-1.png", "p-2.png", "p-10.png"]

    assert app_fake._extrair_numero_pagina_bloco("Livro-pagina-042.jpg")[0] == 42
    assert app_fake._extrair_numero_pagina_bloco("Capa")[0] == 999999


def test_reordenar_arquivo_unico_txt(app_fake):
    arq = app_fake.pasta_saida / "Solo.txt"
    arq.write_text(
        f"\n{app_fake._cabecalho_pagina('Solo-pagina-005.jpg')}Cinco\n"
        f"\n{app_fake._cabecalho_pagina('Solo-pagina-001.jpg')}Um\n",
        encoding="utf-8",
    )
    blocos, total = app_fake._parsear_blocos_txt(arq)
    qtd, backup, dup, sync = app_fake._reordenar_arquivo_unico_txt(arq, blocos, total)
    assert (qtd, dup, sync) == (2, 0, 0)
    assert backup.exists()
    conteudo = arq.read_text(encoding="utf-8")
    assert conteudo.index("pagina-001") < conteudo.index("pagina-005")


# --- 11. Extração de PDF, página em branco e arquivamento ---
def test_extrair_paginas_do_pdf_e_arquivar(app_fake):
    pdf_path = app_fake.pasta_pdf / "Mini.pdf"
    doc = fitz.open()
    doc.new_page(width=200, height=300)
    doc.new_page(width=200, height=300)
    doc.save(str(pdf_path))
    doc.close()

    paginas = app_fake._extrair_paginas_do_pdf(pdf_path)
    assert len(paginas) == 2
    assert all(p.exists() for p in paginas)

    # Simula tradução de todas as páginas em imagem e um arquivo .txt
    for p in paginas:
        (app_fake.pasta_saida / f"{p.stem}_pt.png").write_bytes(b"img")
    (app_fake.pasta_saida / f"Mini{SUFIXO_TXT_PTBR}").write_text("ok", encoding="utf-8")

    pasta_arq = app_fake.pasta_saida / "Mini (traduzido)"
    app_fake._verificar_e_arquivar_obra(pdf_path, paginas, pasta_arq, "imagem")

    assert (pasta_arq / f"Mini{SUFIXO_TXT_PTBR}").exists()
    assert (app_fake.pasta_pdf_concluidos / "Mini.pdf").exists()
    assert not pdf_path.exists()


def test_tratar_pagina_em_branco_modos(app_fake):
    pdf_path = app_fake.pasta_pdf / "B.pdf"
    origem = app_fake.pasta_entrada / "B-pagina-001.jpg"
    destino = app_fake.pasta_saida / "B-pagina-001_pt.png"
    _criar_imagem(origem, cor=(255, 255, 255))

    app_fake._tratar_pagina_em_branco(pdf_path, origem, destino, "imagem", "teste")
    assert destino.exists()

    app_fake._tratar_pagina_em_branco(pdf_path, origem, destino, "texto", "teste")
    assert "[PÁGINA EM BRANCO]" in (app_fake.pasta_saida / f"B{SUFIXO_TXT_PTBR}").read_text(encoding="utf-8")
    assert "[PÁGINA EM BRANCO]" in (app_fake.pasta_saida / f"B{SUFIXO_TXT_ORIGINAL}").read_text(encoding="utf-8")


# --- 12. Modo texto em _aguardar_e_processar_resposta ---
def test_modo_texto_salva_arquivos_via_aguardar(app_fake):
    pdf_path = app_fake.pasta_pdf / "T.pdf"
    origem = app_fake.pasta_entrada / "T-pagina-001.jpg"
    destino = app_fake.pasta_saida / "T-pagina-001_pt.png"
    resposta = "=== ORIGINAL ===\nHi\n=== FIM_ORIGINAL ===\n=== TRADUCAO ===\nOi\n=== FIM_TRADUCAO ==="

    page = _mock_page_para_resposta(resposta)
    with patch("tradutor_rpg_gui.time.sleep"):
        app_fake._aguardar_e_processar_resposta(page, pdf_path, origem, destino, timeout_segundos=6, modo="texto")

    assert "Oi" in (app_fake.pasta_saida / f"T{SUFIXO_TXT_PTBR}").read_text(encoding="utf-8")
    assert "Hi" in (app_fake.pasta_saida / f"T{SUFIXO_TXT_ORIGINAL}").read_text(encoding="utf-8")


# --- 13. Processamento de lista, cadência e log ---
def test_executar_pausa_cadencia_e_log(app_fake, tmp_path):
    app_fake.arquivo_log = tmp_path / "app.log"
    app_fake._lock_log = __import__("threading").Lock()
    app_fake._gravar_linha_arquivo_log("Linha teste")
    assert "Linha teste" in app_fake.arquivo_log.read_text(encoding="utf-8")

    with patch("tradutor_rpg_gui.time.sleep") as mock_sleep:
        app_fake._executar_pausa_cadencia(processadas=2, tamanho_lote=2, minutos_pausa=0.05, progresso=0.5)
        assert mock_sleep.call_count == 3  # 3 segundos de pausa de lote

        mock_sleep.reset_mock()
        app_fake._executar_pausa_cadencia(processadas=1, tamanho_lote=5, minutos_pausa=1, progresso=0.2)
        assert mock_sleep.call_count == 1  # pausa curta entre páginas


def test_processar_lista_paginas_pula_ja_processada_e_branca(app_fake):
    pdf_path = app_fake.pasta_pdf / "L.pdf"
    p1 = app_fake.pasta_entrada / "L-pagina-001.jpg"
    p2 = app_fake.pasta_entrada / "L-pagina-002.jpg"
    p3 = app_fake.pasta_entrada / "L-pagina-003.jpg"
    _criar_imagem(p1, cor=(10, 10, 10))
    _criar_imagem(p2, cor=(255, 255, 255))
    _criar_imagem(p3, cor=(20, 20, 20))

    # p1 já processada
    (app_fake.pasta_saida / "L-pagina-001_pt.png").write_bytes(b"ok")

    app_fake._processar_pagina = MagicMock(return_value=True)
    app_fake._executar_pausa_cadencia = MagicMock()

    processadas = app_fake._processar_lista_paginas(
        page=MagicMock(),
        pdf_path=pdf_path,
        arquivos_alvo=[(1, p1), (2, p2), (3, p3)],
        total_livro=3,
        pasta_arquivada=app_fake.pasta_saida / "L (traduzido)",
        tamanho_lote=5,
        minutos_pausa=1,
        timeout_segundos=30,
        prompt_traducao="prompt",
        modo="imagem",
    )

    assert processadas == 1
    assert app_fake._processar_pagina.call_count == 1
    assert (app_fake.pasta_saida / "L-pagina-002_pt.png").exists()        

    # --- 14. Modo Página Dupla (Spread) ---
def test_agrupar_em_spreads_impar_e_par(app_fake):
    # Livro com 5 páginas (ímpar): [1], [2, 3], [4, 5]
    pags_5 = [(i, app_fake.pasta_entrada / f"L-pagina-{i:03d}.jpg") for i in range(1, 6)]
    grupos_5 = app_fake._agrupar_em_spreads(pags_5, total_livro=5)
    assert [[n for n, _ in g] for g in grupos_5] == [[1], [2, 3], [4, 5]]

    # Livro com 6 páginas (par): [1], [2, 3], [4, 5], [6]
    pags_6 = [(i, app_fake.pasta_entrada / f"L-pagina-{i:03d}.jpg") for i in range(1, 7)]
    grupos_6 = app_fake._agrupar_em_spreads(pags_6, total_livro=6)
    assert [[n for n, _ in g] for g in grupos_6] == [[1], [2, 3], [4, 5], [6]]

    # Filtro parcial (ex: usuário pediu só páginas 2, 3 e 4)
    filtro = [pags_6[1], pags_6[2], pags_6[3]]
    grupos_filtro = app_fake._agrupar_em_spreads(filtro, total_livro=6)
    assert [[n for n, _ in g] for g in grupos_filtro] == [[2, 3], [4]]


def test_processar_spread_imagens_pagina_unica_delega(app_fake):
    pdf_path = app_fake.pasta_pdf / "S.pdf"
    p1 = app_fake.pasta_entrada / "S-pagina-001.jpg"
    app_fake._processar_pagina = MagicMock(return_value=True)

    qtd = app_fake._processar_spread_imagens(MagicMock(), pdf_path, [(1, p1)], "prompt", 30)
    assert qtd == 1
    app_fake._processar_pagina.assert_called_once()


def test_processar_spread_imagens_dois_turnos(app_fake):
    pdf_path = app_fake.pasta_pdf / "S.pdf"
    p2 = app_fake.pasta_entrada / "S-pagina-002.jpg"
    p3 = app_fake.pasta_entrada / "S-pagina-003.jpg"

    page = MagicMock()
    page.locator.return_value.count.return_value = 1  # simula 1 imagem após o 1º turno

    app_fake._anexar_multiplos_arquivos = MagicMock()
    app_fake._enviar_prompt_mesmo_chat = MagicMock()
    app_fake._aguardar_nova_imagem_turno = MagicMock()

    with patch("tradutor_rpg_gui.time.sleep"):
        qtd = app_fake._processar_spread_imagens(page, pdf_path, [(2, p2), (3, p3)], "prompt", 30)

    assert qtd == 2
    # Deve anexar as 2 imagens juntas uma única vez
    app_fake._anexar_multiplos_arquivos.assert_called_once_with(page, [p2, p3])
    # Deve enviar 2 prompts no mesmo chat (esquerda e depois direita)
    assert app_fake._enviar_prompt_mesmo_chat.call_count == 2
    # Deve baixar 2 imagens (qtd_antes=0 na esquerda, qtd_antes=1 na direita)
    assert app_fake._aguardar_nova_imagem_turno.call_count == 2
    chamada_esq = app_fake._aguardar_nova_imagem_turno.call_args_list[0].kwargs
    chamada_dir = app_fake._aguardar_nova_imagem_turno.call_args_list[1].kwargs
    assert chamada_esq["qtd_imagens_antes"] == 0
    assert chamada_dir["qtd_imagens_antes"] == 1
    assert app_fake.falhas_consecutivas == 0


# --- 15. Retomada no modo Spread ---
def _processar_spreads(app, pdf_path, paginas):
    return app._processar_lista_spreads(
        MagicMock(), pdf_path, paginas, len(paginas), app.pasta_saida / f"{pdf_path.stem} (traduzido)",
        tamanho_lote=12, minutos_pausa=1, timeout_segundos=30, prompt_traducao="prompt",
    )


def test_spread_retoma_apos_erro_sem_regenerar_paginas_prontas(app_fake):
    pdf_path = app_fake.pasta_pdf / "S.pdf"
    paginas = [(n, app_fake.pasta_entrada / f"S-pagina-{n:03d}.jpg") for n in (2, 3)]
    for _, arquivo in paginas:
        _criar_imagem(arquivo, cor=(20, 20, 20))

    def falhar_na_direita(_page, qtd_imagens_antes, destino, timeout_segundos):
        if destino.name.startswith("S-pagina-003"):
            raise TimeoutError("Timeout no 2º turno")
        destino.write_bytes(b"png")

    app_fake._anexar_multiplos_arquivos = MagicMock()
    app_fake._enviar_prompt_mesmo_chat = MagicMock()
    app_fake._aguardar_nova_imagem_turno = MagicMock(side_effect=falhar_na_direita)
    app_fake._processar_pagina = MagicMock(return_value=True)

    with patch("time.sleep"):
        _processar_spreads(app_fake, pdf_path, paginas)
        app_fake._anexar_multiplos_arquivos.reset_mock()
        _processar_spreads(app_fake, pdf_path, paginas)

    app_fake._anexar_multiplos_arquivos.assert_not_called()
    app_fake._processar_pagina.assert_called_once()
    assert app_fake._processar_pagina.call_args.args[2] == paginas[1][1]


def test_spread_pula_arquivadas_e_resolve_folha_em_branco_sem_gemini(app_fake):
    pdf_path = app_fake.pasta_pdf / "S.pdf"
    paginas = [(n, app_fake.pasta_entrada / f"S-pagina-{n:03d}.jpg") for n in (2, 3)]
    _criar_imagem(paginas[0][1], cor=(20, 20, 20))
    _criar_imagem(paginas[1][1], cor=(255, 255, 255))
    pasta_arquivada = app_fake.pasta_saida / "S (traduzido)"
    pasta_arquivada.mkdir()
    (pasta_arquivada / "S-pagina-002_pt.png").write_bytes(b"png")
    app_fake._processar_spread_imagens = MagicMock()

    assert _processar_spreads(app_fake, pdf_path, paginas) == 0

    app_fake._processar_spread_imagens.assert_not_called()
    assert (app_fake.pasta_saida / "S-pagina-003_pt.png").exists()


@pytest.mark.parametrize("anteriores,processadas,segundos", [(3, 5, 3), (1, 3, 1)])
def test_pausa_de_lote_no_spread_ao_cruzar_multiplo(app_fake, anteriores, processadas, segundos):
    with patch("time.sleep") as mock_sleep:
        app_fake._executar_pausa_cadencia(processadas, 4, 0.05, 0.5, anteriores)

    # Lote cruzado: 3s de pausa programada; caso contrário, uma única pausa curta
    assert mock_sleep.call_count == segundos


# --- 16. Parada, navegador e concorrência ---
def _preparar_fluxo(app, paginas: int = 3) -> Path:
    pdf_path = app.pasta_pdf / "Fluxo.pdf"
    with fitz.open() as doc:
        for _ in range(paginas):
            pagina = doc.new_page(width=200, height=300)
            pagina.draw_rect(pagina.rect, color=(0, 0, 0), fill=(0.1, 0.1, 0.1))
        doc.save(str(pdf_path))
    app.entry_lote = MagicMock(get=MagicMock(return_value="12"))
    app.entry_pausa = MagicMock(get=MagicMock(return_value="10"))
    app.entry_timeout = MagicMock(get=MagicMock(return_value="30"))
    app.var_switch_spread = MagicMock(get=MagicMock(return_value=0))
    app._aguardar_login_usuario = MagicMock()
    app._finalizar_ui = MagicMock()
    return pdf_path


def test_parar_durante_extracao_nao_processa_nem_arquiva(app_fake):
    pdf_path = _preparar_fluxo(app_fake)
    app_fake.atualizar_status = MagicMock(
        side_effect=lambda texto, *_: setattr(app_fake, "rodando", not texto.startswith("Extraindo"))
    )
    app_fake._processar_lista_paginas = MagicMock()
    app_fake._verificar_e_arquivar_obra = MagicMock()

    with patch("tradutor_rpg_gui.sync_playwright"):
        app_fake.executar_fluxo(pdf_path, [1, 2, 3], "imagem", "prompt")

    app_fake._processar_lista_paginas.assert_not_called()
    app_fake._verificar_e_arquivar_obra.assert_not_called()
    app_fake._finalizar_ui.assert_called_once_with()
    assert [p.name for p in app_fake.pasta_entrada.iterdir()] == ["Fluxo-pagina-001.jpg"]


@pytest.mark.parametrize(
    "erro",
    [
        PlaywrightError("Target page, context or browser has been closed"),
        PlaywrightTimeoutError("Timeout 15000ms exceeded."),
    ],
)
def test_falha_do_navegador_interrompe_sem_arquivar(app_fake, erro):
    pdf_path = _preparar_fluxo(app_fake)
    app_fake._anexar_e_enviar_prompt = MagicMock(side_effect=erro)

    with patch("tradutor_rpg_gui.sync_playwright"), patch("time.sleep"):
        app_fake.executar_fluxo(pdf_path, [1, 2, 3], "imagem", "prompt")

    assert app_fake._anexar_e_enviar_prompt.call_count == app_fake.max_falhas_consecutivas
    assert pdf_path.exists()
    assert list(app_fake.pasta_saida.iterdir()) == []
    app_fake._finalizar_ui.assert_called_once_with()


def test_nao_inicia_segunda_operacao_enquanto_thread_anterior_esta_viva(app_fake):
    # Estado logo após clicar em Parar: rodando=False, mas a thread ainda não finalizou
    app_fake.rodando = False
    app_fake._operacao_ativa = True
    app_fake.var_nome_pdf = MagicMock()
    app_fake._selecionar_par_txt_terminologia = MagicMock()

    with patch("tkinter.messagebox.showwarning") as aviso:
        app_fake.iniciar_thread()
        app_fake._iniciar_analise_terminologia()
        app_fake._abrir_funcoes_texto()

    app_fake.var_nome_pdf.get.assert_not_called()
    app_fake._selecionar_par_txt_terminologia.assert_not_called()
    assert aviso.call_count == 2
    assert app_fake.rodando is False


# --- 17. Persistência segura e arquivos inválidos ---
def test_gravacao_interrompida_preserva_arquivo_anterior(tmp_path):
    alvo = tmp_path / "Livro-pagina-001_pt.png"
    alvo.write_bytes(b"versao-anterior")

    with pytest.raises(OSError), destino_atomico(alvo) as temporario:
        temporario.write_bytes(b"parcial")
        raise OSError("disco cheio")

    assert alvo.read_bytes() == b"versao-anterior"
    assert list(tmp_path.iterdir()) == [alvo]


def test_falha_na_substituicao_nao_corrompe_txt_reordenado(app_fake):
    arquivo = app_fake.pasta_saida / f"Livro{SUFIXO_TXT_PTBR}"
    original = f"{app_fake._cabecalho_pagina('Livro-pagina-001.jpg')}Um\n"
    arquivo.write_text(original, encoding="utf-8")
    blocos, _ = app_fake._parsear_blocos_txt(arquivo)
    substituir = os.replace

    def falhar_no_txt(origem, destino):
        if Path(destino) == arquivo:
            raise OSError("falha simulada")
        substituir(origem, destino)

    with patch("tradutor.persistencia.os.replace", side_effect=falhar_no_txt), pytest.raises(OSError):
        app_fake._salvar_blocos_ordenados_txt(arquivo, blocos)

    assert arquivo.read_text(encoding="utf-8") == original
    assert not list(app_fake.pasta_saida.glob("*.tmp"))


@pytest.mark.parametrize(
    "conteudo",
    [b"sem secao\n", b"[CONFIG]\ntema = dark\ntema = light\n", b"[CONFIG]\ntema = \xff\n"],
)
def test_ini_invalido_e_preservado_e_recriado(app_fake, tmp_path, conteudo):
    app_fake.arquivo_ini = tmp_path / "tradutor_rpg_gui.ini"
    app_fake.arquivo_ini.write_bytes(conteudo)

    config = app_fake._carregar_ou_criar_ini()

    assert config["CONFIG"]["modo_operacao"] == "imagem"
    [copia] = tmp_path.glob("tradutor_rpg_gui.ini.invalido-*")
    assert copia.read_bytes() == conteudo
    assert len(app_fake._avisos_inicializacao) == 1


def test_ini_aceita_prompt_com_porcentagem(app_fake, tmp_path):
    app_fake.arquivo_ini = tmp_path / "tradutor_rpg_gui.ini"
    config = app_fake._carregar_ou_criar_ini()

    config["CONFIG"]["prompt_imagem"] = "Mantenha 100% do layout"
    app_fake._gravar_ini(config)

    assert app_fake._carregar_ou_criar_ini()["CONFIG"]["prompt_imagem"] == "Mantenha 100% do layout"


@pytest.mark.parametrize("conteudo", [b"{ incompleto", b"[]", b"\xff\xfe"])
def test_prompts_invalidos_nao_impedem_inicializacao(app_fake, conteudo):
    app_fake.arquivo_prompts.write_bytes(conteudo)

    assert app_fake._carregar_prompts_iniciais() == {"imagem": {}, "texto": {}}

    assert not app_fake.arquivo_prompts.exists()
    [copia] = app_fake.diretorio_base.glob("prompts_por_livro.json.invalido-*")
    assert copia.read_bytes() == conteudo