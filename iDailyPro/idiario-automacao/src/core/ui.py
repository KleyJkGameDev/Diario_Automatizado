"""Design system minimalista (CLI/TUI) com semântica de cores para todas as telas do i-Diário CLI."""
import os
import re
import sys
import time

try:
    from rich import box
    from rich.console import Console
    from rich.align import Align
    from rich.live import Live
    from rich.markup import escape as rich_escape
    from rich.panel import Panel
    from rich.progress import (
        BarColumn,
        MofNCompleteColumn,
        Progress,
        SpinnerColumn,
        TextColumn,
        TimeElapsedColumn,
        TimeRemainingColumn,
    )
    from rich.prompt import Prompt
    from rich.rule import Rule
    from rich.table import Table
    from rich.text import Text
    HAS_RICH = True
    console = Console()
except ImportError:
    HAS_RICH = False
    console = None


def _strip_markup(texto: str) -> str:
    return re.sub(r"\[/?[a-zA-Z0-9_ #]+\]", "", str(texto or ""))


def limpar_tela():
    if os.name == "nt":
        os.system("cls")
    elif HAS_RICH:
        console.clear()
    else:
        print("\033[2J\033[H", end="", flush=True)


def espaco(n: int = 1):
    for _ in range(n):
        if HAS_RICH:
            console.print()
        else:
            print()


_MINI_LOGO = [
    "   ▄▄▀▀▀▀▄▄   ",
    " ▀▀▄▄▀▀▀▀▄▄▀▀ ",
    " ▓█  [││]  █  ",
    " ▓█   >_  ▄▀▄ ",
    " ▓█▄▄▄▄▄▄ ▀▄▀ ",
]


def _render_mini_logo() -> "Text":
    """Renderiza a mini logo do iDailyPro_ (5 linhas) com gradiente verde → ciano."""
    cores = ["#22c55e", "#10b981", "#14b8a6", "#06b6d4", "#22d3ee"]
    t = Text()
    for l_idx, ln in enumerate(_MINI_LOGO):
        if l_idx > 0:
            t.append("\n")
        n = max(1, len(ln))
        for idx, ch in enumerate(ln):
            if ch == " ":
                t.append(" ")
            else:
                c_idx = min(len(cores) - 1, int((idx / n) * len(cores)))
                t.append(ch, style=f"bold {cores[c_idx]}")
    return t


def print_header(titulo: str, subtitulo: str = "", meta: list = None, alerta: tuple = None):
    """
    Cabeçalho limpo estilo AGY CLI: mini logo à esquerda + informações alinhadas à direita + linha divisória.
    meta: lista de (chave, valor) ou (chave, valor, estilo_rich)
    alerta: opcional (nivel, mensagem) onde nivel in ('erro', 'aviso', 'info')
    """
    if not HAS_RICH:
        print("\n" + "─" * 74)
        print(f"  ◆ {titulo}")
        if subtitulo:
            print(f"    {subtitulo}")
        if meta:
            print("    " + "  ·  ".join(f"{m[0]}: {_strip_markup(m[1])}" for m in meta))
        if alerta:
            print(f"    [!] {_strip_markup(alerta[1])}")
        print("─" * 74)
        return

    info = Text()
    # Estiliza 'iDailyPro_' com as cores oficiais se estiver no título
    if "iDailyPro_" in titulo:
        antes, depois = titulo.split("iDailyPro_", 1)
        if antes:
            info.append(antes, style="bold white")
        info.append("i", style="bold #22c55e")
        info.append("Daily", style="bold white")
        info.append("Pro_", style="bold #22d3ee")
        if depois:
            info.append(depois, style="dim")
    else:
        info.append(titulo, style="bold #22d3ee")

    if subtitulo:
        info.append(f"\n{subtitulo}", style="dim")

    if meta:
        info.append("\n")
        for idx, item in enumerate(meta):
            if idx > 0:
                info.append("   ·   ", style="dim")
            k = item[0]
            v = str(item[1])
            estilo = item[2] if len(item) >= 3 and item[2] else None
            if not estilo:
                v_up = v.upper()
                if any(w in v_up for w in ("ENCERRADO", "SEM LOGIN", "ERRO", "BLOQUEADO")):
                    estilo = "bold bright_red"
                elif any(w in v_up for w in ("ABERTO", "ATIVA", "OK")):
                    estilo = "bold bright_green"
                elif any(w in v_up for w in ("NÃO ENCONTRADO", "PENDENTE", "AVISO")):
                    estilo = "bold yellow"
                else:
                    estilo = "bold cyan" if k in ("PERÍODO", "LIMITE") else "white"
            info.append(f"{k} ", style="dim")
            info.append(v, style=estilo)

    cor_regua = "grey30"
    if alerta:
        a_nivel, a_msg = alerta
        if a_nivel == "erro":
            cor_regua = "red"
            info.append(f"\n✕ {a_msg}", style="bold bright_red")
        elif a_nivel == "aviso":
            cor_regua = "yellow"
            info.append(f"\n! {a_msg}", style="bold yellow")
        else:
            info.append(f"\n◆ {a_msg}", style="cyan")

    grid = Table.grid(padding=(0, 2))
    grid.add_column(justify="left", vertical="middle", no_wrap=True)
    grid.add_column(justify="left", vertical="middle")
    grid.add_row(_render_mini_logo(), info)

    console.print()
    console.print(grid)
    console.print(Rule(style=cor_regua))


def print_alerta(titulo: str, mensagem: str, detalhe: str = "", nivel: str = "erro"):
    """Card de destaque para erros, bloqueios (ex.: período encerrado) ou avisos importantes."""
    mapa = {
        "erro": ("✕", "bold bright_red", "red"),
        "aviso": ("!", "bold yellow", "yellow"),
        "ok": ("✓", "bold bright_green", "green"),
        "info": ("◆", "bold cyan", "cyan"),
    }
    icone, cor_txt, cor_borda = mapa.get(nivel, mapa["info"])
    if not HAS_RICH:
        print(f"\n[{icone} {titulo}] {mensagem}")
        if detalhe:
            print(f"  {detalhe}")
        return

    t = Text()
    t.append(f"{icone} ", style=cor_txt)
    t.append(mensagem, style=cor_txt if nivel == "erro" else "white")
    if detalhe:
        t.append(f"\n  {detalhe}", style="dim")
    console.print()
    console.print(
        Panel(
            t,
            title=f"[{cor_txt}]{titulo}[/]",
            title_align="left",
            box=box.ROUNDED,
            border_style=cor_borda,
            padding=(0, 2),
        )
    )


def print_secao(titulo: str, estilo: str = "bold white"):
    if not HAS_RICH:
        print(f"\n── {_strip_markup(titulo)} ──")
        return
    console.print()
    console.print(Rule(f"[{estilo}]{titulo}[/]", align="left", style="grey27"))


def print_menu(grupos: list):
    """
    grupos: [(titulo_grupo, cor, [(cmd, acao, detalhe), ...]), ...]
    Suporta markup Rich em acao e detalhe.
    """
    if not HAS_RICH:
        for g_titulo, _, itens in grupos:
            if g_titulo:
                print(f"\n  {_strip_markup(g_titulo)}")
            for cmd, acao, det in itens:
                print(f"   {cmd:>2}) {_strip_markup(acao):<28} {_strip_markup(det)}")
        return

    tbl = Table(box=None, show_header=False, expand=True, padding=(0, 1))
    tbl.add_column("cmd", style="bold cyan", width=4, justify="right")
    tbl.add_column("acao", style="white", width=32, no_wrap=True)
    tbl.add_column("det", style="dim")

    for g_idx, (g_titulo, cor, itens) in enumerate(grupos):
        if g_idx > 0:
            tbl.add_row("", "", "")
        if g_titulo:
            tbl.add_row("", f"[bold {cor}]{g_titulo}[/]", "")
        for cmd, acao, det in itens:
            if "[" in str(acao):
                acao_fmt = str(acao)
            else:
                estilo_acao = "dim" if str(cmd) == "0" else "bold white"
                acao_fmt = f"[{estilo_acao}]{acao}[/]"
            tbl.add_row(str(cmd), acao_fmt, str(det))

    console.print(tbl)


def print_tabela(titulo: str, colunas: list, linhas: list, caption: str = ""):
    """
    colunas: [(nome, style, justify), ...]
    linhas: [[val1, val2, ...], ...]
    """
    if not HAS_RICH:
        if titulo:
            print(f"\n{_strip_markup(titulo)}")
        print("  " + " | ".join(c[0] for c in colunas))
        for row in linhas:
            print("  " + " | ".join(_strip_markup(x) for x in row))
        if caption:
            print(f"  ({_strip_markup(caption)})")
        return

    tbl = Table(
        title=f"[bold white]{titulo}[/]" if titulo else None,
        title_justify="left",
        caption=f"[dim]{caption}[/]" if caption else None,
        caption_justify="left",
        box=box.SIMPLE_HEAD,
        header_style="bold dim",
        border_style="grey27",
        expand=True,
        padding=(0, 1),
    )
    for nome, estilo, just in colunas:
        tbl.add_column(nome, style=estilo, justify=just)
    for row in linhas:
        tbl.add_row(*[str(x) for x in row])
    console.print(tbl)


def log_item(status: str, primario: str, secundario: str = "", detalhe: str = ""):
    """Linha de log padronizada para execuções reais (OK, PULADO, ERRO, PARADO, INFO)."""
    st = (status or "INFO").upper()
    mapa = {
        "OK": ("✓", "bright_green"),
        "PULADO": ("↷", "yellow"),
        "PULADO_NAO_LETIVO": ("↷", "yellow"),
        "PARADO_DATA_FUTURA": ("■", "magenta"),
        "ERRO": ("✕", "bright_red"),
        "AVISO": ("!", "yellow"),
        "INFO": ("•", "cyan"),
    }
    icone, cor = mapa.get(st, ("•", "white"))
    if not HAS_RICH:
        partes = [f"{icone} {st:<6}", primario]
        if secundario:
            partes.append(secundario)
        if detalhe:
            partes.append(f"→ {detalhe}")
        print("  " + "  ".join(partes))
        return

    t = Text("  ")
    t.append(f"{icone} ", style=f"bold {cor}")
    t.append(f"{primario}", style="bold bright_red" if st == "ERRO" else "bold white")
    if secundario:
        t.append(f"  {secundario}", style="cyan")
    if detalhe:
        t.append(f"  ·  {detalhe}", style="bright_red" if st == "ERRO" else "dim")
    console.print(t)


def print_resumo(titulo: str, itens: list, nota_rodape: str = "", nivel: str = None):
    """Card compacto de resumo com cor de borda e valores adaptados ao resultado."""
    if not HAS_RICH:
        print(f"\n── {titulo} ──")
        print("  " + "  |  ".join(f"{k}: {_strip_markup(v)}" for k, v in itens))
        if nota_rodape:
            print(f"  {_strip_markup(nota_rodape)}")
        return

    # Infere nível visual se não informado explicitamente
    if nivel is None:
        nivel = "info"
        for k, v in itens:
            ku = k.upper()
            try:
                num = int(v)
            except (TypeError, ValueError):
                num = None
            if "ERRO" in ku and num and num > 0:
                nivel = "erro"
                break
            if "PEND" in ku and num and num > 0:
                nivel = "aviso"
            elif ku == "OK" and num and num > 0 and nivel == "info":
                nivel = "ok"

    bordas = {"erro": "red", "aviso": "yellow", "ok": "green", "info": "grey30"}
    cores_titulo = {"erro": "bold bright_red", "aviso": "bold yellow", "ok": "bold bright_green", "info": "bold cyan"}

    t = Text()
    for idx, (k, v) in enumerate(itens):
        if idx > 0:
            t.append("    ")
        t.append(f"{k}: ", style="dim")
        ku = k.upper()
        try:
            num = int(v)
        except (TypeError, ValueError):
            num = None

        if "ERRO" in ku:
            cor_v = "bold bright_red" if (num is None or num > 0) else "dim"
        elif "PEND" in ku or "PULAD" in ku:
            cor_v = "bold yellow" if (num is None or num > 0) else "dim"
        elif ku == "OK":
            cor_v = "bold bright_green" if (num is None or num > 0) else "dim"
        else:
            cor_v = "bold white"
        t.append(str(v), style=cor_v)
    if nota_rodape:
        t.append(f"\n{nota_rodape}", style="dim")

    console.print()
    console.print(
        Panel(
            t,
            title=f"[{cores_titulo.get(nivel, 'bold cyan')}]{titulo}[/]",
            title_align="left",
            box=box.ROUNDED,
            border_style=bordas.get(nivel, "grey30"),
            padding=(0, 2),
        )
    )


def print_status(msg: str, nivel: str = "info"):
    if not HAS_RICH:
        print(_strip_markup(msg))
        return
    estilos = {
        "ok": "bold bright_green",
        "erro": "bold bright_red",
        "aviso": "bold yellow",
        "info": "cyan",
        "dim": "dim",
    }
    prefixos = {"ok": "✓ ", "erro": "✕ ", "aviso": "! ", "info": "◆ ", "dim": ""}
    console.print(f"{prefixos.get(nivel, '')}{msg}", style=estilos.get(nivel, "white"))


def perguntar(texto: str, padrao: str = "") -> str:
    if not HAS_RICH:
        suf = f" [{padrao}]" if padrao else ""
        return input(f"› {texto}{suf}: ").strip() or padrao
    texto_seguro = rich_escape(str(texto))
    if padrao:
        return Prompt.ask(f"[bold cyan]›[/] [white]{texto_seguro}[/]", default=padrao).strip()
    return Prompt.ask(f"[bold cyan]›[/] [white]{texto_seguro}[/]").strip()


def pausar():
    try:
        if HAS_RICH:
            console.print()
            Prompt.ask("[dim]Pressione Enter para voltar ao menu[/]", default="", show_default=False)
        else:
            input("\nPressione Enter para voltar ao menu...")
    except (EOFError, KeyboardInterrupt):
        pass


class _DummyProgress:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def add_task(self, description, total=0):
        return 0

    def update(self, task_id, advance=1, description=None):
        pass


def criar_progresso():
    """Barra de progresso moderna com ETA usando Rich (ou no-op se Rich não estiver instalado)."""
    if not HAS_RICH:
        return _DummyProgress()
    return Progress(
        SpinnerColumn(style="cyan"),
        TextColumn("[bold white]{task.description}"),
        BarColumn(bar_width=28, complete_style="bright_cyan", finished_style="bright_green"),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        TextColumn("[dim]ETA[/]"),
        TimeRemainingColumn(),
        console=console,
        transient=True,
    )


class _DummySpinner:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def update(self, status):
        pass


def criar_spinner(texto: str):
    """Spinner limpo de uma linha para operações de rede sem total fixo (ex.: paginação)."""
    if not HAS_RICH:
        print(f"  … {texto}")
        return _DummySpinner()
    return console.status(f"[cyan]{texto}[/]", spinner="dots")


_LOGO_LINHAS = [
    "          ▄▄▀▀▀▀▄▄          ",
    "      ▄▄▀▀   ▄▄   ▀▀▄▄      ",
    "    ▀▀▄▄    ▀▀▀▀    ▄▄▀▀    ",
    "       █▀▄▄▄▄▄▄▄▄▄▄▀█  █    ",
    "  ▓▓   █            █  ▒    ",
    "  ▓▓   █  [││││]    █       ",
    "  ▓▓   █  │ >_     ▄▀▄      ",
    "  ▓▓   █  [⚙]    ▀█   █▀    ",
    "  ▓▓   █          ▀▄ ▄▀     ",
    "  ▓▓▄▄▄▀▀▀▀▀▀▀▀▀▀▀▀▀ ▀▀     ",
]

_WORDMARK_LINHAS = [
    "  █  ███▄          █  █        ███▄               ",
    "     █  ▀█  ▄▄▄   ██  █  █  █  █  █  █▄▄  ▄▄▄     ",
    "  █  █   █ █  █    █  █  █  █  ███▀  █▀  █   █    ",
    "  █  ███▀  ▀███▄  ██  █  ▀███  █     █   ▀▄▄▄▀  ▄▄",
    "                           ▄█                     ",
]


def _gradiente_linha(linha: str) -> "Text":
    """Aplica gradiente horizontal verde (#22c55e) -> ciano (#06b6d4) na arte do ícone."""
    cores = ["#22c55e", "#10b981", "#14b8a6", "#06b6d4", "#22d3ee"]
    t = Text()
    n = max(1, len(linha))
    for idx, ch in enumerate(linha):
        if ch == " ":
            t.append(" ")
        else:
            c_idx = min(len(cores) - 1, int((idx / n) * len(cores)))
            t.append(ch, style=f"bold {cores[c_idx]}")
    return t


def _colorir_wordmark(linha: str) -> "Text":
    """Colorização fiel ao logo: 'i' verde, 'Daily' branco, 'Pro_' ciano."""
    t = Text()
    for idx, ch in enumerate(linha):
        if ch == " ":
            t.append(" ")
        elif idx < 4:
            t.append(ch, style="bold #22c55e")
        elif idx < 30:
            t.append(ch, style="bold white")
        else:
            t.append(ch, style="bold #22d3ee")
    return t


def _montar_card_splash(etapa_txt: str, progresso_pct: int) -> "Panel":
    corpo = Text()
    corpo.append("$ ", style="bold #22c55e")
    corpo.append("./iDailyPro", style="bold white")
    corpo.append("   teacher@i-diario:~$\n\n", style="dim")

    for ln in _LOGO_LINHAS:
        corpo.append("          ")
        corpo.append_text(_gradiente_linha(ln))
        corpo.append("\n")

    corpo.append("\n")
    for ln in _WORDMARK_LINHAS:
        corpo.append_text(_colorir_wordmark(ln))
        corpo.append("\n")

    corpo.append("\n")
    largura = 32
    cheios = int(round((progresso_pct / 100.0) * largura))
    barra = "━" * cheios + "─" * (largura - cheios)
    corpo.append("  ")
    corpo.append(barra[:cheios], style="bold #22d3ee")
    corpo.append(barra[cheios:], style="grey30")
    corpo.append(f"  {progresso_pct:3d}%\n", style="bold white")
    corpo.append(f"  ◆ {etapa_txt}", style="dim")

    return Panel(
        Align.center(corpo),
        box=box.ROUNDED,
        border_style="grey35",
        padding=(1, 3),
    )


def mostrar_splash(forcar: bool = False):
    """
    Exibe tela de entrada estilizada (logo ASCII iDailyPro_ + animação rápida de boot).
    Pula automaticamente quando não há terminal interativo (ex.: testes/pipes), salvo se forcar=True.
    """
    if not forcar and not sys.stdin.isatty():
        return

    etapas = [
        ("Inicializando ambiente...", 25),
        ("Carregando módulos pedagógicos...", 60),
        ("Verificando configuração e sessão...", 88),
        ("Entrando no iDailyPro_...", 100),
    ]

    if not HAS_RICH:
        print("\n  $ ./iDailyPro")
        for ln in _LOGO_LINHAS:
            print("  " + ln)
        print("  iDailyPro_  •  Automação Pedagógica i-Diário")
        print("  Entrando...\n")
        return

    limpar_tela()
    with Live(_montar_card_splash(etapas[0][0], etapas[0][1]), console=console, refresh_per_second=12, transient=True) as live:
        for texto, pct in etapas:
            live.update(_montar_card_splash(texto, pct))
            time.sleep(0.28)