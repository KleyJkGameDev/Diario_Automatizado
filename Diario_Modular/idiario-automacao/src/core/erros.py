"""Exceções de domínio e tradutor amigável de erros para o CLI/TUI."""
import json


class ErroAplicacao(Exception):
    """Erro esperado e apresentável ao usuário sem traceback."""

    titulo_padrao = "Erro"

    def __init__(self, mensagem: str, dica: str = "", titulo: str = None):
        super().__init__(mensagem)
        self.titulo = titulo or self.titulo_padrao
        self.mensagem = mensagem
        self.dica = dica


class ErroConfiguracao(ErroAplicacao):
    titulo_padrao = "Erro de Configuração"


class ErroSessao(ErroAplicacao):
    titulo_padrao = "Sessão / Login"


class ErroDependencia(ErroAplicacao):
    titulo_padrao = "Dependência Ausente"


class ErroValidacao(ErroAplicacao):
    titulo_padrao = "Dados Inválidos"


class ErroConexao(ErroAplicacao):
    titulo_padrao = "Erro de Conexão / Navegador"


def traduzir_excecao(exc: Exception) -> tuple:
    """Converte qualquer exceção em (titulo, mensagem, dica) amigáveis para print_alerta()."""
    if isinstance(exc, ErroAplicacao):
        return exc.titulo, exc.mensagem, exc.dica

    if isinstance(exc, FileNotFoundError):
        return (
            "Arquivo Não Encontrado",
            str(exc),
            "Verifique se o caminho está correto ou rode 'sync' / 'template-xlsx' para gerar o arquivo.",
        )

    if isinstance(exc, PermissionError):
        return (
            "Sem Permissão de Arquivo",
            str(exc),
            "Se for uma planilha Excel (.xlsx) ou CSV, feche o arquivo no Excel/LibreOffice e tente novamente.",
        )

    if isinstance(exc, json.JSONDecodeError):
        return (
            "Arquivo JSON Inválido",
            f"Erro de sintaxe JSON na linha {exc.lineno}, coluna {exc.colno}: {exc.msg}",
            "Verifique vírgulas, aspas ou chaves no arquivo de configuração.",
        )

    if isinstance(exc, AssertionError):
        return (
            "Falha na Validação (Autoteste)",
            str(exc) or "Uma verificação de integridade falhou.",
            "Revise horario.csv, avaliacoes.csv e perfil.json (ou rode 'configurar').",
        )

    if isinstance(exc, ValueError):
        return (
            "Valor Inválido",
            str(exc),
            "Confira o formato esperado (datas DD/MM/AAAA ou AAAA-MM-DD, números inteiros, etc.).",
        )

    msg = str(exc) or exc.__class__.__name__
    msg_low = msg.lower()

    if "sessão expirada" in msg_low or "sessao expirada" in msg_low:
        return (
            "Sessão Expirada",
            msg,
            "Execute 'python main.py login' (ou opção 1 no menu) para renovar a sessão.",
        )

    if "executable doesn't exist" in msg_low or "playwright install" in msg_low:
        return (
            "Navegador Chromium Não Instalado",
            "O Playwright não encontrou o binário do Chromium.",
            "Rode no terminal: playwright install chromium",
        )

    if any(k in msg_low for k in ("timeout", "err_connection", "err_name_not_resolved", "net::", "target closed")):
        return (
            "Falha de Conexão ou Timeout",
            msg[:240],
            "Verifique sua internet, se o i-Diário está no ar ou tente novamente com --headed.",
        )

    return (
        f"Erro Inesperado ({exc.__class__.__name__})",
        msg[:300],
        "Defina IDIARIO_DEBUG=1 para ver o traceback completo.",
    )
