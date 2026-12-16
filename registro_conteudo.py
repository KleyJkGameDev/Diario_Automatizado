#!/usr/bin/env python3
"""
Automação do Registro de Conteúdo - 3º período (18/08 a 27/10/2026)

Instalação:
    pip install playwright && playwright install chromium

Uso:
    export DIARIO_URL="https://SEU-DIARIO"            # sem barra no final
    python registro_conteudo.py --login               # abre navegador, você loga e o estado é salvo
    python registro_conteudo.py                       # DRY-RUN: só mostra o plano e gera plano.csv
    python registro_conteudo.py --execute --limit 1 --headed   # teste real com 1 registro
    python registro_conteudo.py --execute             # lança tudo (pula o que já existe)
    python registro_conteudo.py --execute --ate 2026-10-27     # amanhã, para incluir 27/10
"""
import argparse, csv, os, re, sys, time
from datetime import date, timedelta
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

SEL_DISC = "#discipline_content_record_discipline_id"
SEL_DATA = "#discipline_content_record_content_record_attributes_record_date"
SEL_ATIV = "#discipline_content_record_content_record_attributes_daily_activities_record"


def fmt(d): return d.strftime("%d/%m/%Y")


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


def existentes(page):
    achados, n = set(), 1
    while n <= 60:
        page.goto(f"{BASE}/registros-de-conteudos-por-disciplina?filter[by_author]=my_plans&page={n}")
        if "/usuarios/" in page.url:
            raise RuntimeError("Sessão expirada: rode novamente com --login")
        page.wait_for_selector("#resources-tbody", state="attached")
        # só linhas de registro (a "página vazia" pode ter uma linha de aviso sem td.discipline)
        linhas = page.locator("#resources-tbody tr:has(td.discipline)")
        if linhas.count() == 0:
            break
        for i in range(linhas.count()):
            disc = linhas.nth(i).locator("td.discipline").inner_text().strip()
            data = linhas.nth(i).locator("td.record_date").inner_text().strip()
            achados.add((re.sub(r"\s*\(EJAI\)", "", disc), data))
        n += 1
    return achados


def set_select2(page, sel, val):
    page.evaluate("""([sel, val]) => {
        const $ = window.jQuery; const el = $(sel);
        try { el.select2('val', String(val)); } catch (e) { el.val(String(val)); }
        el.trigger('change');
    }""", [sel, val])


def lancar(page, r):
    page.goto(f"{BASE}/registros-de-conteudos-por-disciplina/novo")
    page.wait_for_selector(SEL_DATA)
    set_select2(page, SEL_DISC, r["disc_id"])
    page.click(SEL_DATA)
    page.keyboard.press("Control+A")
    page.keyboard.type(fmt(r["data"]), delay=30)
    page.keyboard.press("Escape")
    page.evaluate("sel => window.jQuery(sel).trigger('change')", SEL_DATA)
    page.locator(SEL_ATIV).click()  # tira o foco do datepicker

    # espera a lista refletir o plano deste componente
    for cid in r["conteudos"]:
        page.wait_for_selector(f"#content_record_{cid}", timeout=12000)

    for cid in r["conteudos"]:
        li = page.locator(f"#content_record_{cid}")
        li.locator("span").click()
        page.wait_for_timeout(150)
        marcado = page.evaluate("id => document.querySelector(`#content_record_${id} input`).checked", cid)
        if not marcado:  # fallback
            page.evaluate("""id => { const i = document.querySelector(`#content_record_${id} input`);
                                      i.checked = true; i.dispatchEvent(new Event('change', {bubbles:true})); }""", cid)
    marcados = page.evaluate("() => [...document.querySelectorAll('#contents-list input:checked')].map(i => +i.value)")
    if sorted(marcados) != sorted(r["conteudos"]):
        raise RuntimeError(f"conteúdos marcados {marcados} != esperados {r['conteudos']}")

    page.fill(SEL_ATIV, r["atividade"])
    page.click("input[type=submit][value=Salvar]")
    page.wait_for_load_state("networkidle")
    erro = page.locator("#flash-messages .alert-danger, .has-error, .help-inline, .error").count()
    if erro or page.url.rstrip("/").endswith("/novo"):
        msg = page.locator("#flash-messages, .has-error, .help-inline").all_inner_texts()
        raise RuntimeError("falha ao salvar: " + " | ".join(m.strip() for m in msg if m.strip()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--login", action="store_true")
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--ate", default=date.today().isoformat(), help="última data a lançar (padrão: hoje)")
    a = ap.parse_args()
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
        ja = existentes(page)
        print(f"{len(ja)} registros já existentes encontrados (serão pulados).")

        novo_log = not os.path.exists("log.csv")
        with open("log.csv", "a", newline="", encoding="utf-8") as lf:
            lw = csv.writer(lf, delimiter=";")
            if novo_log:
                lw.writerow(["data", "disciplina", "status", "detalhe"])
            feitos = 0
            for r in plano:
                chave = (r["disciplina"], fmt(r["data"]))
                if chave in ja:
                    lw.writerow([chave[1], chave[0], "PULADO", "já existe"])
                    continue
                if a.limit and feitos >= a.limit:
                    break
                try:
                    lancar(page, r)
                    lw.writerow([chave[1], chave[0], "OK", ""])
                    print("OK    ", *chave)
                except Exception as e:
                    lw.writerow([chave[1], chave[0], "ERRO", str(e)])
                    print("ERRO  ", *chave, "->", e)
                    page.screenshot(path=f"erro_{r['data']}_{r['disc_id']}.png")
                lf.flush()
                feitos += 1
                time.sleep(1)
        b.close()


if __name__ == "__main__":
    main()
