"""Extrator de Pré-Plano de Ensino a partir de documentos oficiais do professor (.txt, .md, .docx, .pdf)."""
import json
import re
import sys
from pathlib import Path

from src.core.erros import ErroDependencia
from src.core.ui import print_resumo, print_secao, print_status, print_tabela

SECOES_REGEX = {
    "unidade_tematica": re.compile(r"^\s*(?:unidade\s+tem[aá]tica|eixo\s+tem[aá]tico)\s*[:\-–]?\s*(.*)$", re.IGNORECASE),
    "conteudos": re.compile(r"^\s*(?:conte[uú]dos?(?:\s+program[aá]ticos?)?|objetos?\s+de\s+conhecimento)\s*[:\-–]?\s*(.*)$", re.IGNORECASE),
    "objetivos": re.compile(r"^\s*(?:objetivos?(?:\s+de\s+aprendizagem)?|habilidades?(?:\s+bncc)?)\s*[:\-–]?\s*(.*)$", re.IGNORECASE),
    "metodologia": re.compile(r"^\s*(?:metodologia|estrat[eé]gias?\s+de\s+ensino|procedimentos?\s+metodol[oó]gicos?)\s*[:\-–]?\s*(.*)$", re.IGNORECASE),
    "avaliacao": re.compile(r"^\s*(?:avalia[cç][aã]o|crit[eé]rios?\s+de\s+avalia[cç][aã]o)\s*[:\-–]?\s*(.*)$", re.IGNORECASE),
    "referencias": re.compile(r"^\s*(?:refer[eê]ncias?(?:\s+bibliogr[aá]ficas?)?|bibliografia)\s*[:\-–]?\s*(.*)$", re.IGNORECASE),
}


def ler_texto_documento(arquivo: Path) -> str:
    """Lê texto bruto de .txt, .md, .docx ou .pdf."""
    if not arquivo.exists():
        raise FileNotFoundError(f"Documento não encontrado: {arquivo}")
    ext = arquivo.suffix.lower()
    if ext in (".txt", ".md"):
        return arquivo.read_text(encoding="utf-8", errors="ignore")
    if ext == ".docx":
        try:
            import docx
        except ImportError:
            raise ErroDependencia("Biblioteca 'python-docx' não instalada.", "Para ler .docx, rode: pip install python-docx")
        doc = docx.Document(str(arquivo))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ErroDependencia("Biblioteca 'pypdf' não instalada.", "Para ler .pdf, rode: pip install pypdf")
        reader = PdfReader(str(arquivo))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    raise ValueError(f"Formato não suportado ({ext}). Use .txt, .md, .docx ou .pdf.")


def _limpar_item_lista(linha: str) -> str:
    return re.sub(r"^\s*(?:[•\-\*\–\—]|\d+[\.\)])\s*", "", linha).strip()


def extrair_pre_plano_texto(texto: str, disciplina: str = "", periodo: int = 4) -> dict:
    """
    Identifica automaticamente os campos do Plano de Ensino do i-Diário:
      - unidade_tematica (str)
      - conteudos (list[str])
      - objetivos (list[str])
      - metodologia (list[str])
      - avaliacao (list[str])
      - referencias (list[str])
    """
    campos = {
        "disciplina": disciplina,
        "periodo": periodo,
        "unidade_tematica": "",
        "conteudos": [],
        "objetivos": [],
        "metodologia": [],
        "avaliacao": [],
        "referencias": [],
    }
    secao_atual = None

    for raw_line in (texto or "").splitlines():
        linha = raw_line.strip()
        if not linha:
            continue

        trocou = False
        for chave, rx in SECOES_REGEX.items():
            m = rx.match(linha)
            if m:
                secao_atual = chave
                resto = (m.group(1) or "").strip()
                if resto:
                    if chave == "unidade_tematica":
                        campos["unidade_tematica"] = resto
                    else:
                        item = _limpar_item_lista(resto)
                        if item:
                            campos[chave].append(item)
                trocou = True
                break
        if trocou or not secao_atual:
            continue

        if secao_atual == "unidade_tematica":
            if not campos["unidade_tematica"]:
                campos["unidade_tematica"] = _limpar_item_lista(linha)
            else:
                campos["unidade_tematica"] += " " + _limpar_item_lista(linha)
        else:
            item = _limpar_item_lista(linha)
            if item:
                campos[secao_atual].append(item)

    return campos


def cmd_pre_plano(config_dir_str: str, args):
    cdir = Path(config_dir_str)
    arq = Path(args.arquivo)
    print_secao("Extrator de Pré-Plano de Ensino")
    texto = ler_texto_documento(arq)
    pre = extrair_pre_plano_texto(texto, disciplina=args.disciplina or arq.stem, periodo=args.periodo)

    linhas = [
        ["Unidade Temática", pre["unidade_tematica"] or "(não encontrada)"],
        ["Conteúdos", f"{len(pre['conteudos'])} item(ns)"],
        ["Objetivos", f"{len(pre['objetivos'])} item(ns)"],
        ["Metodologia", f"{len(pre['metodologia'])} item(ns)"],
        ["Avaliação", f"{len(pre['avaliacao'])} item(ns)"],
        ["Referências", f"{len(pre['referencias'])} item(ns)"],
    ]
    print_tabela(f"Campos extraídos de {arq.name}", [("Campo", "bold white", "left"), ("Resultado", "cyan", "left")], linhas)

    if args.dry_run:
        print_status("Modo DRY-RUN: arquivo JSON não foi salvo.", "dim")
        return

    destino = Path(args.saida) if args.saida else (cdir / "pre_planos" / f"pre_plano_{arq.stem}.json")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(pre, ensure_ascii=False, indent=2), encoding="utf-8")
    print_resumo(
        "Pré-Plano Salvo",
        [("Disciplina", pre["disciplina"]), ("Conteúdos", len(pre["conteudos"])), ("Objetivos", len(pre["objetivos"]))],
        nota_rodape=f"Salvo em {destino}  •  Revise o JSON antes de enviar ao i-Diário.",
    )
