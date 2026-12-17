import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from src.core.browser import executar_com_retry
from src.core.config_loader import carregar_config, trocar_periodo_no_perfil
from src.modules.sync import mesclar_perfil, parsear_eventos_calendario


class TestFase7(unittest.TestCase):
    def test_parsear_eventos_calendario(self):
        eventos = [
            {"duracao": "01/01/2026 à 01/01/2026", "titulo": "Ano Novo", "tipo": "Não letivo - não permite lançamentos", "ano": "", "turma": ""},
            {"duracao": "28/03/2026 à 28/03/2026", "titulo": "Sábado Letivo", "tipo": "Letivo - permite lançamentos", "ano": "", "turma": ""},
            {"duracao": "23/12/2026 à 04/01/2027", "titulo": "Recesso Fim de Ano", "tipo": "Não letivo - não permite lançamentos", "ano": "", "turma": ""},
            {"duracao": "10/05/2026 à 10/05/2026", "titulo": "Evento outra turma", "tipo": "Não letivo - não permite lançamentos", "ano": "", "turma": "1ª ETAPA -NÍVEL I"},
        ]
        nls, recs = parsear_eventos_calendario(eventos, turma_nome="2° ETAPA-NÍVEL I")
        self.assertEqual(nls, [{"data": "2026-01-01", "motivo": "Ano Novo"}])
        self.assertEqual(recs, [{"inicio": "2026-12-23", "fim": "2027-01-04", "motivo": "Recesso Fim de Ano"}])

    def test_mesclar_perfil_une_eventos_sem_duplicar(self):
        perf = mesclar_perfil(
            {"nao_letivos": [{"data": "2026-10-30", "motivo": "Manual"}], "recessos": [], "alunos_faltosos_ids": [10]},
            {
                "base_url": "https://x.gov.br", "periodo": 4, "step_id": 3664,
                "classroom_id": 743, "grade_id": 4, "inicio": "2026-10-28", "fim": "2027-01-12",
                "nao_letivos": [
                    {"data": "2026-10-30", "motivo": "Calendário"},
                    {"data": "2026-11-02", "motivo": "Finados"},
                ],
                "recessos": [{"inicio": "2026-12-23", "fim": "2027-01-04", "motivo": "Recesso"}],
            },
        )
        datas = [x["data"] for x in perf["nao_letivos"]]
        self.assertEqual(datas, ["2026-10-30", "2026-11-02"])
        self.assertEqual(len(perf["recessos"]), 1)
        self.assertEqual(perf["alunos_faltosos_ids"], [10])

    def test_trocar_periodo_e_trava_encerrado(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            # Copia config base para temp
            for nome in ("horario.csv", "avaliacoes.csv", "planos_conteudo.json"):
                (tdir / nome).write_text((Path("config") / nome).read_text(encoding="utf-8"), encoding="utf-8")
            perfil = json.loads((Path("config") / "perfil.json").read_text(encoding="utf-8"))
            perfil["etapas"] = [
                {"periodo": 1, "step_id": 3661, "inicio": "2026-03-16", "fim": "2026-05-01", "inicio_lancamento": "2026-03-16", "fim_lancamento": "2026-08-07"},
                {"periodo": 4, "step_id": 3664, "inicio": "2026-10-28", "fim": "2027-01-12", "inicio_lancamento": "2026-10-28", "fim_lancamento": "2027-01-22"},
            ]
            (tdir / "perfil.json").write_text(json.dumps(perfil, ensure_ascii=False, indent=2), encoding="utf-8")

            trocar_periodo_no_perfil(tdir, 1)
            cfg1 = carregar_config(str(tdir), str(tdir / "logs"))
            self.assertEqual(cfg1.periodo, 1)
            self.assertEqual(cfg1.step_id, 3661)
            self.assertTrue(cfg1.periodo_encerrado(date(2026, 12, 16)))

            trocar_periodo_no_perfil(tdir, 4)
            cfg4 = carregar_config(str(tdir), str(tdir / "logs"))
            self.assertEqual(cfg4.periodo, 4)
            self.assertFalse(cfg4.periodo_encerrado(date(2026, 12, 16)))

    def test_executar_com_retry(self):
        estado = {"n": 0}
        def falha_uma_vez():
            estado["n"] += 1
            if estado["n"] == 1:
                raise TimeoutError("timeout temporário")
            return "ok"
        self.assertEqual(executar_com_retry(falha_uma_vez, tentativas=2, espera_s=0.01), "ok")


if __name__ == "__main__":
    unittest.main()
