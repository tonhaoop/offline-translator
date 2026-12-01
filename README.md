# Tradutor 100% Offline (ZIM, PDF, TXT e Markdown)

Aplicativo Python modular que traduz artigos da Wikipedia (arquivos `.zim` do Kiwix), arquivos `.pdf` e textos `.txt` / `.md` usando **Argos Translate**, operando **100% offline** após o download único inicial do pacote de idioma.

## Estrutura do Projeto

```text
offline-translator/
├── readers/
│   ├── __init__.py          # Modelos (Document, TextBlock), exceções e dispatcher
│   ├── zim_reader.py        # Leitura de arquivos .zim (python-libzim + BeautifulSoup)
│   ├── pdf_reader.py        # Leitura de .pdf (PyMuPDF) com fallback de OCR (Tesseract)
│   └── text_reader.py       # Leitura de .txt e .md com detecção de codificação
├── tests/
│   ├── fixtures/            # Arquivos curtos de exemplo (.txt, .pdf, .zim)
│   ├── test_text_reader.py
│   ├── test_pdf_reader.py
│   ├── test_zim_reader.py
│   ├── test_translator.py
│   ├── test_exporter.py
│   └── test_cli.py
├── translator.py            # Motor offline Argos Translate, chunking e fallback por bloco
├── exporter.py              # Exportação em .txt, .md e .docx (python-docx)
├── main.py                  # Interface CLI (argparse + barra de progresso tqdm)
├── app.py                   # Interface web opcional com Streamlit
├── launcher.pyw             # Lançador desktop sem console (Streamlit + pywebview)
├── criar_atalho.py          # Gera app_icon.ico e cria o atalho na Área de Trabalho
├── app_icon.ico             # Ícone do aplicativo gerado via Pillow
├── requirements.txt         # Dependências Python
├── pytest.ini               # Configuração do pytest
└── README.md
```

---

## Instalação

### 1. Criar ambiente virtual e instalar dependências

No PowerShell (Windows):

```powershell
cd C:\Users\tadas\.gemini\antigravity\scratch\offline-translator
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 2. OCR opcional (Tesseract) para PDFs escaneados

Para PDFs com texto selecionável, o `PyMuPDF` já funciona nativamente. Se um PDF for escaneado (sem texto extraível):
- O aplicativo avisa o usuário automaticamente.
- Se o **Tesseract OCR** estiver instalado no sistema e disponível no `PATH`, o `readers/pdf_reader.py` usa OCR como alternativa automaticamente.
- No Windows, você pode instalar o Tesseract (por exemplo, via instalador UB Mannheim) e garantir que a pasta contendo `tesseract.exe` esteja no `PATH`, além dos arquivos de idioma desejados (como `eng` ou `por`).

---

## Passo Inicial Único (Requer Internet)

O Argos Translate precisa baixar o pacote do par de idiomas desejado **uma única vez** (este passo exige conexão com a internet). Depois de instalado, o modelo fica salvo localmente e o programa não precisa mais de internet.

Baixar e instalar o pacote de idiomas antecipadamente (exemplo: Inglês → Português):

```powershell
python main.py --download-only -s en -t pt
```

> Se você rodar uma tradução diretamente sem ter baixado o pacote antes, o programa exibirá um aviso informando que a primeira execução precisa de internet e fará o download automaticamente (a menos que `--offline` seja passado).

---

## Uso 100% Offline (CLI)

Após baixar o modelo, você pode inclusive passar `--offline` para garantir que nenhuma tentativa de conexão seja feita.

### 1. Traduzir arquivos `.txt` ou `.md`

```powershell
python main.py tests\fixtures\sample.txt -s en -t pt -o saida -f md --offline
```

### 2. Traduzir um `.pdf` para Word (`.docx`)

```powershell
python main.py tests\fixtures\sample.pdf -s en -t pt -o saida -f docx --offline
```

Para PDFs escaneados usando Tesseract em outro idioma de OCR:

```powershell
python main.py documento_escaneado.pdf -s en -t pt -o saida -f txt --ocr-lang eng --offline
```

### 3. Trabalhar com arquivos `.zim` (Kiwix / Wikipedia)

Listar artigos disponíveis (com filtro opcional):

```powershell
python main.py tests\fixtures\sample.zim --list-articles
python main.py tests\fixtures\sample.zim --list-articles --search "Solar" --limit 20
```

Traduzir um único artigo por título:

```powershell
python main.py tests\fixtures\sample.zim --article "Solar System" -s en -t pt -o saida -f md --offline
```

Traduzir todos os artigos (ou limitar com `--limit` / `--search` para testar antes de arquivos grandes):

```powershell
python main.py tests\fixtures\sample.zim --all -s en -t pt -o saida -f md --offline
python main.py wikipedia_en.zim --all --limit 10 -s en -t pt -o saida -f docx --offline
```

### Opções principais da CLI

| Parâmetro | Descrição | Padrão |
| --- | --- | --- |
| `input` | Arquivo `.zim`, `.pdf`, `.txt` ou `.md` | — |
| `-s`, `--source` | Idioma de origem (código ISO, ex.: `en`) | `en` |
| `-t`, `--target` | Idioma de destino (código ISO, ex.: `pt`) | `pt` |
| `-o`, `--output` | Pasta de saída (um arquivo por artigo) | `Documentos\Traducoes Offline` |
| `-f`, `--format` | Formato de saída: `txt`, `md` ou `docx` | `md` |
| `--article` | Título do artigo (apenas `.zim`) | — |
| `--all` | Traduz todos os artigos do `.zim` | `False` |
| `--list-articles` | Lista títulos de artigos do `.zim` | `False` |
| `--search` | Filtra títulos no `.zim` | — |
| `--limit` | Limite de artigos no `.zim` | sem limite |
| `--ocr-lang` | Idioma do Tesseract OCR | `eng` |
| `--download-only` | Baixa apenas o pacote do par de idiomas | `False` |
| `--offline` | Exige que o pacote já esteja instalado | `False` |
| `--log-file` | Grava avisos e erros em arquivo | — |

---

## Aplicativo Desktop no Windows (Dois Cliques, Sem Terminal)

Você pode abrir o **Tradutor Offline** diretamente por um atalho na Área de Trabalho, sem abrir janela de console, usando uma janela própria (`pywebview` / Edge WebView2) que encerra o servidor local automaticamente ao ser fechada.

### Passo 1 — Criar o atalho (executar uma única vez)

No diretório do projeto, execute:

```powershell
.\.venv\Scripts\python.exe criar_atalho.py
```

Esse script gera o ícone `app_icon.ico` com Pillow e cria o atalho **"Tradutor Offline"** na sua Área de Trabalho apontando para `.venv\Scripts\pythonw.exe` executando `launcher.pyw`.

### Passo 2 — Usar o aplicativo

Dê **dois cliques** no atalho **"Tradutor Offline"** na Área de Trabalho:
- O `launcher.pyw` inicia o Streamlit (`localhost:8501`) em segundo plano sem console, aguarda o servidor ficar pronto e abre a janela **"Tradutor Offline"**.
- Se a porta `8501` já estiver em uso, ele apenas abre a interface sem iniciar um segundo servidor.
- Ao fechar a janela, o servidor iniciado pelo lançador é encerrado automaticamente sem deixar processos órfãos.
- Caso o `pywebview` não esteja disponível por algum motivo, o lançador abre no navegador padrão como alternativa.

### No Ubuntu / Linux (atalho `.desktop` opcional)

Se quiser abrir com dois cliques na Área de Trabalho do Ubuntu após clonar e instalar o `.venv`:

1. Crie o arquivo `~/Desktop/tradutor-offline.desktop` (substituindo `/caminho/para/offline-translator` pelo caminho real da pasta):

```ini
[Desktop Entry]
Name=Tradutor Offline
Comment=Tradutor 100% offline (ZIM, PDF, TXT e Markdown)
Exec=/caminho/para/offline-translator/.venv/bin/python /caminho/para/offline-translator/launcher.pyw
Path=/caminho/para/offline-translator
Terminal=false
Type=Application
```

2. Dê permissão de execução:

```bash
chmod +x ~/Desktop/tradutor-offline.desktop
```

*(No gerenciador de arquivos do Ubuntu, clique com o botão direito no ícone e selecione **Permitir iniciar**, se solicitado.)*

---

## Interface Web Opcional (Via Terminal)

Se preferir iniciar o Streamlit manualmente pelo terminal:

```powershell
streamlit run app.py
```

---

## Sobre Gerar um Executável Único (PyInstaller — Etapa 2)

Avaliação técnica de empacotamento com PyInstaller para este projeto: **não recomendado / inviável na prática** pelos seguintes motivos observados no ambiente:

1. **Volume das dependências (~1,43 GB em `site-packages`)**: o `argostranslate` depende de PyTorch, CTranslate2, Stanza e spaCy, somados a ONNX Runtime (PyMuPDF), PyArrow/Pandas (Streamlit) e `pythonnet`/`clr_loader` (`pywebview`). Um `--onefile` geraria um executável enorme e lento para descompactar a cada abertura.
2. **Metadados e assets do Streamlit**: o Streamlit exige coleta completa de arquivos estáticos de frontend e metadados (`importlib.metadata`) em tempo de execução, sendo propenso a quebras silenciosas em empacotamentos congelados.
3. **DLLs nativas e modelos externos**: bibliotecas com bindings C++/CLR (`libzim`, `ctranslate2`, `pythonnet`) exigem hooks específicos e, ainda assim, os modelos de idiomas do Argos Translate continuam armazenados fora do executável na pasta de dados do usuário.

Por isso, a solução com `launcher.pyw` + `.venv\Scripts\pythonw.exe` + atalho na Área de Trabalho entrega exatamente a mesma experiência de aplicativo desktop com dois cliques, inicialização rápida e zero risco de quebra por empacotamento.

---

## Testes Automatizados

Antes de processar arquivos `.zim` grandes da Wikipedia, valide os módulos com os testes e com os arquivos curtos em `tests/fixtures/`:

```powershell
pytest -v
```

Os testes cobrem:
- Detecção de codificação (UTF-8 e Latin-1/Windows-1252), Markdown e tratamento de arquivos binários/corrompidos (`tests/test_text_reader.py`).
- Extração de PDF textual, detecção de PDF escaneado com e sem Tesseract OCR e erro de PDF corrompido (`tests/test_pdf_reader.py`).
- Listagem, busca, iteração e limpeza HTML com BeautifulSoup em arquivos `.zim` (`tests/test_zim_reader.py`).
- Chunking por sentença/tamanho, preservação de ordem/estrutura e fallback mantendo o texto original quando um bloco falha (`tests/test_translator.py`).
- Exportação em `.txt`, `.md` e `.docx` com sanitização de nomes de arquivo (`tests/test_exporter.py`).
- Fluxo ponta a ponta da CLI e tratamento de erros (`tests/test_cli.py`).
