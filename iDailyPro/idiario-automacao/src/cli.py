"""Interface de linha de comando (CLI) e menu interativo moderno."""
import argparse
import random
import tempfile
from datetime import date
from pathlib import Path

from src.core.calendario import data_limite_segura, datas_de_aula, fmt
from src.core.config_loader import ConfigProjeto, carregar_config, trocar_periodo_no_perfil
from src.core.erros import ErroAplicacao, traduzir_excecao
from src.core.ui import (
    limpar_tela,
    mostrar_splash,
    pausar,
    perguntar,
    print_alerta,
    print_header,
    print_menu,
    print_secao,
    print_status,
    print_tabela,
)
from src.modules.assistente import cmd_configurar
from src.modules.avaliacoes import cmd_avaliacoes, montar_lista_avaliacoes
from src.modules.conteudos import cmd_conteudos, montar_plano_conteudos
from src.modules.frequencia import cmd_frequencia, gerar_agenda_frequencia, sortear_faltas_por_dia
from src.modules.login import cmd_login
from src.modules.notas import cmd_notas
from src.modules.planilha import (
    cmd_import_xlsx,
    cmd_template_diario_xlsx,
    cmd_template_xlsx,
    exportar_modelo_xlsx,
    importar_planilha_xlsx,
)
from src.modules.planos_ensino import cmd_planos_ensino
from src.modules.pre_plano import cmd_pre_plano
from src.modules.relatorios import cmd_relatorios
from src.modules.status import cmd_status
from src.modules.sync import (
    cmd_sync,
    mesclar_perfil,
    mesclar_planos,
    normalizar_nome_disciplina,
    parsear_etapas_select2,
)


def _testar_sync_offline():
    assert normalizar_nome_disciplina("Língua Portuguesa (EJAI)") == "Língua Portuguesa"
    assert normalizar_nome_disciplina("Arte (EJA)") == "Arte"

    etapas = parsear_etapas_select2([
        {"id": "empty", "name": ""},
        {"id": 3661, "name": "1º Período (16/03/2026 a 01/05/2026)"},
        {"id": 3664, "name": "4º Período (28/10/2026 a 12/01/2027)"},
    ])
    assert len(etapas) == 2
    assert etapas[1]["step_id"] == 3664 and etapas[1]["periodo"] == 4
    assert etapas[1]["inicio"] == date(2026, 10, 28) and etapas[1]["fim"] == date(2027, 1, 12)

    perf = mesclar_perfil(
        {"nao_letivos": [{"data": "2026-11-02", "motivo": "Finados"}], "alunos_faltosos_ids": [123]},
        {
            "base_url": "https://exemplo.gov.br",
            "periodo": 4,
            "step_id": 3664,
            "classroom_id": 743,
            "grade_id": 4,
            "test_setting_id": 1,
            "inicio": "2026-10-29",
            "fim": "2027-01-12",
        },
    )
    assert perf["classroom_id"] == 743 and perf["alunos_faltosos_ids"] == [123]
    assert len(perf["nao_letivos"]) == 1

    planos = mesclar_planos(
        {"Matemática": {"disc_id": 14, "fixacao": "custom", "atividades": ["ativ custom"], "conteudos": []}},
        [{"id": 14, "description": "Matemática (EJAI)"}],
        {14: [{"id": 200362, "description": "Frações"}]},
    )
    assert planos["Matemática"]["fixacao"] == "custom"
    assert planos["Matemática"]["conteudos"] == [{"id": 200362, "descricao": "Frações"}]


def _testar_planilha_offline(cfg: ConfigProjeto):
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        xlsx_path = exportar_modelo_xlsx(cfg.config_dir, tmp_dir / "teste.xlsx")
        assert xlsx_path.exists()
        resumo = importar_planilha_xlsx(tmp_dir / "cfg_out", xlsx_path, dry_run=True)
        assert resumo["horario"] >= 1
        assert resumo["avaliacoes"] >= 0
    return True


def cmd_test_self(cfg: ConfigProjeto, _args):
    _testar_sync_offline()
    xlsx_ok = _testar_planilha_offline(cfg)

    plano, avisos = montar_plano_conteudos(cfg, cfg.fim)
    assert not avisos, f"Avisos inesperados no plano: {avisos}"
    for r in plano:
        assert cfg.inicio <= r["data"] <= cfg.fim
        assert r["data"] not in cfg.nao_letivos, f"Aula em dia não letivo: {r['data']}"
        info = cfg.disciplinas[r["disciplina"]]
        assert r["disc_id"] == info["disc_id"]
        ids_disc = {c["id"] for c in info["conteudos"]}
        assert set(r["conteudos"]).issubset(ids_disc)
        assert len(r["atividade"].strip()) > 20

    for wd, aulas_dia in cfg.horario.items():
        for disc_h, nums in aulas_dia:
            assert all(1 <= n <= cfg.max_aulas_turno for n in nums), (
                f'Aula fora do limite do turno (1..{cfg.max_aulas_turno}) em horario.csv: {disc_h} {nums}'
            )

    agenda = gerar_agenda_frequencia(cfg, cfg.fim)
    assert len(agenda) == len(plano), f"Agenda ({len(agenda)}) != Plano ({len(plano)})"

    faltas_zero = sortear_faltas_por_dia(cfg, agenda, 0, random.Random(42))
    assert all(len(v) == 0 for v in faltas_zero.values())

    faltas_cem = sortear_faltas_por_dia(cfg, agenda, 100, random.Random(42))
    assert all(len(v) == len(cfg.alunos_faltosos_ids) for v in faltas_cem.values())

    avals = montar_lista_avaliacoes(cfg)
    for it in avals:
        assert it["data"] in datas_de_aula(
            it["disciplina"], cfg.inicio, cfg.fim, cfg.horario, cfg.nao_letivos
        ), f"Avaliação fora do dia de aula: {it}"

    ate_padrao = data_limite_segura(None, cfg.fim, cfg.limite_data_hoje)
    tag_xlsx = "planilha .xlsx OK" if xlsx_ok else "openpyxl não instalado (opcional)"
    print_status(
        f"AUTOTESTES OK ({cfg.config_dir}): {len(plano)} conteúdos, {len(agenda)} frequências "
        f"(0% e 100% validados), {len(avals)} avaliações, sync e {tag_xlsx} | "
        f"período {fmt(cfg.inicio)} a {fmt(cfg.fim)} | limite automático atual: {fmt(ate_padrao)}.",
        "ok",
    )


def _verificar_periodo_aberto(cfg: ConfigProjeto, args) -> bool:
    """Bloqueia escrita (--execute) em períodos encerrados, salvo se --forcar for informado."""
    if not getattr(args, "execute", False):
        return True
    if cfg.periodo_encerrado() and not getattr(args, "forcar", False):
        fim_l = fmt(cfg.fim_lancamento) if cfg.fim_lancamento else fmt(cfg.fim)
        print_alerta(
            "Período Encerrado — Lançamento Bloqueado",
            f"O {cfg.periodo}º Período encerrou lançamentos em {fim_l}.",
            "Consultas (DRY-RUN, status, relatorios) seguem liberadas. "
            "Use 'periodo' para trocar de etapa, rode 'sync' se o prazo foi reaberto ou passe --forcar.",
            nivel="erro",
        )
        return False
    return True


def cmd_periodo(cfg: ConfigProjeto, args):
    print_secao("Períodos Letivos da Turma")
    if not cfg.etapas:
        print_status(
            "Nenhuma lista de etapas encontrada em perfil.json. Rode 'python main.py sync' para ler o calendário letivo.",
            "aviso",
        )
        return

    hoje = date.today()
    linhas = []
    for et in cfg.etapas:
        per = int(et["periodo"])
        fim_l = et.get("fim_lancamento") or et.get("fim")
        enc = hoje > date.fromisoformat(fim_l) if fim_l else False
        ativo = "[bold cyan]◀ ATIVO[/]" if per == cfg.periodo else ""
        st = "[bold bright_red]✕ ENCERRADO (somente leitura)[/]" if enc else "[bold bright_green]● ABERTO[/]"
        linhas.append([f"{per}º", et.get("step_id", ""), f"{et['inicio']} → {et['fim']}", fim_l, st, ativo])

    print_tabela(
        "",
        [
            ("Período", "cyan", "right"),
            ("step_id", "dim", "right"),
            ("Aulas", "white", "left"),
            ("Lanç. até", "dim", "left"),
            ("Situação", "bold white", "left"),
            ("", "bright_green", "left"),
        ],
        linhas,
    )

    alvo = getattr(args, "numero", None)
    if alvo is None:
        resp = perguntar("Digite o número do período para ativar [Enter = manter atual]")
        if not resp:
            return
        try:
            alvo = int(resp)
        except ValueError:
            print_status("Número inválido.", "aviso")
            return

    novo = trocar_periodo_no_perfil(cfg.config_dir, alvo)
    print_status(
        f"Período ativo alterado para {novo['periodo']}º Período ({novo['inicio']} a {novo['fim']}).",
        "ok",
    )


def cmd_rodar_tudo(cfg: ConfigProjeto, args):
    """Pipeline único: executa avaliacoes -> notas -> conteudos -> frequencia na ordem segura."""
    print_secao(f"Pipeline Completo — {cfg.periodo}º Período")
    ns_base = dict(execute=args.execute, headed=args.headed, limit=args.limit)

    cmd_avaliacoes(cfg, argparse.Namespace(peso=None, **ns_base))
    cmd_notas(
        cfg,
        argparse.Namespace(
            min_nota=args.min_nota,
            max_nota=args.max_nota,
            seed=args.seed,
            sobrescrever=False,
            arquivo_notas=args.arquivo_notas,
            **ns_base,
        ),
    )
    cmd_conteudos(cfg, argparse.Namespace(ate=args.ate, **ns_base))
    cmd_frequencia(
        cfg,
        argparse.Namespace(
            ate=args.ate,
            faltas_pct=args.faltas_pct,
            seed=args.seed,
            sobrescrever=False,
            arquivo_faltas=args.arquivo_faltas,
            **ns_base,
        ),
    )


def _escolher_modo_execucao(titulo_modulo: str, encerrado: bool = False):
    estilo_sec = "bold bright_red" if encerrado else "bold white"
    suf_sec = " [PERÍODO ENCERRADO]" if encerrado else ""
    print_secao(f"{titulo_modulo} — Modo de Execução{suf_sec}", estilo=estilo_sec)
    if encerrado:
        print_alerta(
            "Modo Somente Leitura",
            "Este período está encerrado para lançamentos no i-Diário.",
            "A opção 1 (DRY-RUN) funciona normalmente; opções de envio real serão bloqueadas.",
            nivel="erro",
        )
    det_2 = "[red]Bloqueado (período encerrado)[/]" if encerrado else "Executa apenas 1 registro com navegador visível"
    det_3 = "[red]Bloqueado (período encerrado)[/]" if encerrado else "Lança todos os pendentes automaticamente"
    print_menu([
        ("", "white", [
            ("1", "[bold cyan]DRY-RUN[/]", "Simulação offline — não altera nada no sistema"),
            ("2", "[bold yellow]Teste real (--limit 1)[/]" if not encerrado else "[dim]Teste real (--limit 1)[/]", det_2),
            ("3", "[bold bright_green]Execução completa[/]" if not encerrado else "[dim]Execução completa[/]", det_3),
            ("0", "Voltar", "Retorna ao menu principal"),
        ])
    ])
    modo = perguntar("Modo", "1")
    if modo == "0":
        return None
    if modo == "1":
        return []
    if modo == "2":
        return ["--execute", "--limit", "1", "--headed"]
    if modo == "3":
        headed_in = perguntar("Acompanhar com navegador visível (--headed)? [S/n]", "S").lower()
        flags = ["--execute"]
        if headed_in != "n":
            flags.append("--headed")
        return flags
    print_status("Opção inválida.", "aviso")
    return None


def menu_interativo(config_dir: str, logs_dir: str, sem_splash: bool = False):
    if not sem_splash:
        mostrar_splash()
    prefix = ["--config-dir", config_dir, "--logs-dir", logs_dir]

    while True:
        limpar_tela()
        encerrado = False
        alerta_hdr = None
        try:
            cfg = carregar_config(config_dir, logs_dir)
            ate_padrao = data_limite_segura(None, cfg.fim, cfg.limite_data_hoje)
            sessao_ativa = cfg.state_file.exists()
            encerrado = cfg.periodo_encerrado()
            st_per = "ENCERRADO" if encerrado else "ABERTO"
            cor_per = "bold bright_red" if encerrado else "bold bright_green"
            cor_ses = "bold bright_green" if sessao_ativa else "bold bright_red"
            prazo_l = fmt(cfg.fim_lancamento) if cfg.fim_lancamento else fmt(cfg.fim)
            meta = [
                ("PERÍODO", f"{cfg.periodo}º [{st_per}]", cor_per),
                ("AULAS", f"{fmt(cfg.inicio)} → {fmt(cfg.fim)}", "white"),
                ("LANÇ. ATÉ", prazo_l, "bold bright_red" if encerrado else "cyan"),
                ("SESSÃO", "ATIVA" if sessao_ativa else "SEM LOGIN", cor_ses),
            ]
            sub = (
                f"Turma {cfg.classroom_id}  ·  {len(cfg.disciplinas)} disciplinas  ·  "
                f"{len(cfg.nao_letivos)} dias não letivos  ·  limite hoje: {fmt(ate_padrao)}"
            )
            if encerrado:
                alerta_hdr = (
                    "erro",
                    f"Período encerrado para lançamentos desde {prazo_l} — somente leitura (use P para trocar de período).",
                )
            elif not sessao_ativa:
                alerta_hdr = (
                    "aviso",
                    "Sessão de login não encontrada — execute 1) Login antes de sincronizar ou lançar.",
                )
        except FileNotFoundError:
            ate_padrao = date.today()
            meta = [
                ("CONFIG", f"{config_dir} (não encontrado)", "bold yellow"),
                ("PRÓXIMO PASSO", "1 Login → 2 Sync", "cyan"),
            ]
            sub = "Automação modular para o i-Diário (Portabilis)"
            alerta_hdr = ("aviso", f"Pasta '{config_dir}' ainda não configurada. Comece por 1) Login e 2) Sync.")
        except Exception as e:
            ate_padrao = date.today()
            tit_e, msg_e, _ = traduzir_excecao(e)
            meta = [("CONFIG", f"{config_dir} (ERRO)", "bold bright_red")]
            sub = "Automação modular para o i-Diário (Portabilis)"
            alerta_hdr = ("erro", f"{tit_e}: {msg_e}")

        print_header("iDailyPro_  ·  i-Diário CLI", sub, meta, alerta=alerta_hdr)
        tit_lanc = "LANÇAMENTO [ENCERRADO]" if encerrado else "LANÇAMENTO NO i-DIÁRIO"
        cor_lanc = "bright_red" if encerrado else "bright_green"
        print_menu([
            ("CONFIGURAÇÃO & AUDITORIA", "cyan", [
                ("1", "Login", "Salva sessão autenticada (estado_login.json)"),
                ("2", "Sync (Autodescoberta)", "Lê turma, calendário, eventos, conteúdos, metodologia e alunos"),
                ("3", "Assistente Interativo", "Edita feriados, horários, provas e faltosos"),
                ("4", "Planilhas Excel (.xlsx)", "Horário/Provas ou Notas/Faltas Reais"),
                ("5", "Pré-Plano de Ensino", "Extrai campos de PDF/DOCX/TXT oficial"),
                ("6", "Painel de Auditoria", "Confere progresso (%) e pendências (offline ou --online)"),
            ]),
            (tit_lanc, cor_lanc, [
                ("7", "Planos de Ensino", "Envia pré-planos JSON para o i-Diário"),
                ("8", "Avaliações Numéricas", "DRY-RUN  ·  Teste --limit 1  ·  Completo"),
                ("9", "Lançamento de Notas", "Sorteio ou Planilha Real (.xlsx)"),
                ("10", "Registro de Conteúdo", "DRY-RUN  ·  Teste --limit 1  ·  Completo"),
                ("11", "Frequência", "0% a 100% ou Planilha Real (.xlsx)"),
            ]),
            ("RELATÓRIOS, PIPELINE & TESTES", "dim", [
                ("12", "Relatórios PDF", "Baixa PDFs de Frequência e Planos de Ensino"),
                ("13", "Rodar Tudo (Pipeline)", "Executa 8 → 9 → 10 → 11 em sequência"),
                ("14", "Autotestes Offline", "Valida config, calendário, sync e .xlsx"),
                ("P", "Trocar Período", "Alterna entre 1º, 2º, 3º e 4º período (ABERTO/ENCERRADO)"),
                ("0", "Sair", "Encerra o CLI"),
            ]),
        ])

        try:
            op = perguntar("Comando")
        except (EOFError, KeyboardInterrupt):
            print_status("\nEncerrando.", "dim")
            return

        try:
            if op == "0":
                print_status("Encerrando.", "dim")
                return
            if op == "1":
                main(prefix + ["login"])
                pausar()
                continue
            if op == "2":
                dry = perguntar("Rodar sync em modo simulação (--dry-run)? [s/N]", "N").lower()
                cmd = prefix + ["sync", "--headed"]
                if dry == "s":
                    cmd.append("--dry-run")
                main(cmd)
                pausar()
                continue
            if op == "3":
                main(prefix + ["configurar"])
                continue
            if op == "4":
                print_secao("Planilhas Excel (.xlsx)")
                print_menu([
                    ("", "white", [
                        ("1", "Exportar modelo de Configuração", "Horario, Avaliacoes e Feriados_Recessos"),
                        ("2", "Importar planilha de Configuração", "Atualiza horario.csv, avaliacoes.csv e perfil.json"),
                        ("3", "Exportar planilha de Notas e Faltas Reais", "Alunos x Avaliações e Alunos x Datas"),
                        ("0", "Voltar", ""),
                    ])
                ])
                sub_op = perguntar("Escolha", "0")
                if sub_op == "1":
                    saida = perguntar("Caminho de saída", f"{config_dir}/modelo_turma.xlsx")
                    main(prefix + ["template-xlsx", "--saida", saida])
                    pausar()
                elif sub_op == "2":
                    arq = perguntar("Caminho da planilha .xlsx", f"{config_dir}/modelo_turma.xlsx")
                    dry = perguntar("Simular sem gravar (--dry-run)? [s/N]", "N").lower()
                    cmd = prefix + ["import-xlsx", arq]
                    if dry == "s":
                        cmd.append("--dry-run")
                    main(cmd)
                    pausar()
                elif sub_op == "3":
                    saida = perguntar("Caminho de saída", f"{config_dir}/notas_e_faltas.xlsx")
                    main(prefix + ["template-diario-xlsx", "--saida", saida])
                    pausar()
                continue
            if op == "5":
                arq = perguntar("Caminho do documento oficial (.pdf, .docx, .txt, .md)")
                disc = perguntar("Nome da disciplina [Enter = nome do arquivo]")
                cmd = prefix + ["pre-plano", arq]
                if disc:
                    cmd += ["--disciplina", disc]
                main(cmd)
                pausar()
                continue
            if op == "6":
                on = perguntar("Consultar ao vivo no i-Diário (--online)? [s/N]", "N").lower()
                cmd = prefix + ["status"]
                if on == "s":
                    cmd.append("--online")
                main(cmd)
                pausar()
                continue
            if op == "7":
                flags = _escolher_modo_execucao("Planos de Ensino", encerrado=encerrado)
                if flags is None:
                    continue
                orig = perguntar("Pasta ou arquivo JSON de pré-plano", f"{config_dir}/pre_planos")
                main(prefix + ["planos-ensino", "--origem", orig] + flags)
                pausar()
                continue
            if op == "8":
                flags = _escolher_modo_execucao("Avaliações Numéricas", encerrado=encerrado)
                if flags is None:
                    continue
                peso_in = perguntar("Sobrescrever peso de todas? [Enter = usar avaliacoes.csv]")
                cmd = prefix + ["avaliacoes"] + flags
                if peso_in:
                    cmd += ["--peso", peso_in]
                main(cmd)
                pausar()
                continue
            if op == "9":
                flags = _escolher_modo_execucao("Lançamento de Notas", encerrado=encerrado)
                if flags is None:
                    continue
                arq_n = perguntar("Planilha de notas reais (.xlsx) [Enter = sorteio por faixa]")
                cmd = prefix + ["notas"] + flags
                if arq_n:
                    cmd += ["--arquivo-notas", arq_n]
                else:
                    min_in = perguntar("Nota mínima inteira (0 a 10)", "7")
                    max_in = perguntar("Nota máxima inteira (0 a 10)", "10")
                    seed_in = perguntar("Seed para sorteio reproduzível [Enter = aleatório]")
                    cmd += ["--min-nota", min_in, "--max-nota", max_in]
                    if seed_in:
                        cmd += ["--seed", seed_in]
                if "--execute" in flags:
                    sobr = perguntar("Sobrescrever notas já preenchidas? [s/N]", "N").lower()
                    if sobr == "s":
                        cmd.append("--sobrescrever")
                main(cmd)
                pausar()
                continue
            if op == "10":
                flags = _escolher_modo_execucao("Registro de Conteúdo", encerrado=encerrado)
                if flags is None:
                    continue
                ate_in = perguntar("Data limite (AAAA-MM-DD ou DD/MM/AAAA)", ate_padrao.isoformat())
                main(prefix + ["conteudos", "--ate", ate_in] + flags)
                pausar()
                continue
            if op == "11":
                flags = _escolher_modo_execucao("Frequência", encerrado=encerrado)
                if flags is None:
                    continue
                arq_f = perguntar("Planilha de faltas reais (.xlsx) [Enter = usar % de falta]")
                ate_in = perguntar("Data limite (AAAA-MM-DD ou DD/MM/AAAA)", ate_padrao.isoformat())
                cmd = prefix + ["frequencia", "--ate", ate_in] + flags
                if arq_f:
                    cmd += ["--arquivo-faltas", arq_f]
                else:
                    pct_in = perguntar("Probabilidade de falta em % (0 = nenhum aluno faltou)", "0")
                    cmd += ["--faltas-pct", pct_in]
                    try:
                        if float(pct_in) > 0:
                            seed_in = perguntar("Seed para sorteio reproduzível [Enter = aleatório]")
                            if seed_in:
                                cmd += ["--seed", seed_in]
                    except ValueError:
                        pass
                if "--execute" in flags:
                    sobr = perguntar("Sobrescrever frequências já lançadas? [s/N]", "N").lower()
                    if sobr == "s":
                        cmd.append("--sobrescrever")
                main(cmd)
                pausar()
                continue
            if op == "12":
                flags = _escolher_modo_execucao("Relatórios PDF")
                if flags is None:
                    continue
                tipo_r = perguntar("Tipo (todos, planos, frequencia)", "todos")
                ate_in = perguntar("Data limite para frequência (AAAA-MM-DD ou DD/MM/AAAA)", ate_padrao.isoformat())
                main(prefix + ["relatorios", "--tipo", tipo_r, "--ate", ate_in] + [f for f in flags if f != "--limit" and f != "1"])
                pausar()
                continue
            if op == "13":
                flags = _escolher_modo_execucao("Pipeline Completo (Avaliações → Notas → Conteúdos → Frequência)", encerrado=encerrado)
                if flags is None:
                    continue
                pct_in = perguntar("Probabilidade de falta em %", "0")
                main(prefix + ["rodar-tudo", "--faltas-pct", pct_in] + flags)
                pausar()
                continue
            if op == "14":
                main(prefix + ["test-self"])
                pausar()
                continue
            if op.lower() == "p":
                main(prefix + ["periodo"])
                pausar()
                continue

            print_status("Opção inválida.", "aviso")
            pausar()
        except KeyboardInterrupt:
            print_status("\nOperação cancelada (Ctrl+C). Voltando ao menu.", "aviso")
            pausar()
        except SystemExit as e:
            if e.code not in (0, None):
                print_alerta(
                    "Parâmetro Inválido",
                    "Os valores informados não puderam ser interpretados.",
                    "Verifique se digitou números/datas no formato correto e tente novamente.",
                    nivel="erro",
                )
            pausar()
        except Exception as e:
            tit, msg, dica = traduzir_excecao(e)
            print_alerta(tit, msg, dica, nivel="erro")
            pausar()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Automação modular do i-Diário (Portabilis)")
    ap.add_argument("--config-dir", default="config", help="Pasta de configuração")
    ap.add_argument("--logs-dir", default="logs", help="Pasta de logs CSV e screenshots")
    ap.add_argument("--no-splash", action="store_true", help="Pula a tela de abertura com logo")
    sub = ap.add_subparsers(dest="cmd")

    p_login = sub.add_parser("login", help="Abre navegador para login e salva estado_login.json")
    p_login.add_argument("--url", default=None)

    p_sync = sub.add_parser("sync", help="Autodescoberta de turmas, períodos, conteúdos e alunos")
    p_sync.add_argument("--url", default=None)
    p_sync.add_argument("--classroom-id", type=int, default=None)
    p_sync.add_argument("--periodo", type=int, default=None)
    p_sync.add_argument("--headed", action="store_true")
    p_sync.add_argument("--dry-run", action="store_true")

    sub.add_parser("configurar", help="Assistente interativo de configuração")

    p_tx = sub.add_parser("template-xlsx", help="Exporta planilha modelo .xlsx de configuração")
    p_tx.add_argument("--saida", default=None)

    p_ix = sub.add_parser("import-xlsx", help="Importa planilha .xlsx de configuração")
    p_ix.add_argument("arquivo")
    p_ix.add_argument("--dry-run", action="store_true")

    p_td = sub.add_parser("template-diario-xlsx", help="Exporta planilha .xlsx de Notas e Faltas Reais")
    p_td.add_argument("--saida", default=None)

    p_pe = sub.add_parser("planos-ensino", help="Cadastra Planos de Ensino no i-Diário a partir de pré-planos JSON")
    p_pe.add_argument("--origem", default=None, help="Arquivo JSON ou pasta (padrão: config/pre_planos)")
    p_pe.add_argument("--execute", action="store_true")
    p_pe.add_argument("--forcar", action="store_true", help="Ignora trava de período encerrado")
    p_pe.add_argument("--headed", action="store_true")
    p_pe.add_argument("--limit", type=int, default=0)
    p_pe.add_argument("--sobrescrever", action="store_true")

    p_rel = sub.add_parser("relatorios", help="Baixa PDFs de Planos de Ensino e Registro de Frequência")
    p_rel.add_argument("--tipo", choices=["todos", "planos", "frequencia"], default="todos")
    p_rel.add_argument("--ate", default=None)
    p_rel.add_argument("--saida", default=None)
    p_rel.add_argument("--execute", action="store_true")
    p_rel.add_argument("--headed", action="store_true")

    p_pp = sub.add_parser("pre-plano", help="Extrai pré-plano de ensino de PDF/DOCX/TXT/MD")
    p_pp.add_argument("arquivo")
    p_pp.add_argument("--disciplina", default="")
    p_pp.add_argument("--periodo", type=int, default=4)
    p_pp.add_argument("--saida", default=None)
    p_pp.add_argument("--dry-run", action="store_true")

    p_per = sub.add_parser("periodo", help="Lista e alterna o período letivo ativo (1 a 4)")
    p_per.add_argument("numero", nargs="?", type=int, default=None, help="Número do período (1 a 4)")

    p_st = sub.add_parser("status", help="Painel de auditoria de pendências")
    p_st.add_argument("--online", action="store_true")
    p_st.add_argument("--headed", action="store_true")
    p_st.add_argument("--ate", default=None)

    p_all = sub.add_parser("rodar-tudo", help="Executa pipeline completo (avaliacoes -> notas -> conteudos -> frequencia)")
    p_all.add_argument("--execute", action="store_true")
    p_all.add_argument("--forcar", action="store_true", help="Ignora trava de período encerrado")
    p_all.add_argument("--headed", action="store_true")
    p_all.add_argument("--limit", type=int, default=0)
    p_all.add_argument("--ate", default=None)
    p_all.add_argument("--min-nota", type=int, default=7)
    p_all.add_argument("--max-nota", type=int, default=10)
    p_all.add_argument("--faltas-pct", type=float, default=0.0)
    p_all.add_argument("--seed", type=int, default=None)
    p_all.add_argument("--arquivo-notas", default=None)
    p_all.add_argument("--arquivo-faltas", default=None)

    sub.add_parser("test-self", help="Executa autotestes offline")

    p_cont = sub.add_parser("conteudos", help="Registro de Conteúdo")
    p_cont.add_argument("--execute", action="store_true")
    p_cont.add_argument("--forcar", action="store_true", help="Ignora trava de período encerrado")
    p_cont.add_argument("--headed", action="store_true")
    p_cont.add_argument("--limit", type=int, default=0)
    p_cont.add_argument("--ate", default=None)

    p_freq = sub.add_parser("frequencia", help="Lançamento de Frequência")
    p_freq.add_argument("--execute", action="store_true")
    p_freq.add_argument("--forcar", action="store_true", help="Ignora trava de período encerrado")
    p_freq.add_argument("--headed", action="store_true")
    p_freq.add_argument("--limit", type=int, default=0)
    p_freq.add_argument("--ate", default=None)
    p_freq.add_argument("--faltas-pct", type=float, default=0.0)
    p_freq.add_argument("--seed", type=int, default=None)
    p_freq.add_argument("--sobrescrever", action="store_true")
    p_freq.add_argument("--arquivo-faltas", default=None, help="Planilha .xlsx com aba Faltas_Reais")

    p_aval = sub.add_parser("avaliacoes", help="Criação de Avaliações Numéricas")
    p_aval.add_argument("--execute", action="store_true")
    p_aval.add_argument("--forcar", action="store_true", help="Ignora trava de período encerrado")
    p_aval.add_argument("--headed", action="store_true")
    p_aval.add_argument("--limit", type=int, default=0)
    p_aval.add_argument("--peso", type=int, default=None)

    p_notas = sub.add_parser("notas", help="Lançamento de Notas")
    p_notas.add_argument("--execute", action="store_true")
    p_notas.add_argument("--forcar", action="store_true", help="Ignora trava de período encerrado")
    p_notas.add_argument("--headed", action="store_true")
    p_notas.add_argument("--limit", type=int, default=0)
    p_notas.add_argument("--min-nota", type=int, default=7)
    p_notas.add_argument("--max-nota", type=int, default=10)
    p_notas.add_argument("--seed", type=int, default=None)
    p_notas.add_argument("--sobrescrever", action="store_true")
    p_notas.add_argument("--arquivo-notas", default=None, help="Planilha .xlsx com aba Notas_Reais")

    args = ap.parse_args(argv)
    if not args.cmd:
        menu_interativo(args.config_dir, args.logs_dir, sem_splash=args.no_splash)
        return

    if args.cmd == "login":
        cmd_login(args.config_dir, args)
        return
    if args.cmd == "sync":
        cmd_sync(args.config_dir, args)
        return
    if args.cmd == "configurar":
        cmd_configurar(args.config_dir, args)
        return
    if args.cmd == "template-xlsx":
        cmd_template_xlsx(args.config_dir, args)
        return
    if args.cmd == "import-xlsx":
        cmd_import_xlsx(args.config_dir, args)
        return
    if args.cmd == "pre-plano":
        cmd_pre_plano(args.config_dir, args)
        return

    cfg = carregar_config(args.config_dir, args.logs_dir)
    if args.cmd in ("planos-ensino", "rodar-tudo", "conteudos", "frequencia", "avaliacoes", "notas"):
        if not _verificar_periodo_aberto(cfg, args):
            return

    {
        "test-self": cmd_test_self,
        "periodo": cmd_periodo,
        "planos-ensino": cmd_planos_ensino,
        "relatorios": cmd_relatorios,
        "status": cmd_status,
        "rodar-tudo": cmd_rodar_tudo,
        "template-diario-xlsx": cmd_template_diario_xlsx,
        "conteudos": cmd_conteudos,
        "frequencia": cmd_frequencia,
        "avaliacoes": cmd_avaliacoes,
        "notas": cmd_notas,
    }[args.cmd](cfg, args)
