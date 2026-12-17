import json
import tempfile
import unittest
from pathlib import Path

from src.modules.planos_ensino import carregar_pre_planos, formatar_html_lista
from src.modules.relatorios import _slug


class TestFase6(unittest.TestCase):
    def test_formatar_html_lista(self):
        self.assertEqual(formatar_html_lista([]), "")
        self.assertEqual(formatar_html_lista(["Único item"]), "<p>Único item</p>")
        self.assertEqual(
            formatar_html_lista(["Item 1", "Item <2>"]),
            "<p>• Item 1<br>• Item &lt;2&gt;</p>",
        )

    def test_carregar_pre_planos(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "mat.json"
            p.write_text(json.dumps({"disciplina": "Matemática", "conteudos": ["Frações"]}), encoding="utf-8")
            itens = carregar_pre_planos(Path(tmp))
            self.assertEqual(len(itens), 1)
            self.assertEqual(itens[0]["disciplina"], "Matemática")

    def test_slug_relatorio(self):
        self.assertEqual(_slug("Língua Portuguesa"), "l_ngua_portuguesa")
        self.assertEqual(_slug("Arte"), "arte")


if __name__ == "__main__":
    unittest.main()
