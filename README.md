# 🎲 Tradutor Visual de RPG — Gemini Automator

Aplicação desktop em Python com interface gráfica (**CustomTkinter**) que automatiza a tradução de livros e suplementos de RPG em PDF para o português do Brasil por meio do **Google Gemini Web** (**Playwright**). Opera em dois modos independentes: **Tradução Visual (Imagem PNG)** — preservando o layout original, tipografia, ilustrações e texturas — e **Extração em Texto (`.txt`)**, gerando arquivos bilíngues sincronizados (original e PT-BR).

---

## ✨ Funcionalidades

- **Dois Modos de Operação (Switch na Interface):**
  - **🖼️ Modo Imagem (PNG):** Envia cada página para edição no Gemini e salva a versão traduzida como `<pagina>_pt.png`. Mantém um prompt exclusivo para tradução visual e **ignora respostas puramente em texto** para garantir a geração da imagem.
  - **📝 Modo Texto (`.txt`):** Extrai o texto original e a tradução em PT-BR utilizando delimitadores (`=== ORIGINAL ===` / `=== TRADUCAO ===`), gravando de forma sincronizada nos arquivos `<livro>-org.txt` e `<livro>-ptbr.txt`. Mantém um prompt dedicado separado no `.ini`.
- **Prompts salvos por livro:** Permite associar o prompt atual ao livro selecionado, com bibliotecas separadas para os modos Imagem e Texto. A associação é carregada automaticamente ao selecionar o PDF; um modal permite pesquisar prompts salvos pelo nome do livro.
- **Interface redimensionável e temas:** A janela pode ser ajustada ao espaço disponível, o campo de prompt cresce junto com ela e o botão no topo alterna entre temas claro e escuro, salvando a preferência.
- **Modo Página Dupla (Spread):** Opcional no modo imagem, envia a página par da esquerda e a página ímpar da direita juntas ao Gemini. A capa é processada isoladamente; os pares seguintes são agrupados como `(2, 3)`, `(4, 5)` e assim por diante, mantendo contexto, glossário e continuidade em dois turnos no mesmo chat. Ao retomar, páginas já traduzidas são puladas e folhas em branco não são enviadas; se restar só uma página do par, ela é processada sozinha.
- **Conversão Automática de PDF (`PyMuPDF`):** Extrai todas as páginas do livro selecionado em imagens `.jpg` de alta nitidez (200 DPI) com numeração sequencial padronizada (`<livro>-pagina-001.jpg`).
- **Seleção Inteligente de Obras e Páginas:**
  - Bloqueia o início caso a pasta `./livro_pdf` esteja vazia, permitindo importar um PDF diretamente pela interface.
  - Exibe o nome do arquivo em caixa fixa quando há apenas 1 livro na pasta ou converte o campo automaticamente em um **menu dropdown** quando existem múltiplos PDFs.
  - Permite filtrar o processamento por **`todas`**, páginas isoladas (ex.: `5`), intervalos (ex.: `5-23`) ou combinações (ex.: `1, 5-23`).
- **Contadores de Progresso em Tempo Real:** Exibe o total de páginas do PDF e o avanço separado por modalidade (`Páginas processadas: Texto [ X / N ] | Imagens [ Y / N ]`), considerando tanto `./obra_traduzida` quanto subpastas já arquivadas.
- **Detecção de Páginas em Branco e Páginas de Arte/Sem Texto:**
  - Detecta automaticamente folhas em branco via análise de pixels (limiar de 99,2% de pixels claros) e pula o envio ao Gemini, registrando `[PÁGINA EM BRANCO]` no `.txt` ou copiando a imagem original como `_pt.png`.
  - No **Modo Texto**, páginas ilustrativas sem texto são registradas como `[Página ilustrativa / sem texto para tradução]` no `-ptbr.txt` para evitar loops de reprocessamento.
  - No **Modo Imagem**, quando o Gemini informa que não há texto para traduzir (ex.: páginas só de arte), copia automaticamente a imagem original como `_pt.png` e avança para a próxima página.
- **Montagem de PDF A4 (`📄 PDF A4`) com Ajuste Proporcional Automático:**
  - Permite selecionar qualquer pasta de imagens e informar no modal o tamanho alvo (padrão `1664 x 2352 px`) e a cor de preenchimento.
  - Verifica todas as imagens e ajusta automaticamente apenas as que diferem do tamanho alvo (`ImageOps.pad` com filtro `LANCZOS`, preservando a proporção). As cópias ajustadas são salvas em `<pasta>_ajustados`, sem alterar os originais.
  - Redimensiona o resultado final para o formato exato A4 em 200 DPI (`1654x2339 px`) e grava `<Nome>_A4.pdf` em ordem natural (sem bordas).
- **Reprocessamento Completo de PDF (`🔄 Reprocessar PDF`):**
  - Abre um modal dedicado (`JanelaReprocessarPDF`) para informar as dimensões alvo em pixels — já preenchido com **`1664 x 2352 px`** como padrão — e escolher a cor de preenchimento (`Branco` ou `Preto`).
  - Extrai todas as páginas do PDF selecionado em 200 DPI, aplica `ImageOps.pad` com filtro `LANCZOS` preservando a proporção, salva as imagens numeradas em `<pasta_do_pdf>/<nome>_<largura>x<altura>/` e remonta um novo arquivo A4 como `<nome>_reprocessado.pdf` (sem sobrescrever o PDF original).
- **Funções de texto (`📝 Funções de texto`):**
  - **Reorganizar páginas:** Ordena numericamente os blocos, remove duplicatas (mantendo a última versão), cria backup `.bak.txt` e sincroniza automaticamente o par `-org.txt` / `-ptbr.txt`, preenchendo páginas ilustrativas faltantes.
  - **Criar/continuar Rosetta Stone:** Compara os textos pareados em inglês e PT-BR com o Gemini em lotes de até 20 páginas. O progresso é salvo por livro; **Parar** interrompe a análise e uma execução posterior pode continuar do próximo lote. Ao concluir, as sugestões aparecem em um modal editável e, após confirmação, são salvas como opção separada **“Glossário para imagem do livro <nome>”**. A opção reutiliza o prompt visual do livro como base ou, se não houver um, o padrão da aplicação; ela não altera o prompt atual. Escolha-a em **Buscar prompt** quando quiser usá-la.
- **Automação Web com Sessão Persistente (`Playwright`):** Utiliza um perfil dedicado do Chromium (`./perfil_chrome_gemini`), mantendo o login da sua conta Google salvo entre sessões.
- **Alertas Sonoros Nativos (Windows):** Emite avisos sonoros (`winsound`) quando aguarda login, ao concluir operações com sucesso (tradução, PDF A4, reprocessamento de PDF, reordenação de TXT) ou em caso de alerta/erro.
- **Controle de Cadência, Timeout e Proteção contra Rate Limit:**
  - Aplica intervalos aleatórios entre páginas (20s a 35s), pausas programadas entre lotes e timeout configurável por página.
  - Monitora avisos de limite diário do Gemini e falhas/timeouts consecutivos, interrompendo a execução com segurança para retomada posterior sem perda de progresso.
- **Log Persistente em Arquivo:** Registra todas as ações com timestamp em `tradutor_rpg_gui.log` de forma thread-safe. O log ao vivo também exibe o horário em cada linha no formato `DD/MM/AA|HH:MM:SS - mensagem`.
- **Arquivamento e Biblioteca Integrada:**
  - Ao concluir 100% de um livro no modo ativo, move automaticamente as imagens `_pt` e arquivos `.txt` para `./obra_traduzida/<Nome do Livro> (traduzido)` e transfere o PDF original para `./livros_traduzidos_pdf`.
  - Inclui o modal **📚 Traduzidos**, listando todas as obras concluídas, contagem de imagens, indicação de arquivos `.txt` e botão para abrir a pasta no Explorador de Arquivos.
- **Configuração Persistente (`.ini`):** Salva diretórios, modo de operação, tamanho de lote, pausa, timeout, filtro de páginas e ambos os prompts em `tradutor_rpg_gui.ini`.
- **Biblioteca de Prompts por Livro (`prompts_por_livro.json`):** Persiste as associações entre nome do livro, modo de operação e texto do prompt, sem alterar o arquivo `.ini`.
- **Gravação segura e recuperação:** TXT, `.ini`, JSON e páginas traduzidas são escritos primeiro em um arquivo `.tmp` e só então substituem o original, evitando arquivos pela metade. Se o `.ini` ou o `prompts_por_livro.json` estiver inválido, o app avisa, preserva uma cópia como `<arquivo>.invalido-<data>` e abre com os valores padrão.

---

## 📁 Estrutura de Diretórios

Todas as pastas e arquivos de controle são criados automaticamente no mesmo diretório onde o script (`.py`) ou executável (`.exe`) estiver localizado:

```text
tradutor_rpg/
├── tradutor_rpg_gui.py          # Ponto de entrada (ou .exe compilado)
├── tradutor/                    # Implementação
│   ├── constantes.py            # Cores, seletores do Gemini e prompts padrão
│   ├── config.py                # .ini e biblioteca de prompts por livro
│   ├── persistencia.py          # Gravação atômica e lock de arquivos
│   ├── navegador.py             # Automação do Gemini (Playwright)
│   ├── fluxo.py                 # Retomada, lotes, spreads e arquivamento
│   ├── pdf.py                   # Extração de páginas, PDF A4 e reprocessamento
│   ├── texto.py                 # Arquivos -org.txt / -ptbr.txt
│   ├── glossario.py             # Rosetta Stone (análise de terminologia)
│   └── ui/                      # Janela principal, ações e modais
├── version.py                   # Versão SemVer exibida no aplicativo
├── tradutor_rpg_gui.spec        # Especificação de empacotamento do PyInstaller
├── tradutor_rpg_gui.ini         # Arquivo de configurações persistentes
├── tradutor_rpg_gui.log         # Histórico completo de execução com timestamps
├── ms-playwright/               # Chromium incluído nos pacotes de release
├── test_tradutor_rpg_gui.py     # Suíte de testes unitários (pytest)
├── livro_pdf/                   # Coloque aqui o(s) PDF(s) a serem traduzidos
├── livros_traduzidos_pdf/       # PDFs originais movidos após 100% de conclusão
├── obra_original/               # Páginas extraídas do PDF em JPG (200 DPI)
├── obra_traduzida/              # Imagens _pt.png, arquivos .txt e subpastas "<Livro> (traduzido)"
└── perfil_chrome_gemini/        # Dados de sessão e cookies do navegador
```

---

## 🛠️ Requisitos e Instalação

1. **Python 3.10+** instalado no sistema.
2. Instale as dependências via `pip`:

```bash
pip install -r requirements.txt
```

1. Instale o navegador Chromium utilizado pelo Playwright:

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

1. Clique em **Selecionar PDF...** (ou coloque um arquivo `.pdf` manualmente dentro da pasta `./livro_pdf`). Caso haja mais de um arquivo na pasta, escolha qual deseja processar no menu suspenso.
2. Selecione o modo desejado no switch **Modo Texto (.txt)**:
   - **Desligado:** Tradução Visual (gera imagens `_pt.png`).
   - **Ligado:** Extração em Texto (gera `-org.txt` e `-ptbr.txt`).
3. No modo imagem, ative opcionalmente **Página Dupla (Spread)** para processar pares de páginas abertas lado a lado. Com o filtro parcial, a capa continua isolada e apenas as páginas selecionadas são agrupadas em pares.
4. Ajuste, se desejar, **Páginas por lote**, **Pausa entre lotes (min)**, **Timeout geração (s)**, o filtro de **Páginas** (`todas`, `5` ou `5-23`) e o **Prompt** do modo ativo. Use **💾 Associar prompt** para salvar esse prompt para o livro selecionado ou **🔎 Buscar prompt** para localizar e carregar um prompt salvo pelo nome do livro.
5. Clique em **▶ Iniciar**.
6. Na janela do navegador que será aberta, faça login na sua conta Google (necessário apenas na primeira execução) e clique em **✔ Já fiz Login** na interface.
7. Acompanhe o progresso pelos contadores da tela e pelo console integrado. Caso atinja o limite do Gemini ou clique em **⏹ Parar**, basta iniciar novamente mais tarde que o programa retomará automaticamente da próxima página pendente.
8. Utilize os botões utilitários a qualquer momento:
   - **📚 Traduzidos:** Abre a lista de obras concluídas com atalho para suas pastas.
   - **📄 PDF A4:** Converte uma pasta de imagens em um PDF A4 sem bordas (`<Nome>_A4.pdf`), verifica as dimensões e ajusta automaticamente as imagens fora do tamanho informado no modal (padrão `1664 x 2352 px`), preservando os originais em `<pasta>_ajustados`.
   - **🔄 Reprocessar PDF:** Abre um modal para definir largura e altura (padrão `1664 x 2352 px`) e cor de preenchimento (`Branco` ou `Preto`), extrai o PDF selecionado, ajusta cada página com `ImageOps.pad` e remonta um novo arquivo `<nome>_reprocessado.pdf`.
   - **📝 Funções de texto:** Abre um modal para reorganizar as páginas dos arquivos TXT ou analisar a consistência dos termos com o Gemini. Revise as sugestões e salve a opção de glossário; selecione-a em **Buscar prompt** para usar, sem substituir o prompt atual.

---

## 🧪 Testes Automatizados

O projeto conta com testes unitários (`pytest` + `unittest.mock`) cobrindo seleção de páginas, extração/delimitadores de texto, reordenação e sincronização de TXT, contadores, detecção de página em branco, geração de PDF A4, tratamento de páginas sem texto/limite de cota, configuração `.ini`, prompts por livro, localização do Chromium portátil, retomada no modo spread, parada durante a extração, falhas do navegador, gravação segura, arquivos de configuração inválidos e regras de versionamento/changelog.

```bash
pip install pytest pytest-cov
pytest -v --cov=tradutor_rpg_gui --cov=tradutor --cov-report=term-missing
```

---

## 📦 Gerando um Executável Standalone (`.exe` no Windows)

Para empacotar a aplicação utilizando o arquivo `tradutor_rpg_gui.spec` (que já inclui `customtkinter`, `pymupdf`, `PIL` e `playwright`):

```bash
pip install pyinstaller
pyinstaller --clean tradutor_rpg_gui.spec
```

O executável será gerado dentro da pasta `dist/tradutor_rpg_gui.exe`. Ele procura primeiro um Chromium na pasta `ms-playwright` ao lado do executável e, se não encontrar, usa os navegadores instalados em `%LOCALAPPDATA%\ms-playwright`.

Para encerrar a instância desse executável e recompilar em um único passo no PowerShell, execute na raiz do projeto:

```powershell
.\recompilar.ps1
```

---

## 📥 Versões e Releases

**Versão atual:** `1.1.3`

Cada push para `main` executa os testes, prepara os pacotes Windows e publica um GitHub Release:

- **Portátil (`.zip`):** executável e Chromium prontos para extrair e executar.
- **Instalador (`.exe`):** instala o aplicativo e o Chromium, com atalho no menu Iniciar e opção de atalho na área de trabalho. A instalação é por usuário e não exige permissões de administrador.

A primeira execução publica o baseline `1.0.0`. Depois, a versão segue SemVer e as mensagens dos commits: `feat:` aumenta a versão minor; `fix:` e outros commits aumentam patch; `!` no cabeçalho ou `BREAKING CHANGE:` aumenta major. A Action atualiza a versão exibida no aplicativo, esta seção e o changelog abaixo.

Não atualize manualmente `version.py` ou a versão/changelog desta seção em branches de trabalho. Após o merge em `main`, a Action calcula o próximo incremento SemVer e atualiza esses arquivos automaticamente.

O repositório precisa permitir que GitHub Actions escreva conteúdo (`contents: write`); regras de proteção de `main` também devem permitir o commit automático da versão.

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
timeout_segundos = 240
paginas = todas
modo_operacao = imagem
tema = dark
prompt_imagem = Gere uma nova imagem editando esta página anexada: traduza todos os textos em inglês para o português do Brasil, mantendo exatamente o mesmo layout, arte de fundo, texturas, fontes, cores, silhuetas e números de página. Não responda com texto, apenas gere a imagem traduzida.
prompt_texto = Extraia todo o texto desta página anexada na língua original e traduza-o fielmente para o português do Brasil, preservando a estrutura de títulos, tabelas e parágrafos. Não gere imagens. Responda EXATAMENTE no formato abaixo usando os delimitadores:
    
    === ORIGINAL ===
    [cole aqui o texto extraído na língua original]
    === FIM_ORIGINAL ===
    
    === TRADUCAO ===
    [cole aqui o texto traduzido para o português do Brasil]
    === FIM_TRADUCAO ===
```

## Changelog

<!-- RELEASE_CHANGELOG:START -->

### 1.1.3 — 2026-12-28
- Merge pull request #4 from andre-s-nascimento/fix/retomada-persistencia-e-modularizacao
- docs: atualiza README com a nova estrutura e a recuperação de arquivos
- refactor: divide o aplicativo em módulos no pacote tradutor
- fix: corrige retomada no spread, parada durante execução e gravação de arquivos

### 1.1.2 — 2026-12-26
- Merge pull request #3 from andre-s-nascimento/fix/release-script-lint-warnings
- refactor: reduce release parser complexity
- fix: address release script lint warnings

### 1.1.1 — 2026-12-26
- Merge pull request #2 from andre-s-nascimento/fix/refatorar-alertas-ruff-sonar
- fix: resolve lint and complexity warnings

### 1.1.0 — 2026-12-24
- feat: tema claro/escuro - log com timestamp

### 1.0.0 — Baseline

- Versão inicial do sistema de releases.

<!-- RELEASE_CHANGELOG:END -->
