# 🎲 Tradutor Visual de RPG — Gemini Automator

Aplicação desktop em Python com interface gráfica (**CustomTkinter**) que automatiza a tradução visual de livros e suplementos de RPG em PDF para o português do Brasil, preservando o layout original, tipografia, ilustrações e texturas de fundo por meio da edição de imagens do **Google Gemini Web** (**Playwright**).

---

## ✨ Funcionalidades

* **Conversão Automática de PDF (`PyMuPDF`):** Extrai todas as páginas do livro selecionado em imagens `.jpg` de alta nitidez (200 DPI) com numeração sequencial padronizada (`<livro>-pagina-001.jpg`).
* **Seleção Inteligente de Obras:**
  * Bloqueia o início caso a pasta `./livro_pdf` esteja vazia, permitindo importar um PDF diretamente pela interface.
  * Exibe o nome do arquivo em caixa fixa quando há apenas 1 livro na pasta ou converte o campo automaticamente em um **menu dropdown** caso existam múltiplos PDFs, permitindo escolher exatamente qual obra processar.
* **Automação Web com Sessão Persistente (`Playwright`):** Utiliza um perfil dedicado do Chromium (`./perfil_chrome_gemini`), mantendo o login da sua conta Google salvo entre sessões sem consumir créditos extras de API.
* **Controle de Cadência e Proteção contra Rate Limit:**
  * Aplica intervalos aleatórios entre páginas (20s a 35s) e pausas programadas entre lotes (configuráveis em minutos).
  * Monitora respostas do Gemini em tempo real para detectar avisos de limite diário ou timeouts consecutivos, interrompendo a execução com segurança para retomada posterior sem perda de progresso.
* **Retomada Automática:** Ignora páginas já extraídas ou já traduzidas em execuções anteriores.
* **Arquivamento e Biblioteca Integrada:**
  * Ao concluir 100% de um livro, move automaticamente as páginas traduzidas para `./obra_traduzida/<Nome do Livro> (traduzido)` e transfere o PDF original para `./livros_traduzidos_pdf`.
  * Inclui o modal **📚 Livros Traduzidos**, que exibe todas as obras concluídas, a contagem de páginas de cada uma e um botão para abrir o diretório diretamente no Explorador de Arquivos.
* **Configuração Persistente (`.ini`):** Salva diretórios, tamanho de lote, tempo de pausa e prompt personalizado em `tradutor_rpg_gui.ini`.

---

## 📁 Estrutura de Diretórios

Todas as pastas são criadas automaticamente no mesmo diretório onde o script (`.py`) ou executável (`.exe`) estiver localizado:

```text
tradutor_rpg/
├── tradutor_rpg_gui.py          # Código-fonte principal (ou .exe compilado)
├── tradutor_rpg_gui.ini         # Arquivo de configurações persistentes
├── livro_pdf/                   # Coloque aqui o(s) PDF(s) a serem traduzidos
├── livros_traduzidos_pdf/       # PDFs originais movidos após 100% de conclusão
├── obra_original/               # Páginas extraídas do PDF em JPG
├── obra_traduzida/              # Páginas traduzidas e subpastas "<Livro> (traduzido)"
└── perfil_chrome_gemini/        # Dados de sessão e cookies do navegador
```

---

## 🛠️ Requisitos e Instalação

1. **Python 3.10+** instalado no sistema.
2. Instale as dependências via `pip`:

```bash
pip install customtkinter pymupdf playwright
```

3. Instale o navegador Chromium utilizado pelo Playwright:

```bash
playwright install chromium
```

---

## 🚀 Como Usar

### Executando via Python
```bash
python tradutor_rpg_gui.py
```

### Fluxo de Operação
1. Clique em **Selecionar PDF...** (ou coloque um arquivo `.pdf` manualmente dentro da pasta `./livro_pdf`). Caso haja mais de um arquivo na pasta, selecione qual deseja traduzir no menu suspenso.
2. Ajuste, se desejar, a **quantidade de páginas por lote**, o **tempo de pausa entre lotes** e o **Prompt de Tradução**.
3. Clique em **▶ Iniciar Tradução**.
4. Na janela do navegador que será aberta, faça login na sua conta Google (necessário apenas na primeira execução) e clique em **✔ Já fiz Login (Continuar)** na interface do aplicativo.
5. Acompanhe o progresso pelo console integrado. Caso atinja o limite diário do Gemini ou clique em **⏹ Parar**, basta iniciar novamente mais tarde que o programa continuará exatamente da página onde parou.
6. Clique em **📚 Livros Traduzidos** a qualquer momento para visualizar as obras finalizadas e abrir suas pastas.

---

## 📦 Gerando um Executável Standalone (`.exe` no Windows)

Para empacotar a aplicação em um único arquivo `.exe` sem janela de terminal:

```bash
pip install pyinstaller
pyinstaller --noconsole --onefile --clean tradutor_rpg_gui.py
```

O executável será gerado dentro da pasta `dist/tradutor_rpg_gui.exe`. Basta copiá-lo para a pasta desejada e executá-lo.

---

## ⚙️ Exemplo de Configuração (`tradutor_rpg_gui.ini`)

```ini
[PASTAS]
pasta_pdf = ./livro_pdf
pasta_pdf_concluidos = ./livros_traduzidos_pdf
pasta_original = ./obra_original
pasta_traduzida = ./obra_traduzida

[CONFIG]
tamanho_lote = 12
minutos_pausa = 10
prompt = Gere uma nova imagem editando esta página anexada: traduza todos os textos em inglês para o português do Brasil, mantendo exatamente o mesmo layout, arte de fundo, texturas, fontes, cores, silhuetas e números de página. Não responda com texto, apenas gere a imagem traduzida.
```