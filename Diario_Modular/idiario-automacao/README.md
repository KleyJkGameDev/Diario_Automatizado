# iDailyPro_ — Guia Completo de Automação para o i-Diário (Portabilis)

O **iDailyPro_** é um assistente de terminal moderno criado para facilitar a rotina de professores que utilizam o sistema **i-Diário (Portabilis)**. Ele automatiza tarefas repetitivas — como criar avaliações, lançar notas, registrar conteúdos, lançar frequências, cadastrar planos de ensino e baixar relatórios em PDF — mantendo total controle e segurança em cada etapa.

> **Para quem é este guia?**
> Este manual foi escrito para **qualquer professor**, mesmo que você nunca tenha usado Python ou o terminal antes. Siga os passos na ordem e você conseguirá usar a ferramenta sem dificuldades.

---

## Sumário

1. [O que o iDailyPro_ faz por você](#1-o-que-o-idailypro_-faz-por-você)
2. [Requisitos e Instalação (Passo a Passo no Windows)](#2-requisitos-e-instalação-passo-a-passo-no-windows)
3. [Primeiros Passos: Login e Autodescoberta](#3-primeiros-passos-login-e-autodescoberta)
4. [Guia do Menu Interativo (Opção por Opção)](#4-guia-do-menu-interativo-opção-por-opção)
5. [Trabalhando com Planilhas Excel (.xlsx)](#5-trabalhando-com-planilhas-excel-xlsx)
6. [Planos de Ensino a partir de PDF/Word (Pré-Plano)](#6-planos-de-ensino-a-partir-de-pdfword-pré-plano)
7. [Troca de Períodos e Proteção contra Erros](#7-troca-de-períodos-e-proteção-contra-erros)
8. [Usando em Mais de Uma Turma](#8-usando-em-mais-de-uma-turma)
9. [Referência Rápida de Comandos (CLI)](#9-referência-rápida-de-comandos-cli)
10. [Solução de Problemas Comuns (FAQ)](#10-solução-de-problemas-comuns-faq)
11. [Segurança, Privacidade e Testes](#11-segurança-privacidade-e-testes)

---

## 1. O que o iDailyPro_ faz por você

* **Autodescoberta inteligente (`sync`):** conecta-se à sua conta do i-Diário e lê sozinho a turma, os períodos letivos, os prazos de lançamento, o número de aulas por turno, os feriados/recessos do calendário escolar, as disciplinas, os conteúdos oficiais, a metodologia dos seus planos e a lista de alunos.
* **Simulação segura (`DRY-RUN`):** antes de enviar qualquer dado para o i-Diário, você pode simular tudo offline para conferir datas, aulas e avaliações sem risco de errar.
* **Planilhas Excel amigáveis:** permite editar horários, datas de provas, feriados, **notas reais** e **faltas reais** diretamente no Excel ou LibreOffice.
* **Extrator de Planos de Ensino:** lê seus documentos oficiais (`.pdf`, `.docx`, `.txt` ou `.md`), separa automaticamente Unidade Temática, Conteúdos, Objetivos, Metodologia, Avaliação e Referências e cadastra no sistema.
* **Lançamento automático completo:** cria Avaliações Numéricas, lança Notas, registra Conteúdos (organizando ensino, revisão, prova e recuperação) e lança Frequência.
* **Painel de Auditoria (`status`):** mostra em porcentagem (`%`) o que já foi lançado e o que ainda está pendente.
* **Download de Relatórios PDF (`relatorios`):** baixa automaticamente os PDFs de Planos de Ensino e Registro de Frequência organizados por período.

---

## 2. Requisitos e Instalação (Passo a Passo no Windows)

### Opção A — Usando o Executável (`.exe`) — *Mais fácil para leigos*

Se você baixou a versão pronta (`idiario-automacao.exe`) na aba **Releases** do GitHub:
1. Crie uma pasta no seu computador (exemplo: `C:\iDailyPro`).
2. Coloque o arquivo `idiario-automacao.exe` dentro dela.
3. Na primeira vez, é necessário ter o navegador Chromium do Playwright instalado. Se o programa avisar que o navegador não foi encontrado, abra o **Prompt de Comando** na pasta e execute:
   ```bash
   playwright install chromium
   ```
4. Clique duas vezes em `idiario-automacao.exe` para abrir o menu interativo.

---

### Opção B — Rodando pelo Código-Fonte (Python)

#### Passo 1: Instalar o Python
1. Acesse [python.org/downloads](https://www.python.org/downloads/) e baixe o Python (versão 3.10 ou superior).
2. Ao abrir o instalador, **marque obrigatoriamente a caixinha `Add python.exe to PATH`** na parte inferior da tela.
3. Clique em **Install Now** e aguarde concluir.

#### Passo 2: Baixar o projeto
Baixe o arquivo `.zip` do projeto e extraia em uma pasta simples (ex.: `C:\iDailyPro`), ou clone pelo Git:
```bash
git clone <URL-DO-REPOSITORIO>
cd idiario-automacao
```

#### Passo 3: Instalar as dependências
1. Abra a pasta do projeto no Explorador de Arquivos.
2. Clique na barra de endereço da pasta, digite `cmd` e pressione **Enter**.
3. Na tela preta que abrir, digite os comandos abaixo um por vez (pressionando **Enter** após cada um):

```bash
pip install -r requirements.txt
playwright install chromium
```

*(Opcional)* Se quiser usar o extrator de Planos de Ensino com arquivos **PDF** ou **Word (.docx)**, instale também:
```bash
pip install pypdf python-docx
```

---

## 3. Primeiros Passos: Login e Autodescoberta

Para abrir o programa, digite no terminal:
```bash
python main.py
```

Você verá a tela de abertura do **iDailyPro_** e, em seguida, o **Menu Principal**. Na primeira vez que usar o programa, siga esta ordem:

1. **Opção `1` — Login:**
   * O programa pedirá o endereço (URL) do i-Diário do seu município (ex.: `https://idiario.semed.bacabal.ma.gov.br`).
   * Uma janela do navegador vai abrir. Faça login normalmente com seu usuário e senha de **Professor**.
   * Depois de entrar na tela inicial do i-Diário, volte ao terminal e pressione **Enter**.
   * Sua sessão ficará salva no arquivo `estado_login.json` (você não precisará digitar senha toda hora).

2. **Opção `2` — Sync (Autodescoberta):**
   * Escolha sua turma e o período letivo (o programa já mostra quais períodos estão **ABERTO** em verde e quais estão **ENCERRADO** em vermelho).
   * Aguarde as barras de progresso terminarem. O programa salvará automaticamente tudo na pasta `config/`.

3. **Ajuste sua grade de horários e datas de provas:**
   * Use a **Opção `4` (Planilhas Excel)** para exportar `config/modelo_turma.xlsx`, preencher no Excel e importar de volta — ou use a **Opção `3` (Assistente Interativo)** direto pelo terminal.

4. **Opção `14` — Autotestes Offline:**
   * Confere se nenhuma prova caiu em feriado ou dia sem aula e se todas as configurações estão corretas.

---

## 4. Guia do Menu Interativo (Opção por Opção)

### Bloco 1 — Configuração & Auditoria
* **`1` Login:** abre o navegador para autenticar e salvar a sessão local.
* **`2` Sync (Autodescoberta):** sincroniza turma, calendário, feriados/recessos, conteúdos oficiais, metodologias e alunos.
* **`3` Assistente Interativo:** permite editar feriados, recessos, horários, avaliações e alunos faltosos sem abrir arquivos manualmente.
* **`4` Planilhas Excel (.xlsx):**
  * *Exportar modelo de Configuração:* cria `modelo_turma.xlsx` para edição no Excel.
  * *Importar planilha de Configuração:* traz suas edições do Excel para o sistema.
  * *Exportar planilha de Notas e Faltas Reais:* cria `notas_e_faltas.xlsx` com os nomes dos seus alunos.
* **`5` Pré-Plano de Ensino:** lê um arquivo `.pdf`, `.docx`, `.txt` ou `.md` e gera um rascunho estruturado em `config/pre_planos/`.
* **`6` Painel de Auditoria:** mostra uma tabela com o total planejado, lançado, pendente e `%` de conclusão (offline pelos logs ou `--online` ao vivo no i-Diário).

### Bloco 2 — Lançamento no i-Diário
*Em todos os módulos abaixo, você sempre poderá escolher entre:*
1. **`DRY-RUN`:** apenas simula na tela (não altera nada no i-Diário).
2. **`Teste real (--limit 1)`:** envia apenas **1 registro** com o navegador visível para você conferir se está perfeito.
3. **`Execução completa`:** envia todos os registros pendentes automaticamente (pulando os que já existem).

* **`7` Planos de Ensino:** envia os JSONs gerados na opção `5` para o i-Diário. *(Dica: após cadastrar planos novos, rode a opção `2` Sync novamente para puxar os novos IDs de conteúdo).*
* **`8` Avaliações Numéricas:** cria todas as avaliações planejadas em `avaliacoes.csv`.
* **`9` Lançamento de Notas:** lança as notas dos alunos usando sua **planilha real** (`notas_e_faltas.xlsx`) ou sorteio dentro de uma faixa configurável (ex.: 7 a 10).
* **`10` Registro de Conteúdo:** registra as aulas dia a dia até a data limite segura (`min(hoje, fim do período)`), vinculando os conteúdos oficiais e as atividades da metodologia.
* **`11` Frequência:** lança a frequência das aulas usando sua **planilha real de faltas** ou uma porcentagem configurável (ex.: `0%` para todos presentes).

### Bloco 3 — Relatórios, Pipeline & Testes
* **`12` Relatórios PDF:** baixa os PDFs de Planos de Ensino e Registro de Frequência para a pasta `relatorios/<periodo>p/`.
* **`13` Rodar Tudo (Pipeline):** executa automaticamente na ordem correta: `Avaliações → Notas → Conteúdos → Frequência`.
* **`14` Autotestes Offline:** valida toda a configuração sem acessar a internet.
* **`P` Trocar Período:** alterna rapidamente entre 1º, 2º, 3º e 4º período.
* **`0` Sair:** encerra o programa.

---

## 5. Trabalhando com Planilhas Excel (.xlsx)

### Planilha de Configuração (`modelo_turma.xlsx`)
Gerada pela opção **`4 → 1`**, possui 3 abas:
1. **`Horario`:** colunas `dia_semana` (`segunda`, `terca`, `quarta`, `quinta`, `sexta`), `disciplina` e `aulas` (ex.: `1,2`).
2. **`Avaliacoes`:** colunas `data` (`DD/MM/AAAA`), `disciplina`, `tipo` (ex.: `prova objetiva`, `trabalho escrito`) e `peso` (ex.: `1`).
3. **`Feriados_Recessos`:** colunas `tipo` (`feriado` ou `recesso`), `inicio`, `fim` e `motivo`.

Após salvar e **fechar o Excel**, importe pela opção **`4 → 2`**.

### Planilha de Notas e Faltas Reais (`notas_e_faltas.xlsx`)
Gerada pela opção **`4 → 3`**, possui 2 abas com a lista real dos seus alunos:
1. **`Notas_Reais`:** digite a nota de cada aluno na coluna da avaliação correspondente.
2. **`Faltas_Reais`:** digite **`F`** ou **`X`** na data em que o aluno faltou (deixe em branco para presença).

---

## 6. Planos de Ensino a partir de PDF/Word (Pré-Plano)

Se você já tem seu plano de ensino em PDF, Word ou texto:
1. Use a opção **`5` (Pré-Plano de Ensino)** e informe o caminho do arquivo.
2. O programa extrai automaticamente as seções (`Unidade Temática`, `Conteúdos`, `Objetivos`, `Metodologia`, `Avaliação`, `Referências`) e salva um arquivo `.json` em `config/pre_planos/`.
3. Revise o arquivo `.json` se desejar e envie ao i-Diário pela opção **`7` (Planos de Ensino)**.
4. Rode a opção **`2` (Sync)** para capturar os IDs oficiais criados pelo i-Diário.

---

## 7. Troca de Períodos e Proteção contra Erros

* O cabeçalho do menu sempre mostra se o período ativo está **`[ABERTO]`** (verde) ou **`[ENCERRADO]`** (vermelho), além da data final para lançamentos (`LANÇ. ATÉ`).
* Em períodos **encerrados**, o programa entra em **modo somente leitura**: você pode consultar `status`, rodar `DRY-RUN` e baixar `Relatórios PDF`, mas envios reais (`--execute`) são bloqueados automaticamente para evitar erros no servidor.
* Caso a escola reabra o prazo de um período antigo, rode `sync` novamente (ou passe a flag `--forcar` pela linha de comando).

---

## 8. Usando em Mais de Uma Turma

Você pode usar o mesmo programa para várias turmas criando pastas separadas com `--config-dir` e `--logs-dir`:

```bash
python main.py --config-dir config_turmaB --logs-dir logs_turmaB
```

Cada turma terá seu próprio `perfil.json`, `horario.csv`, `avaliacoes.csv`, `planos_conteudo.json` e histórico de logs.

---

## 9. Referência Rápida de Comandos (CLI)

| Comando | O que faz |
| --- | --- |
| `python main.py` | Abre o menu interativo (`--no-splash` pula a abertura) |
| `python main.py login --url <URL>` | Faz login e salva `estado_login.json` |
| `python main.py sync --headed` | Autodescoberta completa da turma e calendário |
| `python main.py periodo [1-4]` | Lista ou alterna o período letivo ativo |
| `python main.py configurar` | Abre o assistente interativo de configuração |
| `python main.py template-xlsx` | Gera `config/modelo_turma.xlsx` |
| `python main.py import-xlsx <arq.xlsx>` | Importa dados de configuração do Excel |
| `python main.py template-diario-xlsx` | Gera `config/notas_e_faltas.xlsx` |
| `python main.py pre-plano <arquivo>` | Extrai pré-plano de `.pdf`, `.docx`, `.txt` ou `.md` |
| `python main.py planos-ensino --execute` | Cadastra Planos de Ensino no i-Diário |
| `python main.py status [--online]` | Exibe painel de auditoria e progresso (`%`) |
| `python main.py avaliacoes --execute` | Cria avaliações numéricas |
| `python main.py notas --execute` | Lança notas (`--arquivo-notas` ou `--min-nota`/`--max-nota`) |
| `python main.py conteudos --execute` | Lança registros de conteúdo até `--ate` |
| `python main.py frequencia --execute` | Lança frequência (`--arquivo-faltas` ou `--faltas-pct`) |
| `python main.py rodar-tudo --execute` | Executa Avaliações → Notas → Conteúdos → Frequência |
| `python main.py relatorios --execute` | Baixa PDFs (`--tipo todos\|planos\|frequencia`) |
| `python main.py test-self` | Executa autotestes offline de integridade |

---

## 10. Solução de Problemas Comuns (FAQ)

* **"Sessão expirada" ou "Sessão de login não encontrada":**
  Execute a opção **`1` (Login)** novamente para renovar o arquivo `estado_login.json`.
* **"Sem Permissão de Arquivo" ao importar/exportar Excel:**
  Feche a planilha no Excel ou LibreOffice antes de rodar o comando.
* **"Navegador Chromium Não Instalado":**
  Rode `playwright install chromium` no terminal.
* **O programa parou no meio de um lote grande:**
  Não se preocupe! Todos os módulos verificam o que já foi lançado e **pulam automaticamente** os itens já existentes. Basta rodar novamente.
* **Quero ver o erro técnico detalhado (desenvolvedores):**
  Defina a variável de ambiente `IDIARIO_DEBUG=1` antes de rodar o comando.

---

## 11. Segurança, Privacidade e Testes

* **Seus dados estão protegidos:** o arquivo `.gitignore` bloqueia o envio de `estado_login.json` (sua senha/sessão), `config/` (dados reais dos alunos), `logs/` e `relatorios/` para o GitHub.
* **Suíte de testes automatizados:** o projeto inclui **27 testes automatizados** para garantir estabilidade:
  ```bash
  python -m unittest discover -s tests -v
  ```