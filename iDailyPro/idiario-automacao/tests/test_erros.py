import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from src.core.config_loader import carregar_config
from src.core.erros import (
    ErroConfiguracao,
    ErroDependencia,
    ErroSessao,
    ErroValidacao,
    traduzir_excecao,
)


class TestErros(unittest.TestCase):
    def _env_utf8(self):
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        return env

    def test_traduzir_excecoes_dominio_e_padrao(self):
        t, m, d = traduzir_excecao(ErroSessao("Sem login", "Rode login"))
        self.assertEqual((t, m, d), ("Sessão / Login", "Sem login", "Rode login"))

        t2, _, _ = traduzir_excecao(FileNotFoundError("arquivo.pdf"))
        self.assertEqual(t2, "Arquivo Não Encontrado")

        t3, _, d3 = traduzir_excecao(PermissionError("Planilha aberta"))
        self.assertEqual(t3, "Sem Permissão de Arquivo")
        self.assertIn("Excel", d3)

        t4, _, _ = traduzir_excecao(RuntimeError("Sessão expirada: rode login"))
        self.assertEqual(t4, "Sessão Expirada")

        t5, _, d5 = traduzir_excecao(RuntimeError("Executable doesn't exist at chromium"))
        self.assertEqual(t5, "Navegador Chromium Não Instalado")
        self.assertIn("playwright install chromium", d5)

    def test_json_corrompido_gera_erro_configuracao(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            (tdir / "perfil.json").write_text("{json quebrado", encoding="utf-8")
            (tdir / "horario.csv").write_text("dia_semana;disciplina;aulas\n", encoding="utf-8")
            (tdir / "avaliacoes.csv").write_text("data;disciplina;tipo;peso\n", encoding="utf-8")
            (tdir / "planos_conteudo.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(ErroConfiguracao):
                carregar_config(str(tdir), str(tdir / "logs"))

    def test_cli_sem_traceback_em_arquivo_inexistente(self):
        r = subprocess.run(
            [sys.executable, "main.py", "pre-plano", "nao_existe_123.pdf"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=self._env_utf8(),
        )
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Traceback (most recent call last)", r.stderr)
        self.assertIn("Arquivo Não Encontrado", r.stdout)

    def test_menu_nao_fecha_em_erro_de_sessao(self):
        # Usa config temporário com state_file inexistente para não depender do estado_login.json local
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            for nome in ("horario.csv", "avaliacoes.csv", "planos_conteudo.json"):
                (tdir / nome).write_text((Path("config") / nome).read_text(encoding="utf-8"), encoding="utf-8")
            perfil = json.loads((Path("config") / "perfil.json").read_text(encoding="utf-8"))
            perfil["state_file"] = str(tdir / "sessao_inexistente.json")
            (tdir / "perfil.json").write_text(json.dumps(perfil, ensure_ascii=False, indent=2), encoding="utf-8")

            r = subprocess.run(
                [sys.executable, "main.py", "--config-dir", str(tdir), "--logs-dir", str(tdir / "logs")],
                input="6\ns\n\n0\n",
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=self._env_utf8(),
            )
            self.assertEqual(r.returncode, 0)
            self.assertNotIn("Traceback (most recent call last)", r.stderr)
            self.assertIn("Sessão / Login", r.stdout)
            self.assertIn("Encerrando.", r.stdout)


if __name__ == "__main__":
    unittest.main()
