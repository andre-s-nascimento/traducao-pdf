import configparser
from pathlib import Path
from unittest.mock import MagicMock, patch

import pymupdf as fitz
import pytest
from PIL import Image

from tradutor_rpg_gui import (
    SUFIXO_TXT_ORIGINAL,
    SUFIXO_TXT_PTBR,
    TradutorRPGGui,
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
    app.prompts_por_livro = {"imagem": {}, "texto": {}}

    for p in (
        app.pasta_pdf,
        app.pasta_pdf_concluidos,
        app.pasta_entrada,
        app.pasta_saida,
        app.perfil_chrome,
    ):
        p.mkdir(parents=True, exist_ok=True)

    app.rodando = True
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

    with patch("tradutor_rpg_pdf.messagebox.showinfo"):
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
    with patch("tradutor_rpg_translation.time.sleep"):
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
    with patch("tradutor_rpg_translation.time.sleep"):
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
    app_fake.txt_prompt = MagicMock()
    app_fake.txt_prompt.get.return_value = "Prompt personalizado"

    with patch("tradutor_rpg_prompts.messagebox.showinfo"):
        app_fake._salvar_prompt_do_livro_atual()

    assert app_fake._obter_prompt_associado("Livro RPG", "imagem") == "Prompt personalizado"
    assert app_fake.arquivo_prompts.exists()


def test_carregar_prompts_por_livro_rejeita_json_invalido(app_fake, tmp_path):
    app_fake.arquivo_prompts = tmp_path / "prompts_por_livro.json"
    app_fake.arquivo_prompts.write_text("{ inválido", encoding="utf-8")

    with pytest.raises(ValueError, match="Não foi possível carregar"):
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

    app_fake._salvar_ini()
    lido = configparser.ConfigParser()
    lido.read(app_fake.arquivo_ini, encoding="utf-8")
    assert lido["CONFIG"]["tamanho_lote"] == "8"
    assert lido["CONFIG"]["modo_operacao"] == "texto"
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
    with patch("tradutor_rpg_translation.time.sleep"):
        app_fake._aguardar_e_processar_resposta(page, pdf_path, origem, destino, timeout_segundos=6, modo="texto")

    assert "Oi" in (app_fake.pasta_saida / f"T{SUFIXO_TXT_PTBR}").read_text(encoding="utf-8")
    assert "Hi" in (app_fake.pasta_saida / f"T{SUFIXO_TXT_ORIGINAL}").read_text(encoding="utf-8")


# --- 13. Processamento de lista, cadência e log ---
def test_executar_pausa_cadencia_e_log(app_fake, tmp_path):
    app_fake.arquivo_log = tmp_path / "app.log"
    app_fake._lock_log = __import__("threading").Lock()
    app_fake._gravar_linha_arquivo_log("Linha teste")
    assert "Linha teste" in app_fake.arquivo_log.read_text(encoding="utf-8")

    with patch("tradutor_rpg_translation.time.sleep") as mock_sleep:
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


def test_anexar_arquivo_direto_reusa_upload_compartilhado(app_fake, tmp_path):
    page = MagicMock()
    arquivo = tmp_path / "pagina.jpg"
    app_fake._anexar_multiplos_arquivos = MagicMock()

    app_fake._anexar_arquivo_direto(page, arquivo)

    app_fake._anexar_multiplos_arquivos.assert_called_once_with(page, [arquivo])


def test_enviar_prompt_usa_editor_compartilhado(app_fake):
    page = MagicMock()
    caixa_texto = MagicMock()
    page.locator.return_value.first = caixa_texto

    with patch("tradutor_rpg_translation.time.sleep"):
        app_fake._enviar_prompt(page, "Prompt de teste", "Aguardando...")

    page.locator.assert_called_once_with('div[contenteditable="true"], rich-textarea div[role="textbox"]')
    caixa_texto.click.assert_called_once()
    caixa_texto.fill.assert_called_once_with("Prompt de teste")
    caixa_texto.press.assert_called_once_with("Enter")
    app_fake.log.assert_called_with("Aguardando...")


def test_processar_spread_imagens_dois_turnos(app_fake):
    pdf_path = app_fake.pasta_pdf / "S.pdf"
    p2 = app_fake.pasta_entrada / "S-pagina-002.jpg"
    p3 = app_fake.pasta_entrada / "S-pagina-003.jpg"

    page = MagicMock()
    page.locator.return_value.count.return_value = 1  # simula 1 imagem após o 1º turno

    app_fake._anexar_multiplos_arquivos = MagicMock()
    app_fake._enviar_prompt_mesmo_chat = MagicMock()
    app_fake._aguardar_nova_imagem_turno = MagicMock()

    with patch("tradutor_rpg_translation.time.sleep"):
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