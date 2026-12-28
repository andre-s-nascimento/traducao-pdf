"""Cores, seletores do Gemini, nomes de arquivos e prompts padrão."""

COR_TEXTO_SECUNDARIO = ("#5F6B73", "#A0A0A0")
COR_TEXTO_AZUL = ("#1565C0", "#90CAF9")
COR_TEXTO_VERDE = ("#00796B", "#80CBC4")
COR_BOTAO_SECUNDARIO = ("#546E7A", "#455A64")
COR_BOTAO_SECUNDARIO_HOVER = ("#455A64", "#263238")
COR_BOTAO_AZUL = ("#1565C0", "#1565C0")
COR_BOTAO_AZUL_HOVER = ("#0D47A1", "#0D47A1")
COR_BOTAO_VERDE = ("#2E7D32", "#2E7D32")
COR_BOTAO_VERDE_HOVER = ("#1B5E20", "#1B5E20")
COR_BOTAO_ROXO = ("#7B1FA2", "#6A1B9A")
COR_BOTAO_ROXO_HOVER = ("#4A148C", "#4A148C")
COR_BOTAO_TEAL = ("#00897B", "#00695C")
COR_BOTAO_TEAL_HOVER = ("#00695C", "#004D40")
COR_BOTAO_CIANO = ("#00838F", "#00838F")
COR_BOTAO_CIANO_HOVER = ("#006064", "#006064")
COR_BOTAO_VERMELHO = ("#C62828", "#C62828")
COR_BOTAO_VERMELHO_HOVER = ("#8E0000", "#8E0000")
COR_FRAME_MODO = ("#E8EDF2", "#23272D")

SELETOR_INPUT_ARQUIVO = 'input[type="file"]'
SELETOR_CAIXA_TEXTO = 'div[contenteditable="true"], rich-textarea div[role="textbox"]'
URL_GEMINI = "https://gemini.google.com/app"
PADRAO_GLOB_PDF = "*.pdf"
SELETOR_RESPOSTA_MODELO = "message-content, model-response"
SELETOR_IMAGENS_GERADAS = 'generated-image img, single-image img, img[src*="googleusercontent.com/gg/"]'
SUFIXO_TXT_ORIGINAL = "-org.txt"
SUFIXO_TXT_PTBR = "-ptbr.txt"
GLOSSARIO_INICIO = "=== GLOSSÁRIO DO LIVRO: INÍCIO ==="
GLOSSARIO_FIM = "=== GLOSSÁRIO DO LIVRO: FIM ==="
GLOSSARIO_PAGINAS_POR_LOTE = 20
EXTENSOES_TRADUZIDAS = (".png", ".jpg", ".jpeg")
EXTENSOES_IMAGEM = {*EXTENSOES_TRADUZIDAS, ".webp"}
EXTENSOES_IMAGEM_A4 = {*EXTENSOES_IMAGEM, ".bmp"}

PROMPT_IMAGEM_PADRAO = (
    "Gere uma nova imagem editando esta página anexada: traduza todos os textos em inglês "
    "para o português do Brasil, mantendo exatamente o mesmo layout, arte de fundo, texturas, "
    "fontes, cores, silhuetas e números de página. Não responda com texto, apenas gere a imagem traduzida."
)

PROMPT_TEXTO_PADRAO = (
    "Extraia todo o texto desta página anexada na língua original e traduza-o fielmente para o português do Brasil, "
    "preservando a estrutura de títulos, tabelas e parágrafos. Não gere imagens. "
    "Responda EXATAMENTE no formato abaixo usando os delimitadores:\n\n"
    "=== ORIGINAL ===\n"
    "[cole aqui o texto extraído na língua original]\n"
    "=== FIM_ORIGINAL ===\n\n"
    "=== TRADUCAO ===\n"
    "[cole aqui o texto traduzido para o português do Brasil]\n"
    "=== FIM_TRADUCAO ==="
)
