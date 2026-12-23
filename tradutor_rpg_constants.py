"""Constantes compartilhadas pela interface e pelos fluxos de processamento."""

SELETOR_INPUT_ARQUIVO = 'input[type="file"]'

URL_GEMINI = "https://gemini.google.com/app"

PADRAO_GLOB_PDF = "*.pdf"

SELETOR_RESPOSTA_MODELO = "message-content, model-response"

SELETOR_IMAGENS_GERADAS = 'generated-image img, single-image img, img[src*="googleusercontent.com/gg/"]'

SUFIXO_TXT_ORIGINAL = "-org.txt"

SUFIXO_TXT_PTBR = "-ptbr.txt"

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
