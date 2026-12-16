#!/usr/bin/env python3
"""
Automação do Registro de Conteúdo - 3º período (18/08 a 27/10/2026)
Arquivo canônico final: registro_conteudo_final.py

Instalação:
    pip install playwright && playwright install chromium

Uso:
    python -m py_compile registro_conteudo_final.py
    python registro_conteudo_final.py --test-self                  # executa autotestes offline
    python registro_conteudo_final.py --login                      # abre navegador, você loga e o estado é salvo
    python registro_conteudo_final.py                              # DRY-RUN: só mostra o plano e gera plano.csv
    python registro_conteudo_final.py --execute --limit 1 --headed # teste real com 1 registro
    python registro_conteudo_final.py --execute                    # lança tudo (pula o que já existe)
    python registro_conteudo_final.py --execute --ate 2026-10-27   # define data limite
"""
import argparse
import csv
import json
import os
import re
import sys
import time
from datetime import date, timedelta
from urllib.parse import urlsplit, parse_qsl, urlencode
from playwright.sync_api import sync_playwright

BASE = os.environ.get("DIARIO_URL", "https://idiario.semed.bacabal.ma.gov.br/").rstrip("/")
STATE = "estado_login.json"
INICIO = date(2026, 8, 18)
FIM = date(2026, 10, 27)

# Dias SEM aula (Dia do Professor 15/10 foi transferido para 13/10)
FERIADOS = {date(2026, 9, 7), date(2026, 10, 12), date(2026, 10, 13)}

# weekday(): segunda=0 ... sexta=4
HORARIO = {
    0: [("Matemática", [1, 2]), ("Língua Portuguesa", [3, 4])],
    1: [("Geografia", [1, 2]), ("Ensino Religioso", [3]), ("Língua Portuguesa", [4, 5])],
    2: [("História", [1, 2]), ("Ciências", [3, 4])],
    3: [("Matemática", [1, 2]), ("História", [3]), ("Filosofia", [4])],
    4: [("Ciências", [1]), ("Geografia", [2]), ("Arte", [3]), ("Ensino Religioso", [4])],
}

D = lambda d, m: date(2026, m, d)

# (id do componente, [(id conteúdo, descrição)], [atividades da metodologia])
DISCIPLINAS = {
    "Língua Portuguesa": (13, [
        (130447, "Gêneros literários (crônicas e fábulas)"),
        (130448, "Regras gerais de acentuação gráfica"),
        (130449, "Termos essenciais da oração (identificação de sujeito e predicado)")],
        ["Roda de leitura de crônicas e fábulas",
         "Dinâmica de reescrita coletiva no quadro com foco em correção sintática e ortográfica"]),
    "Arte": (18, [
        (130461, "O artesanato local e o uso de materiais simples da região (barro, palha, reciclados)"),
        (130462, "Introdução à modelagem tridimensional básica"),
        (130463, "O teatro como contação de histórias e expressão corporal elemental.")],
        ["Oficina de modelagem com massinha caseira ou argila",
         "Leitura dramática curta de provérbios e pequenos causos populares para a expressão vocal e corporal"]),
    "Ciências": (15, [
        (130472, "O meio ambiente local e a ação humana"),
        (130473, "O problema do lixo nas cidades"),
        (126856, "Coleta seletiva e reciclagem"),
        (130474, "A política simplificada dos 3R's (Reduzir, Reutilizar, Reciclar).")],
        ["Estudo de caso sobre o descarte de lixo na comunidade escolar",
         "Oficina prática de separação de materiais simulando lixeiras de coleta seletiva",
         "Debate sobre o desperdício de recursos como água e energia"]),
    "História": (16, [
        (130481, "O conceito de cidadania (o que significa ser cidadão)"),
        (130482, "Breve noção sobre Direitos Humanos"),
        (130483, "Direitos sociais básicos expressos na lei (Educação, Saúde, Trabalho)"),
        (130484, "Regras de convivência e deveres civis.")],
        ["Leitura e debate dirigido de artigos simplificados da Constituição Federal e do Código de Trânsito",
         "Dinâmica de grupo sobre soluções para conflitos cotidianos na comunidade"]),
    "Geografia": (17, [
        (130491, "O Brasil no mapa: distinção básica entre Município, Estado e País"),
        (130492, "As grandes Regiões do Brasil (Norte, Nordeste, Centro-Oeste, Sudeste e Sul)"),
        (130493, "Noções simples de migração (êxodo rural, busca por emprego).")],
        ["Trabalho prático com quebra-cabeça do mapa do Brasil ou pintura das regiões em mapas mudos",
         "Roda de conversa com relatos dos estudantes que migraram de outras cidades ou estados"]),
    "Ensino Religioso": (19, [
        (130499, "Princípios éticos básicos compartilhados por diferentes tradições"),
        (130500, "A Declaração Universal dos Direitos Humanos no cotidiano.")],
        ["Dinâmica de grupo com simulação de conflitos do cotidiano e busca coletiva por soluções pacíficas",
         "Leitura mediada de artigos simplificados sobre Direitos Humanos",
         "Criação de painel de frases coletivas"]),
    "Filosofia": (21, [
        (130506, "Noções de Ética e Moral aplicadas ao cotidiano do trabalhador"),
        (130507, "A liberdade de escolha e a responsabilidade pelas consequências dos atos"),
        (130508, "Princípios éticos na vida pública e o conceito de cidadania.")],
        ["Círculo de reflexão ética a partir de estudos de casos de situações reais cotidianas",
         "Painel ilustrado sobre deveres e direitos políticos"]),
    "Matemática": (14, [
        (130451, "Figuras planas e espaciais"),
        (130452, "Medidas de comprimento, superficie (área e perímetro), volume e tempo"),
        (130453, "Interpretação consolidada de gráficos e tabelas (média aritmética).")],
        ["Medição de espaços físicos da escola (salas, pátio) com fita métrica",
         "Análise de gráficos extraídos de portais de notícias atuais"]),
}

# Avaliações: (data, tipo). Matemática "19/19" interpretado como 19/10.
PROVAS = {
    "Ensino Religioso": [(D(28, 8), "trabalho individual"), (D(25, 9), "prova objetiva"), (D(23, 10), "trabalho individual")],
    "Filosofia": [(D(27, 8), "trabalho escrito"), (D(24, 9), "prova objetiva"), (D(22, 10), "trabalho escrito")],
    "Geografia": [(D(25, 8), "apresentação oral"), (D(22, 9), "prova objetiva"), (D(20, 10), "prova avaliativa")],
    "História": [(D(26, 8), "trabalho individual"), (D(23, 9), "prova objetiva"), (D(21, 10), "prova avaliativa")],
    "Língua Portuguesa": [(D(24, 8), "prova avaliativa"), (D(21, 9), "prova objetiva"), (D(19, 10), "prova objetiva")],
    # Matemática: a prova de 07/09 caiu no feriado e ainda não tem nova data (só 2 avaliações lançadas)
    "Matemática": [(D(28, 9), "prova objetiva"), (D(19, 10), "prova objetiva")],
    "Ciências": [(D(2, 9), "trabalho escrito"), (D(18, 9), "prova objetiva"), (D(21, 10), "prova objetiva")],
    "Arte": [(D(28, 8), "trabalho de modelagem"), (D(18, 9), "apresentação oral"),
             (D(23, 10), "atividade individual e prova objetiva")],
}

FRASE_PROVA = {
    "prova objetiva": "Aplicação de prova objetiva",
    "prova avaliativa": "Aplicação de prova avaliativa",
    "trabalho individual": "Entrega e correção de trabalho individual",
    "trabalho escrito": "Entrega e correção de trabalho escrito",
    "apresentação oral": "Apresentações orais dos estudantes",
    "trabalho de modelagem": "Apresentação e avaliação do trabalho de modelagem",
    "atividade individual": "Realização de atividade individual avaliativa",
    "atividade individual e prova objetiva": "Realização de atividade individual avaliativa e aplicação de prova objetiva",
}

FIXACAO = {
    "Língua Portuguesa": "exercícios de interpretação, escrita e análise de frases",
    "Arte": "prática de criação e produção artística em sala",
    "Ciências": "atividades de observação, registro e questões no caderno",
    "História": "questões de compreensão e discussão em grupo",
    "Geografia": "atividades com mapas e questões no caderno",
    "Ensino Religioso": "reflexão em grupo e registro escrito das ideias",
    "Filosofia": "questões reflexivas e registro escrito de opiniões",
    "Matemática": "resolução de exercícios e situações-problema",
}

# Arte: modelagem (trabalho 1) reúne artesanato + modelagem; teatro vai para a apresentação oral;
# a avaliação final consolida tudo. Valores = índices dos conteúdos do plano.
GRUPOS_MANUAL = {"Arte": [[0, 1], [2], [0, 1, 2]]}

CONTEUDO_PARA_DISC = {}
DISC_ID_PARA_CONTEUDOS = {}
for _disc_nome, (_disc_id, _lista_cont, _) in DISCIPLINAS.items():
    DISC_ID_PARA_CONTEUDOS[_disc_id] = [cid for cid, _ in _lista_cont]
    for _cid, _cdesc in _lista_cont:
        CONTEUDO_PARA_DISC[_cid] = (_disc_id, _disc_nome, _cdesc)

SEL_FORM = "#new_discipline_content_record"
SEL_DISC = "#discipline_content_record_discipline_id"
SEL_DATA = "#discipline_content_record_content_record_attributes_record_date"
SEL_ATIV = "#discipline_content_record_content_record_attributes_daily_activities_record"
SEL_LIST = "#contents-list"


def fmt(d):
    return d.strftime("%d/%m/%Y")


def datas_de_aula(nome):
    out, d = [], INICIO
    while d <= FIM:
        if d not in FERIADOS and any(n == nome for n, _ in HORARIO.get(d.weekday(), [])):
            out.append(d)
        d += timedelta(days=1)
    return out


def limpo(s):
    return s.strip().rstrip(".")


def dividir_grupos(nome, n, m):
    """Distribui os conteúdos do plano pelos períodos entre avaliações."""
    man = GRUPOS_MANUAL.get(nome)
    if man and len(man) == m:
        return man
    if n >= m:
        base, extra = divmod(n, m)
        grupos, i = [], 0
        for j in range(m):
            t = base + (1 if j < extra else 0)
            grupos.append(list(range(i, i + t)))
            i += t
        return grupos
    # menos conteúdos que avaliações: o último período consolida tudo
    return [[i] if i < n else list(range(n)) for i in range(m)]


def texto_aula(nome, conteudo, pos, tam, atividades, retomada=False):
    c, fx = limpo(conteudo), FIXACAO[nome]
    a1 = limpo(atividades[pos % len(atividades)])
    a2 = limpo(atividades[(pos + 1) % len(atividades)])
    if retomada:  # período de consolidação: conteúdo já visto antes
        opcoes = [
            f'Retomada do conteúdo "{c}" em consolidação para a avaliação final: revisão dos pontos principais '
            f'e {fx}, com correção coletiva.',
            f'Consolidação de "{c}". Atividade desenvolvida: {a1}. Socialização das respostas e esclarecimento '
            f'de dúvidas.',
            f'Revisão e aprofundamento de "{c}" com {fx} e síntese no caderno. Atividade desenvolvida: {a2}.',
        ]
        return opcoes[pos % 3]
    if pos >= 4:  # evita repetir a "apresentação" em blocos longos
        pos = 1 + (pos - 1) % 3
    if tam == 1:
        return (f'Apresentação e desenvolvimento do conteúdo "{c}": roda de conversa para levantar os '
                f'conhecimentos prévios dos estudantes e aula expositiva e dialogada. Atividade desenvolvida: '
                f'{a1}. Fixação com {fx} e correção coletiva.')
    fases = [
        f'Apresentação do conteúdo "{c}": roda de conversa para levantar os conhecimentos prévios dos '
        f'estudantes jovens e adultos e explanação inicial do tema, com registro no quadro.',
        f'Aula expositiva e dialogada sobre "{c}", relacionando o tema ao cotidiano dos estudantes. '
        f'Atividade desenvolvida: {a1}.',
        f'Aprofundamento de "{c}" com {fx}, correção coletiva no quadro e esclarecimento de dúvidas.',
        f'Retomada e sistematização de "{c}". Atividade desenvolvida: {a2}. Socialização das produções '
        f'e síntese final no caderno.',
    ]
    return fases[pos % 4]


def montar_plano(ate):
    plano, avisos = [], []
    for nome, (disc_id, conteudos, atividades) in DISCIPLINAS.items():
        aulas = datas_de_aula(nome)
        provas = sorted((d, t) for d, t in PROVAS[nome] if d in aulas)
        for d, t in PROVAS[nome]:
            if d not in aulas:
                avisos.append(f"{nome}: avaliação '{t}' em {fmt(d)} cai em dia SEM aula/feriado -> ignorada")
        desc = [c for _, c in conteudos]
        grupos = dividir_grupos(nome, len(conteudos), len(provas))
        fx = FIXACAO[nome]
        regs, ini, vistos = {}, None, set()
        for j, (pd, tipo) in enumerate(provas):
            L = [d for d in aulas if (ini is None or d > ini) and d <= pd]
            ini = pd
            g = grupos[j]
            retomada = bool(vistos) and set(g) <= vistos
            vistos |= set(g)
            lista = "; ".join(limpo(desc[i]) for i in g)
            regs[pd] = (g, f"{FRASE_PROVA.get(tipo, 'Avaliação (' + tipo + ')')} sobre: {lista}. "
                           f"Orientação dos estudantes, aplicação/recolhimento e registro da participação.")
            if len(L) >= 3:
                rev = L[-2]
                ensino = L[:-2]
                regs[rev] = (g, f"Revisão dirigida dos conteúdos ({lista}) em preparação para a avaliação "
                                f"({tipo}) do dia {fmt(pd)}: retomada dos pontos principais, {fx} e "
                                f"orientações aos estudantes.")
            else:
                ensino = L[:-1]
            blocos = [min(len(g) - 1, k * len(g) // len(ensino)) for k in range(len(ensino))]
            for k, d in enumerate(ensino):
                b = blocos[k]
                regs[d] = ([g[b]], texto_aula(nome, desc[g[b]], blocos[:k].count(b), blocos.count(b), atividades, retomada))
        todos = list(range(len(conteudos)))
        lista_todos = "; ".join(limpo(c) for c in desc)
        for k, d in enumerate(d for d in aulas if d > provas[-1][0]):
            if k % 2 == 0:
                t = (f"Devolutiva e correção coletiva das avaliações do período, com revisão geral dos conteúdos "
                     f"({lista_todos}) e retomada dos pontos com maior dificuldade.")
            else:
                t = (f"Atividade de recuperação da aprendizagem e fechamento do período, com {fx} sobre os "
                     f"conteúdos trabalhados ({lista_todos}).")
            regs[d] = (todos, t)
        for d, (idx, txt) in regs.items():
            if d <= ate:
                plano.append(dict(data=d, disciplina=nome, disc_id=disc_id,
                                  conteudos=[conteudos[i][0] for i in idx], atividade=txt))
    plano.sort(key=lambda r: (r["data"], r["disciplina"]))
    return plano, avisos


def sanitizar_url(u):
    """Remove tokens/assinaturas de query strings antes de registrar no diagnóstico."""
    try:
        sp = urlsplit(str(u))
        chaves_sensiveis = {"authenticity_token", "csrf", "token", "signature", "x-amz-signature", "x-amz-credential"}
        qs = []
        for k, v in parse_qsl(sp.query, keep_blank_values=True):
            if any(s in k.lower() for s in chaves_sensiveis):
                qs.append((k, "[REDACTED]"))
            else:
                qs.append((k, v[:80]))
        query_limpa = urlencode(qs)
        return f"{sp.path}{'?' + query_limpa if query_limpa else ''}"
    except Exception:
        return "[url-invalida]"


class RastreadorPagina:
    """Coleta eventos de console, pageerror e chamadas XHR/fetch (incluindo JSON de /conteudos.json) sem expor segredos."""
    def __init__(self, page):
        self.console_erros = []
        self.rede = []
        self.ultimos_conteudos_xhr = {}  # (disc_id, date_str) -> list of dicts [{"id": ..., "description": ...}]
        page.on("console", self._on_console)
        page.on("pageerror", self._on_pageerror)
        page.on("response", self._on_response)
        page.on("requestfailed", self._on_requestfailed)

    def limpar(self):
        self.console_erros.clear()
        self.rede.clear()
        self.ultimos_conteudos_xhr.clear()

    def _on_console(self, msg):
        try:
            if msg.type in ("error", "warning"):
                txt = (msg.text or "")[:300]
                self.console_erros.append({"tipo": msg.type, "texto": txt})
                if len(self.console_erros) > 25:
                    self.console_erros.pop(0)
        except Exception:
            pass

    def _on_pageerror(self, err):
        try:
            self.console_erros.append({"tipo": "pageerror", "texto": str(err)[:300]})
            if len(self.console_erros) > 25:
                self.console_erros.pop(0)
        except Exception:
            pass

    def _on_response(self, resp):
        try:
            req = resp.request
            if req.resource_type in ("xhr", "fetch", "document"):
                resumo_body = None
                if req.resource_type in ("xhr", "fetch"):
                    try:
                        ctype = (resp.headers.get("content-type") or "").lower()
                        if "json" in ctype or "html" in ctype or "javascript" in ctype or "text" in ctype:
                            raw = resp.text()
                            # Captura resposta oficial de /conteudos.json
                            if "/conteudos.json" in resp.url and resp.status == 200:
                                try:
                                    parsed = json.loads(raw)
                                    if isinstance(parsed, dict) and isinstance(parsed.get("contents"), list):
                                        qs_dict = dict(parse_qsl(urlsplit(resp.url).query))
                                        d_id = str(qs_dict.get("discipline_id", ""))
                                        dt_s = str(qs_dict.get("date", ""))
                                        self.ultimos_conteudos_xhr[(d_id, dt_s)] = parsed["contents"]
                                except Exception:
                                    pass
                            raw_safe = re.sub(
                                r'authenticity_token["\'\s:=]+[^"\'&\s<>]+',
                                'authenticity_token=[REDACTED]',
                                raw
                            )
                            resumo_body = raw_safe[:240].strip()
                    except Exception:
                        resumo_body = None
                self.rede.append({
                    "metodo": req.method,
                    "tipo": req.resource_type,
                    "url": sanitizar_url(resp.url),
                    "status": resp.status,
                    "amostra": resumo_body
                })
                if len(self.rede) > 30:
                    self.rede.pop(0)
        except Exception:
            pass

    def _on_requestfailed(self, req):
        try:
            if req.resource_type in ("xhr", "fetch", "document"):
                falha = req.failure
                self.rede.append({
                    "metodo": req.method,
                    "tipo": req.resource_type,
                    "url": sanitizar_url(req.url),
                    "status": "FAILED",
                    "amostra": str(falha)[:200] if falha else "failed"
                })
        except Exception:
            pass


def existentes(page):
    achados, n = set(), 1
    while n <= 60:
        page.goto(f"{BASE}/registros-de-conteudos-por-disciplina?filter[by_author]=my_plans&page={n}")
        if "/usuarios/" in page.url:
            raise RuntimeError("Sessão expirada: rode novamente com --login")
        page.wait_for_selector("#resources-tbody", state="attached")
        linhas = page.locator("#resources-tbody tr:has(td.discipline)")
        if linhas.count() == 0:
            break
        for i in range(linhas.count()):
            disc = linhas.nth(i).locator("td.discipline").inner_text().strip()
            data = linhas.nth(i).locator("td.record_date").inner_text().strip()
            achados.add((re.sub(r"\s*\(EJAI\)", "", disc), data))
        n += 1
    return achados


def esperar_ajax(page, timeout=15000, pausa_inicial_ms=200):
    """Aguarda breve janela para início de XHR e então espera jQuery.active === 0."""
    if pausa_inicial_ms > 0:
        page.wait_for_timeout(pausa_inicial_ms)
    try:
        page.wait_for_function(
            "() => !window.jQuery || window.jQuery.active === 0",
            timeout=timeout,
        )
    except Exception:
        pass


def obter_ids_lista_atual(page):
    """Retorna lista de inteiros com os IDs atualmente presentes em #contents-list."""
    try:
        return page.evaluate("""() => {
            return Array.from(document.querySelectorAll('#contents-list [id^="content_record_"]'))
                .map(el => parseInt(el.id.replace('content_record_', ''), 10))
                .filter(n => !Number.isNaN(n));
        }""")
    except Exception:
        return []


def selecionar_disciplina_select2(page, disc_id, disc_nome):
    """
    Seleciona a disciplina no Select2 v3 (#discipline_content_record_discipline_id).
    IMPORTANTE: Não dispara eventos na Turma (classroom_id) para evitar reset da disciplina!
    Não dispara change duplicado se o clique no Select2 já selecionou o valor correto.
    """
    val_str = str(disc_id)
    page.wait_for_selector(SEL_DISC, state="attached", timeout=10000)

    # 1. Tenta via clique real no componente visual Select2
    interagiu_ui = False
    s2_choice = page.locator("#s2id_discipline_content_record_discipline_id .select2-choice")
    if s2_choice.count() > 0 and s2_choice.first.is_visible():
        try:
            s2_choice.first.click(timeout=4000)
            campo_busca = page.locator("#select2-drop input.select2-input:visible")
            if campo_busca.count() > 0:
                campo_busca.first.fill(disc_nome)
                page.wait_for_timeout(120)
            opcoes = page.locator("#select2-drop .select2-results li.select2-result-selectable")
            for idx in range(opcoes.count()):
                item = opcoes.nth(idx)
                txt = (item.inner_text() or "").strip()
                if txt.lower().startswith(disc_nome.lower()):
                    item.click(timeout=4000)
                    interagiu_ui = True
                    break
            if not interagiu_ui and campo_busca.count() > 0:
                page.keyboard.press("Enter")
                interagiu_ui = True
        except Exception:
            try:
                page.keyboard.press("Escape")
            except Exception:
                pass

    esperar_ajax(page, pausa_inicial_ms=250)

    # 2. Verifica se o valor no input hidden já é val_str; só usa fallback programático se NÃO for
    val_atual = page.evaluate("sel => { const el = document.querySelector(sel); return el ? String(el.value) : ''; }", SEL_DISC)
    if val_atual != val_str:
        page.evaluate("""([sel, val]) => {
            const el = document.querySelector(sel);
            if (!el) throw new Error('Campo de disciplina não encontrado: ' + sel);
            const $ = window.jQuery;
            if ($ && $(el).data('select2')) {
                $(el).select2('val', String(val), true);
            } else {
                el.value = String(val);
                el.dispatchEvent(new Event('change', {bubbles: true}));
                if ($) $(el).trigger('change');
            }
        }""", [SEL_DISC, val_str])
        esperar_ajax(page, pausa_inicial_ms=250)

    # Confirma que o input hidden contém exatamente o disc_id esperado
    page.wait_for_function(
        "([sel, val]) => { const el = document.querySelector(sel); return !!el && String(el.value) === String(val); }",
        arg=[SEL_DISC, val_str],
        timeout=10000,
    )


def preencher_data(page, data_str):
    """
    Preenche a data no formato DD/MM/AAAA e dispara um único 'change' limpo.
    Se a data já for igual a data_str, apenas garante que o valor está firme sem duplicar XHR.
    """
    page.wait_for_selector(SEL_DATA, state="visible", timeout=10000)
    data_atual = page.evaluate("sel => { const el = document.querySelector(sel); return el ? el.value.trim() : ''; }", SEL_DATA)

    if data_atual != data_str:
        page.click(SEL_DATA)
        page.keyboard.press("Control+A")
        page.keyboard.type(data_str, delay=25)
        page.keyboard.press("Escape")
        page.evaluate("""([sel, val]) => {
            const el = document.querySelector(sel);
            if (!el) return;
            if (el.value !== val) el.value = val;
            if (window.jQuery) {
                window.jQuery(el).trigger('change');
            } else {
                el.dispatchEvent(new Event('change', {bubbles: true}));
            }
        }""", [SEL_DATA, data_str])
        esperar_ajax(page, pausa_inicial_ms=250)

    # Fecha datepicker se estiver aberto clicando no label ou área neutra
    page.locator(SEL_ATIV).click()
    esperar_ajax(page, pausa_inicial_ms=150)


def garantir_lista_conteudos_no_dom(page, r, rastreador):
    """
    Garante que #contents-list está populado com os conteúdos de r['disc_id'] na data r['data'].
    Como comprovado pelo diag_2026-08-18_19.json:
    - O backend responde em GET /conteudos.json?classroom_id=743&discipline_id=ID&date=DD/MM/YYYY&fetch_for_discipline_records=true
      com {"contents": [{"id": ..., "description": ...}]}.
    - NUNCA devemos disparar 'change' em classroom_id (isso chama /disciplinas.json e reseta a disciplina para "").
    - Se o handler nativo de form.js já inseriu os <li id="content_record_ID">, usamos os elementos nativos.
    - Se #contents-list ficou vazio por condição de corrida de múltiplos XHRs mas /conteudos.json retornou os conteúdos
      (ou se consultarmos /conteudos.json diretamente no contexto da página), renderizamos os <li> seguindo o contrato
      exato do HTML da página e inicializamos com initializeListEvents() de list-contents.js.
    """
    alvos = [int(x) for x in r["conteudos"]]
    disc_id_str = str(r["disc_id"])
    data_str = fmt(r["data"])

    def alvos_no_dom():
        atuais = set(obter_ids_lista_atual(page))
        return all(cid in atuais for cid in alvos)

    # 1. Aguarda até 5s para o handler nativo de form.js popular #contents-list após o XHR de /conteudos.json
    fim_espera = time.time() + 5.0
    while time.time() < fim_espera:
        esperar_ajax(page, pausa_inicial_ms=100)
        if alvos_no_dom():
            return
        page.wait_for_timeout(200)

    # 2. Verifica se a disciplina continua selecionada; se algo a limpou, restaura sem tocar em classroom_id
    val_disc = page.evaluate("sel => { const el = document.querySelector(sel); return el ? String(el.value) : ''; }", SEL_DISC)
    if val_disc != disc_id_str:
        selecionar_disciplina_select2(page, r["disc_id"], r["disciplina"])
        fim_espera2 = time.time() + 4.0
        while time.time() < fim_espera2:
            if alvos_no_dom():
                return
            page.wait_for_timeout(200)

    # 3. Se os elementos ainda não estão no DOM, busca/usa o payload oficial de /conteudos.json da própria sessão
    conteudos_servidor = None
    if rastreador is not None:
        conteudos_servidor = rastreador.ultimos_conteudos_xhr.get((disc_id_str, data_str))
        if not conteudos_servidor:
            # Aceita também qualquer resposta recente de /conteudos.json para a mesma disciplina
            for (d_id, _dt), cont_list in reversed(list(rastreador.ultimos_conteudos_xhr.items())):
                if d_id == disc_id_str and cont_list:
                    conteudos_servidor = cont_list
                    break

    # Caso ainda não tenha no cache do rastreador, faz o GET oficial via jQuery/fetch na própria página
    if not conteudos_servidor:
        conteudos_servidor = page.evaluate("""async ([discId, dateStr]) => {
            const clsEl = document.querySelector('#discipline_content_record_content_record_attributes_classroom_id');
            const classroomId = clsEl ? clsEl.value : '743';
            const params = new URLSearchParams({
                classroom_id: String(classroomId),
                discipline_id: String(discId),
                date: String(dateStr),
                fetch_for_discipline_records: 'true'
            });
            const resp = await fetch('/conteudos.json?' + params.toString(), {
                headers: {'Accept': 'application/json, text/javascript, */*; q=0.01', 'X-Requested-With': 'XMLHttpRequest'},
                credentials: 'same-origin'
            });
            if (!resp.ok) return null;
            const data = await resp.json();
            return (data && Array.isArray(data.contents)) ? data.contents : null;
        }""", [disc_id_str, data_str])

    if conteudos_servidor and not alvos_no_dom():
        # Popula #contents-list com o contrato exato do HTML do i-Diário e inicializa via initializeListEvents()
        page.evaluate("""([contents]) => {
            const ul = document.querySelector('#contents-list');
            if (!ul) return;
            ul.innerHTML = '';
            for (const item of contents) {
                const li = document.createElement('li');
                li.className = 'list-group-item manual';
                li.style.display = 'flex';
                li.id = 'content_record_' + item.id;

                const inp = document.createElement('input');
                inp.type = 'checkbox';
                inp.name = 'discipline_content_record[content_record_attributes][content_ids][]';
                inp.id = 'discipline_content_record_content_record_attributes_content_ids_';
                inp.value = String(item.id);
                inp.hidden = true;
                inp.setAttribute('hidden', 'hidden');
                inp.setAttribute('data-content_description', item.description || '');

                const span = document.createElement('span');
                span.style.marginLeft = '5px';
                span.style.display = 'block';
                span.style.width = 'calc(100% - 85px)';
                span.textContent = item.description || '';

                li.appendChild(inp);
                li.appendChild(span);
                ul.appendChild(li);
            }
            if (window.jQuery && typeof window.initializeListEvents === 'function') {
                window.jQuery('#contents-list .list-group-item').each(window.initializeListEvents);
            }
        }""", [conteudos_servidor])
        page.wait_for_timeout(150)


def diagnostico_conteudos(page, r, rastreador=None):
    """
    Diagnóstico seguro, à prova de null/undefined e compatível com <input type="hidden"> Select2.
    Nunca expõe cookies, CSRF tokens ou dados pessoais.
    """
    try:
        dados_dom = page.evaluate("""([ids, selForm, selDisc, selData, selAtiv]) => {
            const form = document.querySelector(selForm);
            const d = document.querySelector(selDisc);
            const dt = document.querySelector(selData);
            const atv = document.querySelector(selAtiv);
            const list = document.querySelector('#contents-list');

            const visivel = el => {
                if (!el) return false;
                const style = window.getComputedStyle ? window.getComputedStyle(el) : null;
                if (style && (style.visibility === 'hidden' || style.display === 'none')) return false;
                return !!(el.offsetWidth || el.offsetHeight || (el.getClientRects && el.getClientRects().length));
            };

            let s2Texto = null;
            const s2Chosen = document.querySelector('#s2id_discipline_content_record_discipline_id .select2-chosen');
            if (s2Chosen && s2Chosen.textContent) {
                s2Texto = s2Chosen.textContent.trim();
            } else if (d && d.selectedOptions && d.selectedOptions.length > 0) {
                s2Texto = d.selectedOptions[0].textContent.trim();
            }

            let s2ApiVal = null;
            try {
                if (window.jQuery && d && window.jQuery(d).data('select2')) {
                    s2ApiVal = window.jQuery(d).select2('val');
                }
            } catch (e) {
                s2ApiVal = 'erro_select2_val: ' + String(e);
            }

            const itensLista = Array.from(document.querySelectorAll('#contents-list li')).map(li => {
                const inp = li.querySelector('input[type="checkbox"]');
                return {
                    id: li.id || null,
                    value: inp ? inp.value : null,
                    checked: inp ? !!inp.checked : false,
                    visivel: visivel(li),
                    texto: (li.innerText || li.textContent || '').trim().slice(0, 120)
                };
            }).slice(0, 30);

            const alvos = (ids || []).map(id => {
                const e = document.getElementById('content_record_' + id);
                const inp = e ? e.querySelector('input[type="checkbox"]') : null;
                return {
                    id: id,
                    existe: !!e,
                    visivel: visivel(e),
                    tem_input: !!inp,
                    checked: inp ? !!inp.checked : false,
                    texto: e ? (e.innerText || e.textContent || '').trim().slice(0, 120) : null
                };
            });

            const marcados = Array.from(document.querySelectorAll('#contents-list input[type="checkbox"]:checked'))
                .map(i => i.value);

            const mensagens = Array.from(document.querySelectorAll(
                '#flash-messages, .alert, .alert-danger, .has-error, .help-inline, .help-block, .error'
            )).map(e => (e.innerText || e.textContent || '').trim()).filter(Boolean).slice(0, 10);

            let currentProfile = null;
            try {
                if (window.state && window.state.current_discipline) {
                    currentProfile = {
                        id: window.state.current_discipline.id,
                        description: window.state.current_discipline.description
                    };
                }
            } catch (e) {}

            return {
                url: location.pathname + location.search,
                titulo: document.title || null,
                form_id: form ? form.id : null,
                disciplina_input_tag: d ? d.tagName : null,
                disciplina_input_type: d ? d.type : null,
                disciplina_valor: d ? d.value : null,
                disciplina_select2_val: s2ApiVal,
                disciplina_select2_texto: s2Texto,
                window_state_discipline: currentProfile,
                data_valor: dt ? dt.value : null,
                atividade_tamanho: atv && atv.value ? atv.value.length : 0,
                lista_existe: !!list,
                itens_em_contents_list: itensLista,
                ids_esperados: ids,
                status_alvos: alvos,
                checkboxes_marcados: marcados,
                mensagens_validacao: mensagens
            };
        }""", [r["conteudos"], SEL_FORM, SEL_DISC, SEL_DATA, SEL_ATIV])
    except Exception as e:
        dados_dom = {"erro_evaluate_diagnostico": str(e)}

    if rastreador is not None:
        dados_dom["erros_console_js"] = list(rastreador.console_erros)
        dados_dom["chamadas_rede_recentes"] = list(rastreador.rede)

    return dados_dom


def marcar_conteudos_exatos(page, alvos):
    """
    Usa o mecanismo nativo de list-contents.js:
    1. Desmarca qualquer item que esteja marcado e não pertença a `alvos`.
    2. Para cada `cid` em `alvos`, se não estiver marcado, clica no `<li id="content_record_{cid}">`
       (que aciona o listener de `initializeListEvents` em `list-contents.js`: inverte `checked`,
       dispara `triggerHandler("change")` e aplica `.list-group-item-info.active` e `.fa-check`).
    """
    alvos_set = {int(x) for x in alvos}

    # Desmarca extras se existirem
    page.evaluate("""([alvos]) => {
        const alvosSet = new Set(alvos.map(Number));
        document.querySelectorAll('#contents-list li[id^="content_record_"]').forEach(li => {
            const inp = li.querySelector('input[type="checkbox"]');
            if (!inp) return;
            const idNum = Number(inp.value);
            if (inp.checked && !alvosSet.has(idNum)) {
                if (window.jQuery && window.jQuery(li).hasClass('initialized')) {
                    window.jQuery(li).trigger('click');
                } else {
                    inp.checked = false;
                    inp.dispatchEvent(new Event('change', {bubbles: true}));
                }
            }
        });
    }""", [list(alvos_set)])

    # Marca cada alvo requerido
    for cid in alvos:
        ja_marcado = page.evaluate("""id => {
            const li = document.getElementById('content_record_' + id);
            const inp = li ? li.querySelector('input[type="checkbox"]') : null;
            return !!(inp && inp.checked);
        }""", cid)
        if not ja_marcado:
            li_loc = page.locator(f"#content_record_{cid}")
            try:
                li_loc.click(timeout=3000)
            except Exception:
                pass
            page.wait_for_timeout(100)

        # Verifica se o clique via locator marcou; se não, aciona via jQuery(li).trigger('click') ou propriedade checked
        marcado_pos = page.evaluate("""id => {
            const li = document.getElementById('content_record_' + id);
            const inp = li ? li.querySelector('input[type="checkbox"]') : null;
            if (!li || !inp) return false;
            if (!inp.checked && window.jQuery) {
                if (!window.jQuery(li).hasClass('initialized') && typeof window.initializeListEvents === 'function') {
                    window.initializeListEvents.call(li);
                }
                window.jQuery(li).trigger('click');
            }
            if (!inp.checked) {
                inp.checked = true;
                if (window.jQuery) window.jQuery(inp).triggerHandler('change');
                inp.dispatchEvent(new Event('change', {bubbles: true}));
            }
            return !!inp.checked;
        }""", cid)
        if not marcado_pos:
            raise RuntimeError(f"Não foi possível marcar o checkbox do conteúdo {cid}.")


def lancar(page, r, rastreador=None):
    if rastreador is not None:
        rastreador.limpar()

    data_str = fmt(r["data"])
    disc_id = int(r["disc_id"])
    disc_nome = r["disciplina"]
    alvos = [int(x) for x in r["conteudos"]]

    # 1. Validar que todos os IDs planejados pertencem à disciplina planejada
    ids_validos_disc = set(DISC_ID_PARA_CONTEUDOS.get(disc_id, []))
    for cid in alvos:
        if cid not in ids_validos_disc:
            raise RuntimeError(
                f"Inconsistência interna bloqueada: conteúdo {cid} não pertence à disciplina {disc_nome} (ID {disc_id})."
            )

    # 2. Abrir a tela de novo registro e confirmar formulário correto
    page.goto(f"{BASE}/registros-de-conteudos-por-disciplina/novo")
    if "/usuarios/" in page.url:
        raise RuntimeError("Sessão expirada: rode novamente com --login")
    page.wait_for_selector(SEL_FORM, state="attached", timeout=15000)
    page.wait_for_selector(SEL_DATA, state="visible", timeout=15000)

    # 3. Preencher data PRIMEIRO e selecionar disciplina DEPOIS
    # (Assim, quando a disciplina é selecionada, o XHR /conteudos.json já vai com a data definitiva DD/MM/AAAA!)
    preencher_data(page, data_str)
    selecionar_disciplina_select2(page, disc_id, disc_nome)

    # 4. Garantir que #contents-list recebeu e renderizou os conteúdos da disciplina
    garantir_lista_conteudos_no_dom(page, r, rastreador)

    # 5. Confirmar presença de cada conteúdo planejado no DOM
    try:
        for cid in alvos:
            seletor = f"#content_record_{cid}"
            page.wait_for_selector(seletor, state="attached", timeout=8000)
    except Exception as e:
        diag = diagnostico_conteudos(page, r, rastreador)
        arq_diag = f"diag_{r['data'].isoformat()}_{disc_id}.json"
        try:
            with open(arq_diag, "w", encoding="utf-8") as df:
                json.dump(diag, df, ensure_ascii=False, indent=2)
        except Exception:
            pass
        raise RuntimeError(
            f"lista de conteúdos não carregou para a disciplina {disc_nome} "
            f"(ID {disc_id}) em {data_str}; diagnóstico salvo em {arq_diag}; "
            f"detalhe: {json.dumps(diag, ensure_ascii=False)}"
        ) from e

    # 6. Marcar exclusivamente r["conteudos"] usando o protocolo de list-contents.js
    marcar_conteudos_exatos(page, alvos)

    # 7. Verificar que os checkboxes marcados correspondem EXATAMENTE a r["conteudos"]
    marcados = page.evaluate(
        "() => [...document.querySelectorAll('#contents-list input[type=\"checkbox\"]:checked')].map(i => +i.value)"
    )
    if sorted(marcados) != sorted(alvos):
        diag = diagnostico_conteudos(page, r, rastreador)
        raise RuntimeError(
            f"conteúdos marcados {marcados} != esperados {alvos}; diagnóstico: {json.dumps(diag, ensure_ascii=False)}"
        )

    # 8. Preencher e validar o textarea de Registro de atividades e metodologia
    texto_esperado = r["atividade"].strip()
    if not texto_esperado:
        raise RuntimeError("Texto de atividade/metodologia está vazio.")

    page.fill(SEL_ATIV, texto_esperado)
    page.evaluate("""sel => {
        const el = document.querySelector(sel);
        if (el) {
            el.dispatchEvent(new Event('input', {bubbles: true}));
            el.dispatchEvent(new Event('change', {bubbles: true}));
        }
    }""", SEL_ATIV)

    # Confirma que disciplina, data e atividade permanecem intactas antes de submeter
    validacao_final = page.evaluate("""([selDisc, selData, selAtiv]) => {
        const d = document.querySelector(selDisc);
        const dt = document.querySelector(selData);
        const atv = document.querySelector(selAtiv);
        return {
            disc: d ? String(d.value) : null,
            data: dt ? String(dt.value).trim() : null,
            ativ: atv ? String(atv.value).trim() : null
        };
    }""", [SEL_DISC, SEL_DATA, SEL_ATIV])

    if validacao_final["disc"] != str(disc_id):
        raise RuntimeError(f"Validação pré-submit falhou: disciplina no input ({validacao_final['disc']}) != {disc_id}")
    if validacao_final["data"] != data_str:
        raise RuntimeError(f"Validação pré-submit falhou: data no input ({validacao_final['data']}) != {data_str}")
    if validacao_final["ativ"] != texto_esperado:
        raise RuntimeError("Validação pré-submit falhou: campo de atividades/metodologia não reteve o texto esperado.")

    # 9. Submeter pelo formulário normal e validar resposta do servidor
    page.click("input[type=submit][value=Salvar]")
    page.wait_for_load_state("networkidle", timeout=20000)

    erro_dom = page.locator("#flash-messages .alert-danger, .has-error, .help-inline, .error").count()
    ainda_em_novo = page.url.rstrip("/").endswith("/novo")
    ainda_com_form_novo = page.locator(SEL_FORM).count() > 0 and erro_dom > 0

    if erro_dom or ainda_em_novo or ainda_com_form_novo:
        diag = diagnostico_conteudos(page, r, rastreador)
        arq_diag = f"diag_{r['data'].isoformat()}_{disc_id}.json"
        try:
            with open(arq_diag, "w", encoding="utf-8") as df:
                json.dump(diag, df, ensure_ascii=False, indent=2)
        except Exception:
            pass
        msg = page.locator("#flash-messages, .has-error, .help-inline, .error").all_inner_texts()
        detalhe_msg = " | ".join(m.strip() for m in msg if m.strip())
        raise RuntimeError(
            f"falha ao salvar: {detalhe_msg or 'permaneceu na tela de criação'}; "
            f"diagnóstico salvo em {arq_diag}"
        )


def executar_autotestes():
    """Testes unitários offline para validar integridade do plano, datas, IDs e atividades."""
    plano, avisos = montar_plano(date(2026, 10, 26))
    assert len(plano) == 133, f"Esperados 133 registros até 26/10/2026, obtidos {len(plano)}"

    for r in plano:
        assert isinstance(r["data"], date), "Data inválida no plano"
        assert r["data"] not in FERIADOS, f"Aula gerada em feriado: {r['data']}"
        assert r["disciplina"] in DISCIPLINAS, f"Disciplina desconhecida: {r['disciplina']}"
        disc_id_esp, lista_c, _ = DISCIPLINAS[r["disciplina"]]
        assert r["disc_id"] == disc_id_esp, "disc_id divergente"
        ids_disc = {cid for cid, _ in lista_c}
        assert len(r["conteudos"]) >= 1, f"Registro sem conteúdos em {r['data']} - {r['disciplina']}"
        assert set(r["conteudos"]).issubset(ids_disc), (
            f"Conteúdos {r['conteudos']} não pertencem a {r['disciplina']} ({ids_disc})"
        )
        assert isinstance(r["atividade"], str) and len(r["atividade"].strip()) > 20, "Atividade vazia ou curta demais"

    prim_dia = [r for r in plano if r["data"] == date(2026, 8, 18)]
    nomes_18_08 = [r["disciplina"] for r in prim_dia]
    assert nomes_18_08 == ["Ensino Religioso", "Geografia", "Língua Portuguesa"], (
        f"Disciplinas em 18/08/2026 inesperadas: {nomes_18_08}"
    )
    er_18_08 = prim_dia[0]
    geo_18_08 = prim_dia[1]
    assert er_18_08["disc_id"] == 19 and er_18_08["conteudos"] == [130499], f"Erro ER 18/08: {er_18_08}"
    assert geo_18_08["disc_id"] == 17 and geo_18_08["conteudos"] == [130491], f"Erro GEO 18/08: {geo_18_08}"

    print("AUTOTESTES OFFLINE: PASSARAM COM SUCESSO (133 registros até 26/10/2026 validados).")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--login", action="store_true")
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--ate", default=date.today().isoformat(), help="última data a lançar (padrão: hoje)")
    ap.add_argument("--test-self", action="store_true", help="executa autotestes unitários offline e encerra")
    a = ap.parse_args()

    if a.test_self:
        executar_autotestes()
        return

    ate = date.fromisoformat(a.ate)

    plano, avisos = montar_plano(ate)
    with open("plano.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["data", "disciplina", "conteudos", "atividade"])
        for r in plano:
            w.writerow([fmt(r["data"]), r["disciplina"], ",".join(map(str, r["conteudos"])), r["atividade"]])
    print(f"{len(plano)} registros planejados (até {fmt(ate)}). Veja plano.csv")
    for av in avisos:
        print("AVISO:", av)

    with sync_playwright() as p:
        if a.login:
            b = p.chromium.launch(headless=False)
            c = b.new_context()
            pg = c.new_page()
            pg.goto(BASE)
            input("Faça login no navegador e pressione ENTER aqui... ")
            c.storage_state(path=STATE)
            b.close()
            print("Sessão salva em", STATE)
            return
        if not a.execute:
            print("DRY-RUN: nada foi lançado. Use --execute para lançar.")
            return
        if not os.path.exists(STATE):
            sys.exit("Rode primeiro com --login")

        b = p.chromium.launch(headless=not a.headed)
        c = b.new_context(storage_state=STATE)
        page = c.new_page()
        page.set_default_timeout(15000)
        rastreador = RastreadorPagina(page)

        ja = existentes(page)
        print(f"{len(ja)} registros já existentes encontrados (serão pulados).")

        novo_log = not os.path.exists("log.csv")
        with open("log.csv", "a", newline="", encoding="utf-8") as lf:
            lw = csv.writer(lf, delimiter=";")
            if novo_log:
                lw.writerow(["data", "disciplina", "status", "detalhe"])
            feitos = 0
            erros_consecutivos = 0
            for r in plano:
                chave = (r["disciplina"], fmt(r["data"]))
                if chave in ja:
                    lw.writerow([chave[1], chave[0], "PULADO", "já existe"])
                    continue
                if a.limit and feitos >= a.limit:
                    break
                try:
                    lancar(page, r, rastreador)
                    lw.writerow([chave[1], chave[0], "OK", ""])
                    print("OK    ", *chave)
                    erros_consecutivos = 0
                except Exception as e:
                    lw.writerow([chave[1], chave[0], "ERRO", str(e)])
                    print("ERRO  ", *chave, "->", e)
                    try:
                        page.screenshot(path=f"erro_{r['data'].isoformat()}_{r['disc_id']}.png")
                    except Exception:
                        pass
                    erros_consecutivos += 1
                    if erros_consecutivos >= 3:
                        print(
                            "ABORTANDO: 3 erros consecutivos detectados. "
                            "Verifique o arquivo diag_*.json antes de prosseguir."
                        )
                        lf.flush()
                        break
                lf.flush()
                feitos += 1
                time.sleep(1)
        b.close()


if __name__ == "__main__":
    main()