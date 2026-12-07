import pytest


@pytest.fixture(autouse=True)
def disjuntor_isolado(tmp_path, monkeypatch):
    """Cada teste usa o próprio arquivo de disjuntor: um teste que fecha o agente não afeta os outros."""
    monkeypatch.setenv("AGENTE_DISJUNTOR_ARQUIVO", str(tmp_path / "disjuntor.json"))
