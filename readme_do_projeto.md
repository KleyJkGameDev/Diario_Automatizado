# Automação do Diário Escolar (i-Diário / Portabilis)

Ferramenta de automação em **Python + Playwright** para agilizar o lançamento de **Avaliações Numéricas**, **Notas**, **Registros de Conteúdo** e **Frequência** no sistema **i-Diário** (Portabilis).

O projeto foi desenhado com foco em **segurança operacional**, **idempotência** (não duplica registros já lançados), **validação offline** (`DRY-RUN` e autotestes) e **teste controlado** (`--limit 1`), permitindo conferir cada etapa antes de executar em lote.

---

## Sumário

1. [Aviso de Segurança e Privacidade](#aviso-de-segurança-e-privacidade)
2. [Funcionalidades](#funcionalidades)
3. [Pré-requisitos e Instalação](#pré-requisitos-e-instalação)
4. [Como Usar (Menu Interativo)](#como-usar-menu-interativo)
5. [Como Usar (Linha de Comando — CLI)](#como-usar-linha-de-comando--cli)
6. [Ordem Recomendada de Execução](#ordem-recomendada-de-execução)
7. [Como Funciona Internamente](#como-funciona-internamente)
8. [Arquivos Gerados](#arquivos-gerados)
9. [Personalização para Outras Turmas/Períodos](#personalização-para-outras-turmasperíodos)
10. [Roadmap: Evolução para Ferramenta Genérica Multi-Cliente](#roadmap-evolução-para-ferramenta-genérica-multi-cliente)
11. [Solução de Problemas (Troubleshooting)](#solução-de-problemas-troubleshooting)

---

## Aviso de Segurança e Privacidade

> **NUNCA faça commit de arquivos de sessão, logs com dados reais ou HTMLs autenticados no GitHub.**

Antes de publicar ou versionar este repositório, crie um arquivo `.gitignore` contendo:

```gitignore
estado_login.json
perfil_navegador/
*.csv
*.png
diag_*.json
__pycache__/
*.pyc
.env
```

* `estado_login.json` armazena o cookie de sessão autenticada do navegador.
* O script **nunca** armazena senhas em texto puro — o login é feito manualmente pelo usuário no navegador aberto pelo comando `login`.
* URLs e respostas capturadas para diagnóstico passam por sanitização para ocultar tokens CSRF e assinaturas.

---

## Funcionalidades

| Módulo | Rota no i-Diário | O que faz |
| :--- | :--- | :--- |
| **`login`** | `/` | Abre o Chromium para autenticação manual e salva o estado da sessão em `estado_login.json`. |
| **`test-self`** | Offline | Valida datas letivas, feriados, recessos, grade horária, IDs de conteúdos e regras de frequência (0% e 100%). |
| **`avaliacoes`** | `/avaliacoes/novo` | Cria avaliações numéricas por componente curricular, pulando automaticamente avaliações já existentes. |
| **`notas`** | `/avaliacoes` -> `Salvar e lançar notas` | Localiza todas as avaliações do período, abre/cria o diário de notas de cada uma e preenche as notas na faixa configurada. |
| **`conteudos`** | `/registros-de-conteudos-por-disciplina/novo` | Gera o plano pedagógico completo (aulas, revisões, provas, devolutivas e recuperação), marca os conteúdos oficiais e salva o texto de atividades/metodologia. |
| **`frequencia`** | `/diario-de-frequencia/novo` | Lança a presença/ausência da turma por dia e componente curricular, com probabilidade de falta configurável de **0% a 100%** (0% = toda a turma presente). |

---

## Pré-requisitos e Instalação

* **Python 3.10+**
* **Playwright** com navegador **Chromium**

```bash
# 1. Clone o repositório
git clone https://github.com/SEU-USUARIO/SEU-REPOSITORIO.git
cd SEU-REPOSITORIO

# 2. (Opcional, recomendado) Crie e ative um ambiente virtual
python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

# 3. Instale o Playwright e o Chromium
pip install playwright
playwright install chromium
```

Caso queira apontar para outra instância do i-Diário sem editar o código, defina a variável de ambiente `DIARIO_URL`:

```bash
# Windows (PowerShell)
$env:DIARIO_URL="https://idiario.sua-cidade.gov.br"

# Linux / macOS
export DIARIO_URL="https://idiario.sua-cidade.gov.br"
```

---

## Como Usar (Menu Interativo)

Basta executar o script **sem argumentos**:

```bash
python diario_4periodo.py
```

O menu principal reúne todo o fluxo em um só lugar:

```text
============================================================
  AUTOMAÇÃO i-DIÁRIO — 4º PERÍODO (29/10/2026 a 12/01/2027)
============================================================
  1) Fazer login (salvar estado_login.json)
  2) Autotestes offline (validar datas, feriados e IDs)
  3) Avaliações Numéricas   (DRY-RUN / --limit 1 / Completo)
  4) Lançamento de Notas    (DRY-RUN / --limit 1 / Completo)
  5) Registro de Conteúdo   (DRY-RUN / --limit 1 / Completo)
  6) Frequência             (DRY-RUN / --limit 1 / Completo)
  0) Sair
```

Ao escolher qualquer módulo operacional (`3`, `4`, `5` ou `6`), o programa pergunta o modo de execução:
1. **DRY-RUN**: simulação offline, não altera nada no sistema.
2. **Teste real (`--limit 1 --headed`)**: abre o navegador visível e salva apenas **1 registro** para conferência.
3. **Execução completa (`--execute --headed`)**: lança todos os registros pendentes, pulando os que já existem.

---

## Como Usar (Linha de Comando — CLI)

### 1. Validação offline
```bash
python -m py_compile diario_4periodo.py
python diario_4periodo.py test-self
```

### 2. Autenticação
```bash
python diario_4periodo.py login
```

### 3. Avaliações Numéricas
```bash
python diario_4periodo.py avaliacoes                                    # DRY-RUN
python diario_4periodo.py avaliacoes --execute --limit 1 --headed      # Teste real (1 item)
python diario_4periodo.py avaliacoes --execute --headed                # Execução completa
```
*Parâmetro extra:* `--peso 1` (peso numérico da avaliação).

### 4. Lançamento de Notas
```bash
python diario_4periodo.py notas --min-nota 7 --max-nota 10 --seed 42
python diario_4periodo.py notas --min-nota 7 --max-nota 10 --seed 42 --execute --limit 1 --headed
python diario_4periodo.py notas --min-nota 7 --max-nota 10 --seed 42 --execute --headed
```
*Parâmetros extras:* `--min-nota`, `--max-nota`, `--seed` (sorteio reproduzível), `--sobrescrever` (substitui notas já lançadas).

### 5. Registro de Conteúdo
```bash
python diario_4periodo.py conteudos                                    # DRY-RUN (gera plano_4p.csv)
python diario_4periodo.py conteudos --execute --limit 1 --headed       # Teste real (1 item)
python diario_4periodo.py conteudos --execute --headed                 # Execução completa
```
*Parâmetro extra:* `--ate 2027-01-12` (define data limite no formato `AAAA-MM-DD`).

### 6. Frequência
```bash
python diario_4periodo.py frequencia --faltas-pct 0                    # DRY-RUN (0% faltas)
python diario_4periodo.py frequencia --faltas-pct 0 --execute --limit 1 --headed
python diario_4periodo.py frequencia --faltas-pct 0 --execute --headed
```
*Parâmetros extras:*
* `--faltas-pct 0` a `100`: probabilidade de falta em porcentagem (`0` = toda a turma presente).
* `--seed 42`: torna o sorteio reproduzível.
* `--sobrescrever`: permite sobrescrever frequências já lançadas.
* `--ate 2027-01-12`: define data limite.

---

## Ordem Recomendada de Execução

1. `test-self` — garante que não há erros de calendário ou IDs.
2. `login` — gera ou renova `estado_login.json`.
3. `avaliacoes` — cria as avaliações numéricas do período.
4. `notas` — abre cada avaliação criada e lança as notas dos alunos.
5. `conteudos` — lança os registros diários de conteúdo e metodologia.
6. `frequencia` — lança a presença/ausência da turma.

---

## Como Funciona Internamente

O i-Diário utiliza **Rails + jQuery + Select2 v3** (campos `<input type="hidden">` com listas dinâmicas carregadas via AJAX). Para evitar falhas comuns de automação nesse tipo de interface, o script adota estratégias específicas:

* **Registro de Conteúdo (`conteudos`)**:
  * Preenche a **data primeiro** e seleciona a **disciplina depois**, garantindo que a requisição XHR `/conteudos.json` já leve a data definitiva.
  * Monitora respostas XHR via `RastreadorPagina` e, em caso de condição de corrida no DOM, sincroniza `#contents-list` com o payload oficial de `/conteudos.json` e inicializa os eventos nativos (`initializeListEvents`).
  * Valida antes do submit se os checkboxes marcados correspondem **exatamente** aos IDs planejados.
* **Notas (`notas`)**:
  * Como `/diario-de-avaliacoes` só lista avaliações cujo diário já foi aberto, o módulo percorre `/avaliacoes?filter[by_step_id]=...`, abre a edição de cada avaliação e clica em **`Salvar e lançar notas`**, deixando o próprio sistema criar/abrir o diário e redirecionar para a grade de alunos.
* **Proteção contra falhas em cascata**:
  * Todos os módulos abortam automaticamente após **3 erros consecutivos** e salvam screenshots (`erro_*.png`) para facilitar a análise.

---

## Arquivos Gerados

* `estado_login.json` — sessão do navegador (local, não versionar).
* `plano_4p.csv` — prévia completa dos registros de conteúdo gerada no DRY-RUN.
* `log_avaliacoes_4p.csv` — histórico de criação das avaliações (`OK`, `PULADO`, `ERRO`).
* `log_notas_4p.csv` — histórico de lançamento de notas.
* `log_conteudos_4p.csv` — histórico de registros de conteúdo.
* `log_frequencia_4p.csv` — histórico de lançamentos de frequência.
* `erro_*.png` — capturas de tela automáticas em caso de falha.

---

## Personalização para Outras Turmas/Períodos

Na versão atual, os parâmetros ficam concentrados no topo de `diario_4periodo.py`:

* **Datas e Período:** `INICIO`, `FIM`, `PERIODO`, `STEP_ID_4P`, `CLASSROOM_ID`, `GRADE_ID`.
* **Feriados e Recessos:** dicionário `NAO_LETIVOS`.
* **Grade Semanal:** dicionário `HORARIO` (`0`=segunda a `4`=sexta).
* **Disciplinas e IDs de Conteúdo:** dicionário `DISCIPLINAS`.
* **Calendário de Provas:** dicionário `PROVAS`.
* **Alunos (para sorteio quando `--faltas-pct > 0`):** dicionário `ALUNOS_FALTOSOS`.

---

## Roadmap: Evolução para Ferramenta Genérica Multi-Cliente

Este projeto está estruturado para evoluir facilmente de um script específico para uma **ferramenta genérica orientável por arquivos do cliente**:

1. **Separação entre Motor e Configuração (`config.yaml` / `config.json`)**
   * Mover `BASE`, `INICIO`, `FIM`, `NAO_LETIVOS`, `HORARIO`, `PROVAS` e regras pedagógicas para um arquivo externo passado via `--config cliente_x.json`.
2. **Importação Automática de Documentos do Cliente**
   * **Planilhas (`.xlsx` / `.csv`)**: ler grade horária, calendário de provas, lista de faltas reais por data e notas reais por aluno.
   * **Calendário Escolar (`.csv` / `.ics` / `.pdf`)**: extrair automaticamente feriados municipais, recessos e dias letivos.
3. **Descoberta Automática de IDs no i-Diário (`--sync-idiario`)**
   * Novo comando que lê `window.state` e consulta `/planos-de-ensino-por-disciplina` e `/conteudos.json` com a sessão logada do professor, gerando automaticamente o arquivo `config.json` com `classroom_id`, `grade_id`, `step_id` e todos os `content_ids` oficiais da turma — eliminando a necessidade de inspecionar HTML manualmente.
4. **Arquitetura Modular**
   * Dividir o script único em pacote Python (`idiario_bot/` com `config.py`, `planner.py`, `browser.py`, `modules/` e `cli.py`).

---

## Solução de Problemas (Troubleshooting)

* **"Sessão expirada: rode novamente com 'login'"**
  * Execute `python diario_4periodo.py login`, autentique-se novamente e retome o módulo (os itens já lançados serão pulados).
* **0 avaliações encontradas no módulo `notas`**
  * Verifique se `STEP_ID_4P` corresponde ao ID da etapa exibido no filtro de `/avaliacoes` da sua escola e se as avaliações já foram criadas.
* **Erro de "Não encontramos alocação no quadro de aula" na frequência**
  * Confirme se o dia da semana e os números de aula em `HORARIO` batem exatamente com o quadro de horário cadastrado na secretaria da escola.
* **Playwright não encontra o Chromium**
  * Rode `playwright install chromium` no mesmo ambiente Python em que executa o script.