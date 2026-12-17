# Guia: Gerar PDF do Manual, Compilar o `.exe` e Publicar no GitHub

Este guia rápido ensina como transformar o `README.md` em **PDF**, gerar o executável **`idiario-automacao.exe`** e publicar o **iDailyPro_** no GitHub para compartilhar com outros professores.

---

## 1. Como gerar o PDF a partir do `README.md`

Escolha a forma mais prática no seu computador:

### Opção 1 — Pelo VS Code (mais bonito e rápido)
1. Instale a extensão **Markdown PDF** (`yzane.markdown-pdf`) no VS Code.
2. Abra o arquivo `README.md`.
3. Pressione `Ctrl + Shift + P`, digite `Markdown PDF: Export (pdf)` e pressione **Enter**.
4. O arquivo `README.pdf` será criado automaticamente na mesma pasta.

### Opção 2 — Pelo navegador (sem instalar nada)
1. Abra o `README.md` no GitHub (ou em qualquer visualizador Markdown).
2. Pressione `Ctrl + P` → Destino: **Salvar como PDF** → **Salvar**.

---

## 2. Como fazer a Build do Executável (`.exe`)

No terminal (CMD ou PowerShell), dentro da pasta `idiario-automacao`:

```bash
# 1. Instale as ferramentas de desenvolvimento (PyInstaller e Pytest)
pip install -r requirements-dev.txt

# 2. Rode os 27 testes antes de compilar para garantir que está tudo 100%
python -m unittest discover -s tests -v

# 3. Gere o executável único
python build_exe.py
```

Ao terminar, o executável estará pronto em:
`dist/idiario-automacao.exe`

### Como testar o executável antes de compartilhar
1. Crie uma pasta temporária de teste (ex.: `C:\Teste_iDailyPro`).
2. Copie `dist/idiario-automacao.exe` e a pasta `config.example` para lá.
3. Clique duas vezes em `idiario-automacao.exe` e verifique se a tela de abertura e o menu abrem normalmente.

> **Importante:** o PyInstaller empacota o Python e todas as bibliotecas (`rich`, `openpyxl`, `playwright`), mas o navegador Chromium do Playwright (~150 MB) continua sendo instalado separadamente na máquina do usuário com `playwright install chromium`.

---

## 3. Como publicar e compartilhar no GitHub com segurança

### Passo 1: Conferir se nenhum dado pessoal vai subir
Antes de fazer `git commit`, rode:
```bash
git status
```
**Confirme que NÃO aparecem na lista:**
* `estado_login.json`
* `config/` (com dados reais da sua turma)
* `logs/` ou `relatorios/`

*(Eles já estão protegidos no `.gitignore`, mas sempre vale conferir!)*

### Passo 2: Enviar o código para o GitHub
```bash
git add .
git commit -m "Release v1.0.0 - iDailyPro_ completo com TUI, sync de calendário, planilhas e relatórios"
git push origin main
```

### Passo 3: Criar uma Release com o `.exe` e o `README.pdf`
1. Acesse seu repositório no GitHub.
2. No menu direito, clique em **Releases** → **Create a new release**.
3. Em **Tag**, crie `v1.0.0` e dê o título **iDailyPro_ v1.0.0**.
4. Arraste para a área de anexos:
   * `dist/idiario-automacao.exe`
   * `README.pdf` (Manual do Professor)
5. Clique em **Publish release**.

Pronto! Agora você pode compartilhar o link da Release com qualquer professor — eles só precisarão baixar o `.exe` e o `README.pdf`.