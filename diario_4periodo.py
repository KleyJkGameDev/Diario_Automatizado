#!/usr/bin/env python3
"""
Automação Unificada do i-Diário — 4º Período (29/10/2026 a 12/01/2027)
Turma: 2° ETAPA-NÍVEL I (classroom_id=743) | Escola: UEF ALICE ARAUJO (unity_id=51)

Módulos incluídos:
  - login       : abre o navegador para você fazer login e salva estado_login.json
  - conteudos   : lança Registros de Conteúdo (/registros-de-conteudos-por-disciplina/novo)
  - frequencia  : lança Frequência (/diario-de-frequencia/novo) com % configurável (inclui 0%)
  - avaliacoes  : cria Avaliações Numéricas (/avaliacoes/novo)
  - notas       : lança Notas no Diário de Avaliações (/diario-de-avaliacoes)
  - test-self   : executa autotestes offline de integridade do plano

Instalação:
    pip install playwright && playwright install chromium

Exemplos de uso:
    python diario_4periodo.py                         # abre menu interativo
    python diario_4periodo.py login                   # salva sessão de login
    python diario_4periodo.py test-self               # valida datas, feriados e IDs offline

    python diario_4periodo.py conteudos               # DRY-RUN (gera plano_4p.csv)
    python diario_4periodo.py conteudos --execute --limit 1 --headed

    python diario_4periodo.py frequencia --faltas-pct 0               # DRY-RUN com 0% de faltas
    python diario_4periodo.py frequencia --faltas-pct 0 --execute --headed
    python diario_4periodo.py frequencia --faltas-pct 30 --execute --seed 42 --headed

    python diario_4periodo.py avaliacoes              # DRY-RUN (lista 24 avaliações)
    python diario_4periodo.py avaliacoes --execute --limit 1 --headed

    python diario_4periodo.py notas                   # DRY-RUN (mostra configuração de notas)
    python diario_4periodo.py notas --min-nota 7 --max-nota 10 --seed 42 --execute --limit 1 --headed
"""
import argparse
import csv
import json
import os
import random
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit


def _import_playwright():
    from playwright.sync_api import sync_playwright
    return sync_playwright


# ==============================================================================
# CONFIGURAÇÃO GERAL — 4º PERÍODO
# ==============================================================================
BASE = os.environ.get("DIARIO_URL", "https://idiario.semed.bacabal.ma.gov.br/").rstrip("/")
STATE = "estado_login.json"

INICIO = date(2026, 10, 29)
FIM = date(2027, 1, 12)
PERIODO = 4
STEP_ID_4P = 3664  # 4º Período (29/10/2026 a 12/01/2027)
CLASSROOM_ID = 743
GRADE_ID = 4       # 2ª ETAPA - NÍVEL I (usado em Avaliações)
TEST_SETTING_ID = 1

# Feriados nacionais + Recesso de Natal/Ano Novo (23/12/2026 a 04/01/2027)
NAO_LETIVOS = {
    date(2026, 10, 30): "Dia não letivo no calendário escolar",
    date(2026, 11, 2): "Finados",
    date(2026, 11, 20): "Dia da Consciência Negra",
}
_d_rec = date(2026, 12, 23)
while _d_rec <= date(2027, 1, 4):
    NAO_LETIVOS[_d_rec] = "Recesso de Natal e Ano Novo"
    _d_rec += timedelta(days=1)

# weekday(): segunda=0 ... sexta=4 -> [(componente, [aulas])]
HORARIO = {
    0: [("Matemática", [1, 2]), ("Língua Portuguesa", [3, 4])],
    1: [("Geografia", [1, 2]), ("Ensino Religioso", [3]), ("Língua Portuguesa", [4, 5])],
    2: [("História", [1, 2]), ("Ciências", [3, 4])],
    3: [("Matemática", [1, 2]), ("História", [3]), ("Filosofia", [4])],
    4: [("Ciências", [1]), ("Geografia", [2]), ("Arte", [3]), ("Ensino Religioso", [4])],
}

D26 = lambda d, m: date(2026, m, d)

# (disc_id, [(content_id, descrição oficial do 4º período)], [atividades da metodologia])
DISCIPLINAS = {
    "Língua Portuguesa": (13, [
        (200351, "Leitura e interpretação de textos de diferentes gêneros (contos, crônicas, notícias, cartas, receitas, textos instrucionais)"),
        (200352, "Ideia central, informações explícitas e implícitas"),
        (200353, "Gênero narrativo: personagens, enredo, tempo, espaço e narrador"),
        (200354, "Pontuação: ponto final, interrogação, exclamação, vírgula em enumerações e discurso direto"),
        (200355, "Ortografia: palavras de uso frequente (uso de s/z, c/ç, g/j, h inicial)"),
        (200356, "Pronomes pessoais, possessivos e demonstrativos como recurso de coesão"),
        (200357, "Concordância nominal e verbal básica"),
        (200358, "Produção de texto: narrativa e relato pessoal; revisão e reescrita"),
    ], [
        "Leitura compartilhada e individual com roda de conversa sobre textos do cotidiano (notícias, receitas e cartas)",
        "Atividades de interpretação oral e escrita com ditados e jogos ortográficos",
        "Oficina de produção textual em etapas: planejar, escrever, revisar e reescrever em duplas",
    ]),
    "Matemática": (14, [
        (200362, "Frações: representação, leitura e comparação (metade, terça parte, quarta parte, décimos)"),
        (200363, "Números decimais: leitura, escrita, comparação e relação com frações e com o sistema monetário"),
        (200364, "Adição e subtração com números decimais; situações-problema com dinheiro"),
        (200365, "Medidas de comprimento (m, cm, km), massa (g, kg) e capacidade (ml, L)"),
        (200366, "Medidas de tempo: horas, minutos, calendário, leitura de relógios"),
        (200367, "Leitura e interpretação de tabelas e gráficos de colunas e de barras"),
        (200368, "Resolução de problemas envolvendo as quatro operações no contexto do trabalho e da vida diária"),
    ], [
        "Problematização a partir de situações reais de compras, receitas, medições e contas de consumo",
        "Uso de material concreto (régua, fita métrica, cédulas, moedas e copos medidores) em atividades práticas",
        "Construção e leitura de gráficos e tabelas com dados da própria turma",
    ]),
    "Ciências": (15, [
        (200369, "Pontos cardeais e orientação pela posição do Sol e da sombra"),
        (200370, "Movimentos de rotação e translação da Terra: dia, noite e estações do ano"),
        (200371, "A Lua: fases e periodicidade; calendários"),
        (200372, "Microrganismos: fungos, bactérias e vírus; benefícios e riscos"),
        (200373, "Prevenção de doenças: higiene, vacinação, saneamento básico e água potável"),
        (200374, "Saúde coletiva e cuidado com o meio ambiente"),
    ], [
        "Observação do céu e da sombra (gnômon) e uso de modelos e imagens sobre os movimentos da Terra e da Lua",
        "Experimentos simples sobre fermentação e microrganismos no cotidiano",
        "Roda de conversa sobre saúde, saneamento na comunidade e produção de cartazes de prevenção de doenças",
    ]),
    "História": (16, [
        (200383, "A história como construção humana: sujeitos, fontes e memória"),
        (200384, "Migrações: motivações e consequências no Brasil e no Maranhão"),
        (200385, "Diversidade cultural: contribuições das culturas indígenas, africanas e dos migrantes"),
        (200386, "Cidadania como conquista histórica; direitos humanos e respeito à diversidade"),
        (200387, "Patrimônio material e imaterial (festas, saberes, lugares), com destaque para o patrimônio maranhense"),
    ], [
        "Roda de conversa valorizando memórias, história oral e relatos de vida dos estudantes e familiares",
        "Análise de imagens, mapas, fotografias e documentos históricos",
        "Produção de linha do tempo e debates sobre direitos, cidadania e patrimônio cultural",
    ]),
    "Geografia": (17, [
        (188771, "Paisagens naturais e paisagens transformadas pela ação humana"),
        (200376, "Campo e cidade: trabalho, modos de vida e relações entre eles"),
        (200377, "Vegetação e biomas brasileiros, com destaque para Cerrado, Amazônia e Cocais no Maranhão"),
        (200378, "Problemas ambientais no entorno da escola e da moradia: lixo, queimadas, desmatamento"),
        (200379, "Conservação ambiental e consumo consciente"),
        (200380, "Leitura de mapas e uso de legendas"),
    ], [
        "Observação e registro da paisagem do entorno da escola a partir da realidade local de Bacabal",
        "Análise de imagens, fotografias e leitura orientada de mapas com legendas",
        "Roda de conversa e produção de cartaz ou mapa mental com propostas de cuidado ambiental",
    ]),
    "Arte": (18, [
        (200389, "Artes visuais: desenho, pintura, colagem e artesanato local"),
        (200390, "Cultura popular maranhense: bumba meu boi, tambor de crioula, cacuriá e artesanato"),
        (200391, "Música: ritmos, instrumentos e gêneros musicais brasileiros"),
        (200392, "Teatro e expressão corporal: improvisação e dramatização de situações do cotidiano"),
        (16182, "Patrimônio cultural material e imaterial"),
        (200393, "Artistas e espaços culturais (museus, centros culturais, feiras)"),
    ], [
        "Oficina prática de artes visuais com materiais acessíveis e recicláveis",
        "Apreciação de imagens, músicas e vídeos de manifestações culturais populares do Maranhão",
        "Dramatizações, dinâmicas de expressão corporal e mostra de trabalhos da turma",
    ]),
    "Ensino Religioso": (19, [
        (200394, "Diversidade religiosa e respeito às crenças e às não crenças"),
        (200395, "Símbolos, espaços e ritos sagrados de diferentes tradições"),
        (200396, "Tradição oral, mitos e narrativas sagradas nas culturas indígenas e afro-brasileiras"),
        (200397, "Valores éticos nas tradições religiosas: respeito, solidariedade, paz e cuidado com a vida"),
        (200398, "Liberdade de crença como direito e combate à intolerância religiosa"),
    ], [
        "Roda de conversa respeitando a vivência de cada estudante, sem proselitismo",
        "Leitura e narração de histórias, mitos e análise de símbolos de diferentes tradições",
        "Produção coletiva de painéis e cartazes sobre respeito, paz e liberdade de crença",
    ]),
    "Filosofia": (21, [
        (200408, "O conceito de Cidadania: da Grécia Antiga aos Direitos Humanos contemporâneos"),
        (200409, "A conquista histórica dos direitos civis, políticos e sociais no Brasil"),
        (200410, "Democracia, participação social e o papel do cidadão na fiscalização do poder público"),
        (200411, "Diferença entre Ética (reflexão) e Moral (regras de conduta da sociedade)"),
        (200412, 'Alteridade: o reconhecimento e o respeito ao "outro" na sua diferença'),
        (200413, "A filosofia do trabalho: o trabalho como realização humana versus exploração e alienação"),
        (200414, "Ética no mundo digital: o impacto das redes sociais, fake news e inteligência artificial nas relações humanas"),
    ], [
        "Roda de conversa e debates a partir de perguntas, fábulas e situações-problema cotidianas",
        "Dinâmicas de grupo com dilemas éticos e discussão de textos curtos e charges",
        "Registro das reflexões em frases e textos curtos valorizando a experiência dos estudantes",
    ]),
}

# Cronograma de Avaliações do 4º Período (todas até 16/12/2026)
PROVAS = {
    "Matemática":        [(D26(9, 11), "trabalho individual"), (D26(23, 11), "prova objetiva"), (D26(14, 12), "prova objetiva")],
    "Língua Portuguesa": [(D26(10, 11), "prova avaliativa"),   (D26(24, 11), "prova objetiva"), (D26(15, 12), "prova objetiva")],
    "História":          [(D26(11, 11), "trabalho individual"), (D26(25, 11), "prova objetiva"), (D26(9, 12), "prova avaliativa")],
    "Filosofia":         [(D26(12, 11), "trabalho escrito"),    (D26(26, 11), "prova objetiva"), (D26(10, 12), "trabalho escrito")],
    "Ensino Religioso":  [(D26(6, 11), "trabalho individual"),  (D26(4, 12), "prova objetiva"),  (D26(15, 12), "trabalho individual")],
    "Arte":              [(D26(13, 11), "trabalho prático"),    (D26(27, 11), "apresentação oral"), (D26(11, 12), "atividade individual e prova objetiva")],
    "Geografia":         [(D26(17, 11), "apresentação oral"),   (D26(1, 12), "prova objetiva"),  (D26(8, 12), "prova avaliativa")],
    "Ciências":          [(D26(18, 11), "trabalho escrito"),    (D26(2, 12), "prova objetiva"),  (D26(16, 12), "prova objetiva")],
}

FRASE_PROVA = {
    "prova objetiva": "Aplicação de prova objetiva",
    "prova avaliativa": "Aplicação de prova avaliativa",
    "trabalho individual": "Entrega e correção de trabalho individual",
    "trabalho escrito": "Entrega e correção de trabalho escrito",
    "trabalho prático": "Apresentação e avaliação de trabalho prático",
    "apresentação oral": "Apresentações orais dos estudantes",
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

# Alunos que podem faltar quando faltas-pct > 0 (student_id): seq 2, 6, 7, 9, 14, 15, 19
ALUNOS_FALTOSOS = {
    8173: "Flávio Correia Pinheiro",
    18001: "Karliane de Paula Silva",
    18779: "Marcelina Santos Silva",
    14331: "Maria das Dores Cardoso Silva",
    8199: "Maria do Socorro Silva",
    14332: "Raimunda Barbosa da Silva",
    18983: "Rosimary Lima Sousa",
}

DISC_ID_PARA_CONTEUDOS = {
    disc_id: [cid for cid, _ in lista_c]
    for _, (disc_id, lista_c, _) in DISCIPLINAS.items()
}

# Seletores — Registro de Conteúdo
SEL_FORM = "#new_discipline_content_record"
SEL_DISC = "#discipline_content_record_discipline_id"
SEL_DATA = "#discipline_content_record_content_record_attributes_record_date"
SEL_ATIV = "#discipline_content_record_content_record_attributes_daily_activities_record"


# ==============================================================================
# UTILITÁRIOS COMUNS
# ==============================================================================
class DiaNaoLetivoError(RuntimeError):
    """Sinaliza que o i-Diário recusou a data por não ser dia letivo no calendário."""


def eh_erro_dia_nao_letivo(msg):
    t = (msg or "").lower()
    return any(p in t for p in (
        "deve ser um dia letivo",
        "não é um dia letivo",
        "dia não letivo",
        "nao e um dia letivo",
        "dia nao letivo",
    ))


def fmt(d):
    return d.strftime("%d/%m/%Y")


def parse_data_br(s):
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})", s or "")
    if not m:
        return None
    return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))


def limpo(s):
    return s.strip().rstrip(".")


def datas_de_aula(nome):
    out, d = [], INICIO
    while d <= FIM:
        if d not in NAO_LETIVOS and any(n == nome for n, _ in HORARIO.get(d.weekday(), [])):
            out.append(d)
        d += timedelta(days=1)
    return out


def sanitizar_url(u):
    try:
        sp = urlsplit(str(u))
        sensiveis = {"authenticity_token", "csrf", "token", "signature", "x-amz-signature", "x-amz-credential"}
        qs = [(k, "[REDACTED]" if any(s in k.lower() for s in sensiveis) else v[:80])
              for k, v in parse_qsl(sp.query, keep_blank_values=True)]
        q = urlencode(qs)
        return f"{sp.path}{'?' + q if q else ''}"
    except Exception:
        return "[url-invalida]"


def esperar_ajax(page, timeout=15000, pausa_inicial_ms=200):
    if pausa_inicial_ms > 0:
        page.wait_for_timeout(pausa_inicial_ms)
    try:
        page.wait_for_function("() => !window.jQuery || window.jQuery.active === 0", timeout=timeout)
    except Exception:
        pass


class RastreadorPagina:
    """Coleta console errors e respostas XHR (incluindo /conteudos.json) sem expor segredos."""
    def __init__(self, page):
        self.console_erros = []
        self.rede = []
        self.ultimos_conteudos_xhr = {}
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
                self.console_erros.append({"tipo": msg.type, "texto": (msg.text or "")[:300]})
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
                resumo = None
                if req.resource_type in ("xhr", "fetch"):
                    try:
                        ctype = (resp.headers.get("content-type") or "").lower()
                        if any(k in ctype for k in ("json", "html", "javascript", "text")):
                            raw = resp.text()
                            if "/conteudos.json" in resp.url and resp.status == 200:
                                try:
                                    parsed = json.loads(raw)
                                    if isinstance(parsed, dict) and isinstance(parsed.get("contents"), list):
                                        qs_dict = dict(parse_qsl(urlsplit(resp.url).query))
                                        self.ultimos_conteudos_xhr[
                                            (str(qs_dict.get("discipline_id", "")), str(qs_dict.get("date", "")))
                                        ] = parsed["contents"]
                                except Exception:
                                    pass
                            resumo = re.sub(
                                r'authenticity_token["\'\s:=]+[^"\'&\s<>]+',
                                'authenticity_token=[REDACTED]',
                                raw
                            )[:240].strip()
                    except Exception:
                        resumo = None
                self.rede.append({
                    "metodo": req.method, "tipo": req.resource_type,
                    "url": sanitizar_url(resp.url), "status": resp.status, "amostra": resumo
                })
                if len(self.rede) > 30:
                    self.rede.pop(0)
        except Exception:
            pass

    def _on_requestfailed(self, req):
        try:
            if req.resource_type in ("xhr", "fetch", "document"):
                self.rede.append({
                    "metodo": req.method, "tipo": req.resource_type,
                    "url": sanitizar_url(req.url), "status": "FAILED",
                    "amostra": str(req.failure)[:200] if req.failure else "failed"
                })
        except Exception:
            pass


# ==============================================================================
# MÓDULO 0: LOGIN
# ==============================================================================
def cmd_login(_args):
    with _import_playwright()() as p:
        b = p.chromium.launch(headless=False)
        c = b.new_context()
        pg = c.new_page()
        pg.goto(BASE)
        input("\nFaça login no navegador (selecione o perfil de Professor) e pressione ENTER aqui... ")
        c.storage_state(path=STATE)
        b.close()
        print("Sessão salva em", STATE)


# ==============================================================================
# MÓDULO 1: REGISTRO DE CONTEÚDO
# ==============================================================================
def dividir_grupos(n, m):
    if n >= m:
        base, extra = divmod(n, m)
        grupos, i = [], 0
        for j in range(m):
            t = base + (1 if j < extra else 0)
            grupos.append(list(range(i, i + t)))
            i += t
        return grupos
    return [[i] if i < n else list(range(n)) for i in range(m)]


def texto_aula(nome, conteudo, pos, tam, atividades, retomada=False):
    c, fx = limpo(conteudo), FIXACAO[nome]
    a1 = limpo(atividades[pos % len(atividades)])
    a2 = limpo(atividades[(pos + 1) % len(atividades)])
    if retomada:
        opcoes = [
            f'Retomada do conteúdo "{c}" em consolidação para a avaliação final: revisão dos pontos principais e {fx}, com correção coletiva.',
            f'Consolidação de "{c}". Atividade desenvolvida: {a1}. Socialização das respostas e esclarecimento de dúvidas.',
            f'Revisão e aprofundamento de "{c}" com {fx} e síntese no caderno. Atividade desenvolvida: {a2}.',
        ]
        return opcoes[pos % 3]
    if pos >= 4:
        pos = 1 + (pos - 1) % 3
    if tam == 1:
        return (f'Apresentação e desenvolvimento do conteúdo "{c}": roda de conversa para levantar os '
                f'conhecimentos prévios dos estudantes e aula expositiva e dialogada. Atividade desenvolvida: '
                f'{a1}. Fixação com {fx} e correção coletiva.')
    fases = [
        f'Apresentação do conteúdo "{c}": roda de conversa para levantar os conhecimentos prévios dos estudantes jovens e adultos e explanação inicial do tema, com registro no quadro.',
        f'Aula expositiva e dialogada sobre "{c}", relacionando o tema ao cotidiano dos estudantes. Atividade desenvolvida: {a1}.',
        f'Aprofundamento de "{c}" com {fx}, correção coletiva no quadro e esclarecimento de dúvidas.',
        f'Retomada e sistematização de "{c}". Atividade desenvolvida: {a2}. Socialização das produções e síntese final no caderno.',
    ]
    return fases[pos % 4]


def montar_plano_conteudos(ate):
    plano, avisos = [], []
    for nome, (disc_id, conteudos, atividades) in DISCIPLINAS.items():
        aulas = datas_de_aula(nome)
        provas = sorted((d, t) for d, t in PROVAS[nome] if d in aulas)
        for d, t in PROVAS[nome]:
            if d not in aulas:
                avisos.append(f"{nome}: avaliação '{t}' em {fmt(d)} cai em dia SEM aula/feriado -> ignorada")
        desc = [c for _, c in conteudos]
        grupos = dividir_grupos(len(conteudos), len(provas))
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
            if ensino:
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
                t = (f"Atividade de recuperação da aprendizagem e fechamento do 4º período, com {fx} sobre os "
                     f"conteúdos trabalhados ({lista_todos}).")
            regs[d] = (todos, t)
        for d, (idx, txt) in regs.items():
            if d <= ate:
                plano.append(dict(data=d, disciplina=nome, disc_id=disc_id,
                                  conteudos=[conteudos[i][0] for i in idx], atividade=txt))
    plano.sort(key=lambda r: (r["data"], r["disciplina"]))
    return plano, avisos


def existentes_conteudos(page):
    achados, n = set(), 1
    while n <= 80:
        page.goto(f"{BASE}/registros-de-conteudos-por-disciplina?filter[by_author]=my_plans&page={n}")
        if "/usuarios/" in page.url:
            raise RuntimeError("Sessão expirada: rode novamente com 'login'")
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


def obter_ids_lista_atual(page):
    try:
        return page.evaluate("""() => {
            return Array.from(document.querySelectorAll('#contents-list [id^="content_record_"]'))
                .map(el => parseInt(el.id.replace('content_record_', ''), 10))
                .filter(n => !Number.isNaN(n));
        }""")
    except Exception:
        return []


def selecionar_disciplina_select2(page, disc_id, disc_nome):
    val_str = str(disc_id)
    page.wait_for_selector(SEL_DISC, state="attached", timeout=10000)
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
                if (item.inner_text() or "").strip().lower().startswith(disc_nome.lower()):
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
    page.wait_for_function(
        "([sel, val]) => { const el = document.querySelector(sel); return !!el && String(el.value) === String(val); }",
        arg=[SEL_DISC, val_str], timeout=10000
    )


def preencher_data_conteudo(page, data_str):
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
            if (window.jQuery) window.jQuery(el).trigger('change');
            else el.dispatchEvent(new Event('change', {bubbles: true}));
        }""", [SEL_DATA, data_str])
        esperar_ajax(page, pausa_inicial_ms=250)
    page.locator(SEL_ATIV).click()
    esperar_ajax(page, pausa_inicial_ms=150)


def garantir_lista_conteudos_no_dom(page, r, rastreador):
    alvos = [int(x) for x in r["conteudos"]]
    disc_id_str = str(r["disc_id"])
    data_str = fmt(r["data"])

    def alvos_no_dom():
        atuais = set(obter_ids_lista_atual(page))
        return all(cid in atuais for cid in alvos)

    fim_espera = time.time() + 5.0
    while time.time() < fim_espera:
        esperar_ajax(page, pausa_inicial_ms=100)
        if alvos_no_dom():
            return
        page.wait_for_timeout(200)

    val_disc = page.evaluate("sel => { const el = document.querySelector(sel); return el ? String(el.value) : ''; }", SEL_DISC)
    if val_disc != disc_id_str:
        selecionar_disciplina_select2(page, r["disc_id"], r["disciplina"])
        fim_espera2 = time.time() + 4.0
        while time.time() < fim_espera2:
            if alvos_no_dom():
                return
            page.wait_for_timeout(200)

    conteudos_servidor = None
    if rastreador is not None:
        conteudos_servidor = rastreador.ultimos_conteudos_xhr.get((disc_id_str, data_str))
        if not conteudos_servidor:
            for (d_id, _dt), cont_list in reversed(list(rastreador.ultimos_conteudos_xhr.items())):
                if d_id == disc_id_str and cont_list:
                    conteudos_servidor = cont_list
                    break

    if not conteudos_servidor:
        conteudos_servidor = page.evaluate("""async ([discId, dateStr]) => {
            const clsEl = document.querySelector('#discipline_content_record_content_record_attributes_classroom_id');
            const classroomId = clsEl ? clsEl.value : '743';
            const params = new URLSearchParams({
                classroom_id: String(classroomId), discipline_id: String(discId),
                date: String(dateStr), fetch_for_discipline_records: 'true'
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


def marcar_conteudos_exatos(page, alvos):
    alvos_set = {int(x) for x in alvos}
    page.evaluate("""([alvos]) => {
        const alvosSet = new Set(alvos.map(Number));
        document.querySelectorAll('#contents-list li[id^="content_record_"]').forEach(li => {
            const inp = li.querySelector('input[type="checkbox"]');
            if (!inp) return;
            if (inp.checked && !alvosSet.has(Number(inp.value))) {
                if (window.jQuery && window.jQuery(li).hasClass('initialized')) window.jQuery(li).trigger('click');
                else { inp.checked = false; inp.dispatchEvent(new Event('change', {bubbles: true})); }
            }
        });
    }""", [list(alvos_set)])

    for cid in alvos:
        ja_marcado = page.evaluate("""id => {
            const li = document.getElementById('content_record_' + id);
            const inp = li ? li.querySelector('input[type="checkbox"]') : null;
            return !!(inp && inp.checked);
        }""", cid)
        if not ja_marcado:
            try:
                page.locator(f"#content_record_{cid}").click(timeout=3000)
            except Exception:
                pass
            page.wait_for_timeout(100)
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


def lancar_conteudo(page, r, rastreador=None):
    if rastreador is not None:
        rastreador.limpar()
    data_str = fmt(r["data"])
    disc_id = int(r["disc_id"])
    disc_nome = r["disciplina"]
    alvos = [int(x) for x in r["conteudos"]]

    ids_validos = set(DISC_ID_PARA_CONTEUDOS.get(disc_id, []))
    for cid in alvos:
        if cid not in ids_validos:
            raise RuntimeError(f"Conteúdo {cid} não pertence à disciplina {disc_nome} (ID {disc_id}).")

    page.goto(f"{BASE}/registros-de-conteudos-por-disciplina/novo")
    if "/usuarios/" in page.url:
        raise RuntimeError("Sessão expirada: rode novamente com 'login'")
    page.wait_for_selector(SEL_FORM, state="attached", timeout=15000)
    page.wait_for_selector(SEL_DATA, state="visible", timeout=15000)

    preencher_data_conteudo(page, data_str)
    selecionar_disciplina_select2(page, disc_id, disc_nome)
    garantir_lista_conteudos_no_dom(page, r, rastreador)

    for cid in alvos:
        page.wait_for_selector(f"#content_record_{cid}", state="attached", timeout=8000)

    marcar_conteudos_exatos(page, alvos)
    marcados = page.evaluate(
        "() => [...document.querySelectorAll('#contents-list input[type=\"checkbox\"]:checked')].map(i => +i.value)"
    )
    if sorted(marcados) != sorted(alvos):
        raise RuntimeError(f"conteúdos marcados {marcados} != esperados {alvos}")

    texto_esperado = r["atividade"].strip()
    page.fill(SEL_ATIV, texto_esperado)
    page.evaluate("""sel => {
        const el = document.querySelector(sel);
        if (el) {
            el.dispatchEvent(new Event('input', {bubbles: true}));
            el.dispatchEvent(new Event('change', {bubbles: true}));
        }
    }""", SEL_ATIV)

    page.click("input[type=submit][value=Salvar]")
    page.wait_for_load_state("networkidle", timeout=20000)

    erro_dom = page.locator("#flash-messages .alert-danger, .has-error, .help-inline, .error").count()
    if erro_dom or page.url.rstrip("/").endswith("/novo"):
        msg = page.locator("#flash-messages, .has-error, .help-inline, .error").all_inner_texts()
        detalhe = " | ".join(m.strip() for m in msg if m.strip()) or "permaneceu em /novo"
        if eh_erro_dia_nao_letivo(detalhe):
            raise DiaNaoLetivoError(detalhe)
        raise RuntimeError("falha ao salvar: " + detalhe)


def cmd_conteudos(args):
    ate = date.fromisoformat(args.ate)
    plano, avisos = montar_plano_conteudos(ate)
    with open("plano_4p.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["data", "disciplina", "conteudos", "atividade"])
        for r in plano:
            w.writerow([fmt(r["data"]), r["disciplina"], ",".join(map(str, r["conteudos"])), r["atividade"]])
    print(f"[CONTEÚDOS] {len(plano)} registros planejados (até {fmt(ate)}). Veja plano_4p.csv")
    for av in avisos:
        print("AVISO:", av)
    if not args.execute:
        print("DRY-RUN: nada foi lançado. Use --execute para lançar.")
        return
    if not os.path.exists(STATE):
        sys.exit("Rode primeiro: python diario_4periodo.py login")

    with _import_playwright()() as p:
        b = p.chromium.launch(headless=not args.headed)
        c = b.new_context(storage_state=STATE)
        page = c.new_page()
        page.set_default_timeout(15000)
        rastreador = RastreadorPagina(page)
        ja = existentes_conteudos(page)
        print(f"{len(ja)} registros já existentes encontrados (serão pulados).")

        log_path = Path("log_conteudos_4p.csv")
        novo_log = not log_path.exists()
        with log_path.open("a", newline="", encoding="utf-8") as lf:
            lw = csv.writer(lf, delimiter=";")
            if novo_log:
                lw.writerow(["data", "disciplina", "status", "detalhe"])
            feitos, erros_seq = 0, 0
            dias_nao_letivos_detectados = set()
            for r in plano:
                chave = (r["disciplina"], fmt(r["data"]))
                if chave in ja:
                    lw.writerow([chave[1], chave[0], "PULADO", "já existe"])
                    continue
                if r["data"] in dias_nao_letivos_detectados:
                    lw.writerow([chave[1], chave[0], "PULADO_NAO_LETIVO", "dia não letivo no calendário"])
                    print("PULADO", *chave, "-> dia não letivo (pulado automaticamente)")
                    lf.flush()
                    continue
                if args.limit and feitos >= args.limit:
                    break
                try:
                    lancar_conteudo(page, r, rastreador)
                    lw.writerow([chave[1], chave[0], "OK", ""])
                    print("OK    ", *chave)
                    erros_seq = 0
                    feitos += 1
                except DiaNaoLetivoError as e:
                    dias_nao_letivos_detectados.add(r["data"])
                    lw.writerow([chave[1], chave[0], "PULADO_NAO_LETIVO", str(e)])
                    print("PULADO", *chave, "-> dia não letivo no calendário (pulando o restante do dia)")
                except Exception as e:
                    lw.writerow([chave[1], chave[0], "ERRO", str(e)])
                    print("ERRO  ", *chave, "->", e)
                    try:
                        page.screenshot(path=f"erro_cont_{r['data'].isoformat()}_{r['disc_id']}.png")
                    except Exception:
                        pass
                    erros_seq += 1
                    feitos += 1
                    if erros_seq >= 3:
                        print("ABORTANDO: 3 erros consecutivos.")
                        break
                lf.flush()
                time.sleep(1)
        b.close()


# ==============================================================================
# MÓDULO 2: FREQUÊNCIA (COM % DE FALTA CONFIGURÁVEL, INCLUINDO 0%)
# ==============================================================================
JS_FREQ_PREENCHER = """
([dataBr, discId, aulas]) => {
  const $ = window.jQuery;
  const dt = document.querySelector('#daily_frequency_frequency_date');
  dt.value = dataBr;
  dt.dispatchEvent(new Event('input', {bubbles: true}));
  dt.dispatchEvent(new Event('change', {bubbles: true}));
  $('#daily_frequency_discipline_id').select2('val', String(discId)).trigger('change');
  $('#class_numbers').select2('val', aulas).trigger('change');
  return {
    data: dt.value,
    disc: $('#daily_frequency_discipline_id').select2('val'),
    aulas: $('#class_numbers').select2('val'),
  };
}
"""

JS_FREQ_MARCAR = """
(faltosos) => {
  const set = new Set(faltosos.map(String));
  let marcados = 0;
  document.querySelectorAll('tr.nested-fields').forEach(tr => {
    const sid = tr.querySelector('input[name$="[student_id]"]').value;
    const falta = set.has(sid);
    tr.querySelectorAll('input[type=checkbox][data-id="checkbox-id"]').forEach(cb => {
      if (cb.checked === falta) { cb.click(); }
      if (falta) marcados++;
    });
  });
  return marcados;
}
"""

JS_FREQ_ESTADO = """
() => {
  const rows = [...document.querySelectorAll('tr.nested-fields')];
  const ausentes = [];
  rows.forEach(tr => {
    const sid = tr.querySelector('input[name$="[student_id]"]').value;
    const cbs = [...tr.querySelectorAll('input[type=checkbox][data-id="checkbox-id"]')];
    if (cbs.length && cbs.every(c => !c.checked)) ausentes.push(sid);
  });
  const nr = document.querySelector('#new_record');
  return {alunos: rows.length, ausentes, novo: nr ? nr.value : null};
}
"""


def gerar_agenda_frequencia(ate):
    agenda = []
    d = INICIO
    while d <= min(FIM, ate):
        if d.weekday() in HORARIO and d not in NAO_LETIVOS:
            for comp, aulas in HORARIO[d.weekday()]:
                agenda.append((d, comp, aulas))
        d += timedelta(days=1)
    return agenda


def sortear_faltas_por_dia(agenda, faltas_pct, rng):
    """
    faltas_pct: float de 0 a 100.
    Se 0: nenhum aluno falta em nenhum dia (100% de presença da turma).
    """
    prob = max(0.0, min(100.0, float(faltas_pct))) / 100.0
    dias = sorted({a[0] for a in agenda})
    if prob == 0.0:
        return {d: set() for d in dias}
    return {d: {sid for sid in ALUNOS_FALTOSOS if rng.random() < prob} for d in dias}


def lancar_frequencia_item(page, d, comp, aulas, faltosos, args):
    disc_id = DISCIPLINAS[comp][0]
    page.goto(f"{BASE}/diario-de-frequencia/novo", wait_until="domcontentloaded")
    if "/usuarios/" in page.url:
        raise RuntimeError("Sessão expirada: rode novamente com 'login'")
    page.wait_for_selector("#daily_frequency_frequency_date")
    page.wait_for_timeout(600)

    page.evaluate(
        "(c)=>{const $=window.jQuery; const el=$('#daily_frequency_classroom_id');"
        "if(!el.val()) el.select2('val', String(c)).trigger('change');}", CLASSROOM_ID)

    ret = page.evaluate(JS_FREQ_PREENCHER, [fmt(d), disc_id, aulas])
    page.wait_for_timeout(400)
    if ret["data"] != fmt(d) or str(ret["disc"]) != str(disc_id) \
            or sorted(map(int, ret["aulas"] or [])) != sorted(aulas):
        return "ERRO", f"campos não preenchidos: {ret}"

    page.click("input[type=submit][value='Carregar']")
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(500)

    if page.locator("tr.nested-fields").count() == 0:
        msg = " ".join(page.locator("#flash-messages .alert").all_inner_texts()).strip()
        if eh_erro_dia_nao_letivo(msg):
            return "PULADO_NAO_LETIVO", msg
        return "ERRO", f"lista de alunos não carregou: {msg or 'sem mensagem'}"

    estado = page.evaluate(JS_FREQ_ESTADO)
    if estado["novo"] == "false" and not args.sobrescrever:
        return "PULADO", "frequência já lançada (use --sobrescrever)"

    page.evaluate(JS_FREQ_MARCAR, sorted(faltosos))
    estado = page.evaluate(JS_FREQ_ESTADO)
    esperado = {str(s) for s in faltosos}
    if set(estado["ausentes"]) != esperado:
        return "ERRO", f"conferência falhou: esperado {sorted(esperado)} / marcado {estado['ausentes']}"

    page.click("input[type=submit][value='Salvar']")
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(800)
    erros = page.locator(".alert-danger:visible").all_inner_texts()
    if erros:
        txt_err = " ".join(erros).strip()[:200]
        if eh_erro_dia_nao_letivo(txt_err):
            return "PULADO_NAO_LETIVO", txt_err
        return "ERRO", txt_err
    return "OK", f"faltas={len(esperado)}"


def cmd_frequencia(args):
    if not (0.0 <= args.faltas_pct <= 100.0):
        sys.exit("--faltas-pct deve estar entre 0 e 100.")
    ate = date.fromisoformat(args.ate)
    agenda = gerar_agenda_frequencia(ate)
    rng = random.Random(args.seed)
    faltas = sortear_faltas_por_dia(agenda, args.faltas_pct, rng)
    total_faltas = sum(len(v) for v in faltas.values())

    print(f"[FREQUÊNCIA] {len(agenda)} lançamentos em {len(faltas)} dias letivos (até {fmt(ate)}) | "
          f"prob. de falta={args.faltas_pct:g}% | total de faltas sorteadas={total_faltas}")
    if not args.execute:
        for d in sorted(faltas):
            itens = "; ".join(f"{c} {a}" for dd, c, a in agenda if dd == d)
            print(f"  {fmt(d)} {['seg','ter','qua','qui','sex'][d.weekday()]} | {itens} | faltas: {len(faltas[d])}")
        print("DRY-RUN: nada foi lançado. Use --execute para lançar.")
        return
    if not os.path.exists(STATE):
        sys.exit("Rode primeiro: python diario_4periodo.py login")

    log_path = Path("log_frequencia_4p.csv")
    feitos_prev = set()
    if log_path.exists():
        with log_path.open(encoding="utf-8") as f:
            feitos_prev = {(r["data"], r["componente"]) for r in csv.DictReader(f, delimiter=";") if r["status"] == "OK"}

    with _import_playwright()() as p:
        b = p.chromium.launch(headless=not args.headed)
        c = b.new_context(storage_state=STATE)
        page = c.new_page()
        page.set_default_timeout(15000)

        novo_log = not log_path.exists()
        with log_path.open("a", newline="", encoding="utf-8") as lf:
            lw = csv.writer(lf, delimiter=";")
            if novo_log:
                lw.writerow(["data", "componente", "aulas", "status", "detalhe"])
            feitos, erros_seq = 0, 0
            dias_nao_letivos_detectados = set()
            for d, comp, aulas in agenda:
                if (fmt(d), comp) in feitos_prev:
                    continue
                if d in dias_nao_letivos_detectados:
                    print(f"PULADO {fmt(d)} {comp:<18} aulas {aulas} -> dia não letivo (pulado automaticamente)")
                    lw.writerow([fmt(d), comp, ",".join(map(str, aulas)), "PULADO_NAO_LETIVO", "dia não letivo no calendário"])
                    lf.flush()
                    continue
                if args.limit and feitos >= args.limit:
                    break
                try:
                    status, det = lancar_frequencia_item(page, d, comp, aulas, faltas[d], args)
                except Exception as e:
                    status, det = "ERRO", str(e)[:200]
                if status == "PULADO_NAO_LETIVO":
                    dias_nao_letivos_detectados.add(d)
                    print(f"PULADO {fmt(d)} {comp:<18} aulas {aulas} -> dia não letivo no calendário (pulando o restante do dia)")
                else:
                    print(f"{status:6s} {fmt(d)} {comp:<18} aulas {aulas} -> {det}")
                lw.writerow([fmt(d), comp, ",".join(map(str, aulas)), status, det])
                lf.flush()
                if status == "OK":
                    feitos += 1
                    erros_seq = 0
                elif status == "ERRO":
                    erros_seq += 1
                    if erros_seq >= 3:
                        print("ABORTANDO: 3 erros consecutivos.")
                        break
                time.sleep(0.5)
        b.close()


# ==============================================================================
# MÓDULO 3: LANÇAMENTO DE AVALIAÇÕES NUMÉRICAS
# ==============================================================================
def montar_lista_avaliacoes():
    itens = []
    for disc, lista in PROVAS.items():
        disc_id = DISCIPLINAS[disc][0]
        for pd, tipo in lista:
            desc = tipo[0].upper() + tipo[1:]
            itens.append(dict(data=pd, disciplina=disc, disc_id=disc_id, descricao=desc))
    itens.sort(key=lambda x: (x["data"], x["disciplina"]))
    return itens


def existentes_avaliacoes(page):
    achados, n = set(), 1
    while n <= 30:
        page.goto(f"{BASE}/avaliacoes?page={n}")
        if "/usuarios/" in page.url:
            raise RuntimeError("Sessão expirada: rode novamente com 'login'")
        page.wait_for_selector("#resources-tbody", state="attached")
        linhas = page.locator("#resources-tbody tr")
        if linhas.count() == 0:
            break
        for i in range(linhas.count()):
            tds = linhas.nth(i).locator("td")
            if tds.count() < 6:
                continue
            disc = re.sub(r"\s*\(EJAI\)", "", tds.nth(2).inner_text().strip())
            data_s = tds.nth(3).inner_text().strip()
            desc = tds.nth(5).inner_text().strip().lower()
            achados.add((disc, data_s, desc))
        if page.locator("ul.pagination a[rel='next']").count() == 0:
            break
        n += 1
    return achados


def lancar_avaliacao(page, item, peso):
    page.goto(f"{BASE}/avaliacoes/novo", wait_until="domcontentloaded")
    if "/usuarios/" in page.url:
        raise RuntimeError("Sessão expirada: rode novamente com 'login'")
    page.wait_for_selector("#new_avaliation", state="attached", timeout=15000)
    page.wait_for_selector("#avaliation_test_date", state="visible", timeout=15000)

    page.evaluate("""([discId, dataBr, desc, peso, gradeId]) => {
        const $ = window.jQuery;
        $('#avaliation_discipline_id').select2('val', String(discId)).trigger('change');
        const dt = document.querySelector('#avaliation_test_date');
        dt.value = dataBr;
        dt.dispatchEvent(new Event('input', {bubbles: true}));
        dt.dispatchEvent(new Event('change', {bubbles: true}));
        document.querySelector('#avaliation_description').value = desc;
        const pw = document.querySelector('#avaliation_weight');
        pw.value = String(peso);
        pw.dispatchEvent(new Event('input', {bubbles: true}));
        pw.dispatchEvent(new Event('change', {bubbles: true}));
        const gr = $('#avaliation_grade_ids');
        if (!gr.val()) gr.select2('val', [String(gradeId)]).trigger('change');
    }""", [item["disc_id"], fmt(item["data"]), item["descricao"], peso, GRADE_ID])
    esperar_ajax(page, pausa_inicial_ms=300)

    page.click("input[type=submit][value='Salvar']")
    page.wait_for_load_state("networkidle", timeout=20000)

    erros = page.locator("#flash-messages .alert-danger, .has-error, .help-inline, .error").all_inner_texts()
    erros = [e.strip() for e in erros if e.strip()]
    if erros or page.url.rstrip("/").endswith("/novo"):
        raise RuntimeError("falha ao salvar avaliação: " + (" | ".join(erros) or "permaneceu em /novo"))


def cmd_avaliacoes(args):
    itens = montar_lista_avaliacoes()
    print(f"[AVALIAÇÕES] {len(itens)} avaliações planejadas para o 4º período (peso={args.peso}):")
    for it in itens:
        print(f"  {fmt(it['data'])} | {it['disciplina']:<18} | {it['descricao']}")
    if not args.execute:
        print("DRY-RUN: nada foi criado. Use --execute para criar no i-Diário.")
        return
    if not os.path.exists(STATE):
        sys.exit("Rode primeiro: python diario_4periodo.py login")

    with _import_playwright()() as p:
        b = p.chromium.launch(headless=not args.headed)
        c = b.new_context(storage_state=STATE)
        page = c.new_page()
        page.set_default_timeout(15000)
        ja = existentes_avaliacoes(page)
        print(f"{len(ja)} avaliações já existentes encontradas (serão puladas se idênticas).")

        log_path = Path("log_avaliacoes_4p.csv")
        novo_log = not log_path.exists()
        with log_path.open("a", newline="", encoding="utf-8") as lf:
            lw = csv.writer(lf, delimiter=";")
            if novo_log:
                lw.writerow(["data", "disciplina", "descricao", "status", "detalhe"])
            feitos, erros_seq = 0, 0
            for it in itens:
                chave = (it["disciplina"], fmt(it["data"]), it["descricao"].lower())
                if chave in ja:
                    lw.writerow([fmt(it["data"]), it["disciplina"], it["descricao"], "PULADO", "já existe"])
                    continue
                if args.limit and feitos >= args.limit:
                    break
                try:
                    lancar_avaliacao(page, it, args.peso)
                    lw.writerow([fmt(it["data"]), it["disciplina"], it["descricao"], "OK", ""])
                    print("OK    ", fmt(it["data"]), it["disciplina"], "-", it["descricao"])
                    erros_seq = 0
                except Exception as e:
                    lw.writerow([fmt(it["data"]), it["disciplina"], it["descricao"], "ERRO", str(e)])
                    print("ERRO  ", fmt(it["data"]), it["disciplina"], "->", e)
                    try:
                        page.screenshot(path=f"erro_aval_{it['data'].isoformat()}_{it['disc_id']}.png")
                    except Exception:
                        pass
                    erros_seq += 1
                    if erros_seq >= 3:
                        print("ABORTANDO: 3 erros consecutivos.")
                        break
                lf.flush()
                feitos += 1
                time.sleep(0.8)
        b.close()


# ==============================================================================
# MÓDULO 4: LANÇAMENTO DE NOTAS (via /avaliacoes -> "Salvar e lançar notas")
# ==============================================================================
def listar_avaliacoes_4p_para_notas(page):
    """
    Percorre /avaliacoes?filter[by_step_id]=3664 (4º Período) e coleta os links
    /avaliacoes/<ID>/editar de todas as avaliações criadas no 4º período.
    Motivo: /diario-de-avaliacoes só exibe avaliações que já tiveram um diário aberto;
    abrir /avaliacoes/<ID>/editar e clicar em 'Salvar e lançar notas' cria/abre o diário
    automaticamente e redireciona para /diario-de-avaliacoes/<daily_note_id>/editar.
    """
    encontrados, vistos = [], set()
    n = 1
    while n <= 30:
        page.goto(f"{BASE}/avaliacoes?filter[by_step_id]={STEP_ID_4P}&page={n}", wait_until="domcontentloaded")
        if "/usuarios/" in page.url:
            raise RuntimeError("Sessão expirada: rode novamente com 'login'")
        page.wait_for_selector("#resources-tbody", state="attached", timeout=15000)
        linhas = page.locator("#resources-tbody tr")
        if linhas.count() == 0:
            break
        for i in range(linhas.count()):
            tr = linhas.nth(i)
            tds = tr.locator("td")
            if tds.count() < 6:
                continue
            disc = re.sub(r"\s*\(EJAI\)", "", tds.nth(2).inner_text().strip())
            data_s = tds.nth(3).inner_text().strip()
            etapa = tds.nth(4).inner_text().strip()
            desc = tds.nth(5).inner_text().strip()
            dt = parse_data_br(data_s)
            if "4º Período" not in etapa and (not dt or not (INICIO <= dt <= FIM)):
                continue
            link_loc = tr.locator("a[href*='/avaliacoes/'][href$='/editar']").first
            if link_loc.count() == 0:
                continue
            href = link_loc.get_attribute("href")
            if not href or href in vistos:
                continue
            vistos.add(href)
            encontrados.append({
                "href": href,
                "data": dt or INICIO,
                "data_s": data_s,
                "disciplina": disc,
                "descricao": desc,
            })
        if page.locator("ul.pagination a[rel='next']").count() == 0:
            break
        n += 1
    encontrados.sort(key=lambda x: (x["data"], x["disciplina"], x["href"]))
    return encontrados


def lancar_notas_via_avaliacao(page, item, min_nota, max_nota, rng, sobrescrever):
    url = item["href"] if item["href"].startswith("http") else f"{BASE}{item['href']}"
    page.goto(url, wait_until="domcontentloaded")
    if "/usuarios/" in page.url:
        raise RuntimeError("Sessão expirada: rode novamente com 'login'")
    btn_lancar = page.locator("input[type=submit][value='Salvar e lançar notas']")
    btn_lancar.wait_for(state="visible", timeout=15000)
    btn_lancar.click()
    page.wait_for_load_state("domcontentloaded", timeout=20000)
    page.wait_for_selector("tbody#students tr.student-tr", state="attached", timeout=15000)

    alunos = page.evaluate("""() => {
        return Array.from(document.querySelectorAll('tbody#students tr.student-tr')).map(tr => {
            const inp = tr.querySelector('input[name$="[note]"]');
            const sid = tr.querySelector('input[name$="[student_id]"]');
            return {
                id: inp ? inp.id : null,
                student_id: sid ? sid.value : null,
                atual: inp ? inp.value.trim() : '',
                disabled: inp ? inp.disabled : true,
            };
        });
    }""")
    if not alunos:
        return "ERRO", "nenhum aluno encontrado na tabela"

    ativos = [a for a in alunos if not a["disabled"] and a["id"]]
    ja_preenchidos = [a for a in ativos if a["atual"] != ""]
    if ativos and len(ja_preenchidos) == len(ativos) and not sobrescrever:
        return "PULADO", "todas as notas já estão preenchidas (use --sobrescrever)"

    notas_map = {}
    for a in ativos:
        if a["atual"] != "" and not sobrescrever:
            continue
        notas_map[a["id"]] = str(rng.randint(min_nota, max_nota))

    if not notas_map:
        return "PULADO", "nenhum campo elegível para preencher"

    page.evaluate("""(notasMap) => {
        for (const [id, val] of Object.entries(notasMap)) {
            const el = document.getElementById(id);
            if (!el || el.disabled) continue;
            el.value = val;
            el.dispatchEvent(new Event('input', {bubbles: true}));
            el.dispatchEvent(new Event('change', {bubbles: true}));
            el.dispatchEvent(new Event('blur', {bubbles: true}));
        }
    }""", notas_map)

    page.click("input[type=submit][value='Salvar']")
    page.wait_for_load_state("networkidle", timeout=20000)

    erros = page.locator("#flash-messages .alert-danger, .has-error, .help-inline, .error").all_inner_texts()
    erros = [e.strip() for e in erros if e.strip()]
    if erros:
        return "ERRO", " | ".join(erros)[:200]
    return "OK", f"notas lançadas={len(notas_map)} (faixa {min_nota}-{max_nota})"


def cmd_notas(args):
    if args.min_nota < 0 or args.max_nota > 10 or args.min_nota > args.max_nota:
        sys.exit("Faixa de notas inválida: use valores inteiros entre 0 e 10 com --min-nota <= --max-nota.")
    rng = random.Random(args.seed)
    print(f"[NOTAS] 4º período ({fmt(INICIO)} a {fmt(FIM)}) | faixa={args.min_nota} a {args.max_nota} | "
          f"sobrescrever={args.sobrescrever}")
    if not args.execute:
        itens = montar_lista_avaliacoes()
        print(f"DRY-RUN: {len(itens)} avaliações previstas no 4º período. Exemplo de 5 notas sorteadas: "
              f"{[rng.randint(args.min_nota, args.max_nota) for _ in range(5)]}")
        print("Use --execute para abrir as avaliações do 4º período e lançar as notas.")
        return
    if not os.path.exists(STATE):
        sys.exit("Rode primeiro: python diario_4periodo.py login")

    with _import_playwright()() as p:
        b = p.chromium.launch(headless=not args.headed)
        c = b.new_context(storage_state=STATE)
        page = c.new_page()
        page.set_default_timeout(15000)

        avals = listar_avaliacoes_4p_para_notas(page)
        print(f"{len(avals)} avaliações do 4º período encontradas para lançamento de notas.")

        log_path = Path("log_notas_4p.csv")
        novo_log = not log_path.exists()
        with log_path.open("a", newline="", encoding="utf-8") as lf:
            lw = csv.writer(lf, delimiter=";")
            if novo_log:
                lw.writerow(["data", "disciplina", "descricao", "href", "status", "detalhe"])
            feitos, erros_seq = 0, 0
            for item in avals:
                if args.limit and feitos >= args.limit:
                    break
                try:
                    status, det = lancar_notas_via_avaliacao(
                        page, item, args.min_nota, args.max_nota, rng, args.sobrescrever
                    )
                except Exception as e:
                    status, det = "ERRO", str(e)[:200]
                print(f"{status:6s} {item['data_s']} {item['disciplina']:<18} {item['descricao']} -> {det}")
                lw.writerow([item["data_s"], item["disciplina"], item["descricao"], item["href"], status, det])
                lf.flush()
                if status == "OK":
                    feitos += 1
                    erros_seq = 0
                elif status == "ERRO":
                    erros_seq += 1
                    if erros_seq >= 3:
                        print("ABORTANDO: 3 erros consecutivos.")
                        break
                time.sleep(0.6)
        b.close()


# ==============================================================================
# AUTOTESTES OFFLINE
# ==============================================================================
def cmd_test_self(_args):
    plano, avisos = montar_plano_conteudos(FIM)
    assert not avisos, f"Avisos inesperados no plano: {avisos}"
    for r in plano:
        assert INICIO <= r["data"] <= FIM
        assert r["data"] not in NAO_LETIVOS, f"Aula em dia não letivo: {r['data']}"
        disc_id, lista_c, _ = DISCIPLINAS[r["disciplina"]]
        assert r["disc_id"] == disc_id
        assert set(r["conteudos"]).issubset({cid for cid, _ in lista_c})
        assert len(r["atividade"].strip()) > 20

    agenda = gerar_agenda_frequencia(FIM)
    assert len(agenda) == len(plano)

    # Valida 0% de faltas
    faltas_zero = sortear_faltas_por_dia(agenda, 0, random.Random(42))
    assert all(len(v) == 0 for v in faltas_zero.values()), "0% de faltas deveria zerar todas as ausências"

    # Valida 100% de faltas (todos os alunos faltosos ausentes em todos os dias)
    faltas_cem = sortear_faltas_por_dia(agenda, 100, random.Random(42))
    assert all(len(v) == len(ALUNOS_FALTOSOS) for v in faltas_cem.values())

    avals = montar_lista_avaliacoes()
    assert len(avals) == 24
    for it in avals:
        assert it["data"] <= date(2026, 12, 16)
        assert it["data"] in datas_de_aula(it["disciplina"])

    print(f"AUTOTESTES OK: {len(plano)} conteúdos, {len(agenda)} frequências (0% e 100% validados) e "
          f"{len(avals)} avaliações validados (29/10/2026 a 12/01/2027).")


# ==============================================================================
# CLI / MENU INTERATIVO
# ==============================================================================
def _escolher_modo_execucao(titulo_modulo):
    """Submenu padrão para escolher entre DRY-RUN, teste real (--limit 1) ou execução completa."""
    print(f"\n--- {titulo_modulo}: escolha o modo ---")
    print("  1) DRY-RUN (simulação offline — não altera nada no sistema)")
    print("  2) Teste real (--limit 1 com navegador visível)")
    print("  3) Execução completa (lança todos os pendentes)")
    print("  0) Voltar ao menu principal")
    modo = input("Modo [1]: ").strip() or "1"
    if modo == "0":
        return None
    if modo == "1":
        return []
    if modo == "2":
        return ["--execute", "--limit", "1", "--headed"]
    if modo == "3":
        headed_in = input("Acompanhar com navegador visível (--headed)? [S/n]: ").strip().lower()
        flags = ["--execute"]
        if headed_in != "n":
            flags.append("--headed")
        return flags
    print("Opção inválida.")
    return None


def menu_interativo():
    while True:
        print("\n" + "=" * 66)
        print("  AUTOMAÇÃO i-DIÁRIO — 4º PERÍODO (29/10/2026 a 12/01/2027)")
        print("=" * 66)
        print("  [CONFIGURAÇÃO & VALIDAÇÃO]")
        print("  1) Rodar autotestes offline (test-self)")
        print("  2) Fazer login e salvar sessão (estado_login.json)")
        print()
        print("  [MÓDULOS DE LANÇAMENTO] (ordem recomendada)")
        print("  3) Avaliações Numéricas  (DRY-RUN | Teste --limit 1 | Completo)")
        print("  4) Lançamento de Notas   (DRY-RUN | Teste --limit 1 | Completo)")
        print("  5) Registro de Conteúdo  (DRY-RUN | Teste --limit 1 | Completo)")
        print("  6) Frequência            (DRY-RUN | Teste --limit 1 | Completo)")
        print()
        print("  [ATALHO GERAL]")
        print("  7) Rodar DRY-RUN de TODOS os módulos (simulação completa)")
        print("  0) Sair")

        try:
            op = input("\nEscolha uma opção: ").strip()
        except EOFError:
            return

        if op == "0":
            print("Encerrando.")
            return

        if op == "1":
            main(["test-self"])
            continue

        if op == "2":
            main(["login"])
            continue

        if op == "3":
            flags = _escolher_modo_execucao("Avaliações Numéricas")
            if flags is None:
                continue
            peso = input("Peso da avaliação [1]: ").strip() or "1"
            main(["avaliacoes", "--peso", peso] + flags)
            continue

        if op == "4":
            flags = _escolher_modo_execucao("Lançamento de Notas")
            if flags is None:
                continue
            min_in = input("Nota mínima inteira (0 a 10) [7]: ").strip() or "7"
            max_in = input("Nota máxima inteira (0 a 10) [10]: ").strip() or "10"
            seed_in = input("Seed para sorteio reproduzível [Enter = aleatório]: ").strip()
            cmd = ["notas", "--min-nota", min_in, "--max-nota", max_in] + flags
            if seed_in:
                cmd += ["--seed", seed_in]
            if "--execute" in flags:
                sobr = input("Sobrescrever notas já preenchidas? [s/N]: ").strip().lower()
                if sobr == "s":
                    cmd.append("--sobrescrever")
            main(cmd)
            continue

        if op == "5":
            flags = _escolher_modo_execucao("Registro de Conteúdo")
            if flags is None:
                continue
            ate_in = input(f"Data limite (AAAA-MM-DD) [{FIM.isoformat()}]: ").strip() or FIM.isoformat()
            main(["conteudos", "--ate", ate_in] + flags)
            continue

        if op == "6":
            flags = _escolher_modo_execucao("Frequência")
            if flags is None:
                continue
            pct_in = input("Probabilidade de falta em % (0 = nenhum aluno faltou) [0]: ").strip() or "0"
            ate_in = input(f"Data limite (AAAA-MM-DD) [{FIM.isoformat()}]: ").strip() or FIM.isoformat()
            cmd = ["frequencia", "--faltas-pct", pct_in, "--ate", ate_in] + flags
            try:
                if float(pct_in) > 0:
                    seed_in = input("Seed para sorteio reproduzível [Enter = aleatório]: ").strip()
                    if seed_in:
                        cmd += ["--seed", seed_in]
            except ValueError:
                pass
            if "--execute" in flags:
                sobr = input("Sobrescrever frequências já lançadas? [s/N]: ").strip().lower()
                if sobr == "s":
                    cmd.append("--sobrescrever")
            main(cmd)
            continue

        if op == "7":
            print("\n>>> Executando validação offline + DRY-RUN de todos os módulos...\n")
            main(["test-self"])
            print()
            main(["avaliacoes"])
            print()
            main(["notas"])
            print()
            main(["conteudos"])
            print()
            main(["frequencia", "--faltas-pct", "0"])
            continue

        print("Opção inválida. Tente novamente.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Automação unificada do i-Diário (4º Período)")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("login", help="Abre navegador para login e salva estado_login.json")
    sub.add_parser("test-self", help="Executa autotestes offline de integridade")

    p_cont = sub.add_parser("conteudos", help="Registro de Conteúdo")
    p_cont.add_argument("--execute", action="store_true")
    p_cont.add_argument("--headed", action="store_true")
    p_cont.add_argument("--limit", type=int, default=0)
    p_cont.add_argument("--ate", default=FIM.isoformat())

    p_freq = sub.add_parser("frequencia", help="Lançamento de Frequência")
    p_freq.add_argument("--execute", action="store_true")
    p_freq.add_argument("--headed", action="store_true")
    p_freq.add_argument("--limit", type=int, default=0)
    p_freq.add_argument("--ate", default=FIM.isoformat())
    p_freq.add_argument("--faltas-pct", type=float, default=0.0,
                        help="Probabilidade de falta em %% (0 = nenhum aluno faltou; padrão: 0)")
    p_freq.add_argument("--seed", type=int, default=None)
    p_freq.add_argument("--sobrescrever", action="store_true")

    p_aval = sub.add_parser("avaliacoes", help="Criação de Avaliações Numéricas")
    p_aval.add_argument("--execute", action="store_true")
    p_aval.add_argument("--headed", action="store_true")
    p_aval.add_argument("--limit", type=int, default=0)
    p_aval.add_argument("--peso", type=int, default=1)

    p_notas = sub.add_parser("notas", help="Lançamento de Notas no Diário de Avaliações")
    p_notas.add_argument("--execute", action="store_true")
    p_notas.add_argument("--headed", action="store_true")
    p_notas.add_argument("--limit", type=int, default=0)
    p_notas.add_argument("--min-nota", type=int, default=7, help="Nota mínima inteira (padrão: 7)")
    p_notas.add_argument("--max-nota", type=int, default=10, help="Nota máxima inteira (padrão: 10)")
    p_notas.add_argument("--seed", type=int, default=None)
    p_notas.add_argument("--sobrescrever", action="store_true")

    args = ap.parse_args(argv)
    if not args.cmd:
        menu_interativo()
        return

    {
        "login": cmd_login,
        "test-self": cmd_test_self,
        "conteudos": cmd_conteudos,
        "frequencia": cmd_frequencia,
        "avaliacoes": cmd_avaliacoes,
        "notas": cmd_notas,
    }[args.cmd](args)


if __name__ == "__main__":
    main()