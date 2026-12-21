from pathlib import Path

import pytest
from pydantic import ValidationError

from evals.resposta.config import ConfigEval, redigir

CHAVE = "chave-orq-sensivel-12345"
GEMINI = "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKE12345"


def config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **ambiente: str) -> ConfigEval:
    monkeypatch.chdir(tmp_path)  # sem .env por perto
    for nome in ("ORQ_BASE_URL", "ORQ_RUN_KEY", "JUDGE_MODEL", "GEMINI_API_KEY", "EVAL_RPM"):
        monkeypatch.delenv(nome, raising=False)
    for nome, valor in ambiente.items():
        monkeypatch.setenv(nome, valor)
    return ConfigEval()


def test_padroes_seguem_o_combinado(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    c = config(monkeypatch, tmp_path)
    assert (c.eval_rpm, c.eval_user_id_prefixo) == (5, "eval-runner")
    assert c.orq_base_url is None
    assert c.preco_agente_entrada_1m is None


def test_le_do_ambiente_e_tira_a_barra_final(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    c = config(
        monkeypatch, tmp_path, ORQ_BASE_URL="https://orq.exemplo.test/", ORQ_RUN_KEY=CHAVE, EVAL_RPM="3"
    )
    assert c.orq_base_url == "https://orq.exemplo.test"
    assert c.eval_rpm == 3


def test_le_o_arquivo_dot_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        f"ORQ_BASE_URL=https://orq.exemplo.test\nORQ_RUN_KEY={CHAVE}\nOUTRA=coisa\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ORQ_BASE_URL", raising=False)
    monkeypatch.delenv("ORQ_RUN_KEY", raising=False)

    c = ConfigEval()

    assert c.orq_run_key is not None
    assert c.orq_run_key.get_secret_value() == CHAVE


def test_chave_nao_aparece_em_repr_str_nem_dump(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    c = config(monkeypatch, tmp_path, ORQ_RUN_KEY=CHAVE, GEMINI_API_KEY=GEMINI)
    for texto in (repr(c), str(c), c.model_dump_json(), str(c.model_dump())):
        assert CHAVE not in texto
        assert GEMINI not in texto


@pytest.mark.parametrize(
    "url", ["http://orq.exemplo.test", "ftp://x", "orq.exemplo.test", "https://", "javascript:alert(1)"]
)
def test_url_que_levaria_a_chave_em_texto_claro_e_recusada(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, url: str
) -> None:
    with pytest.raises(ValidationError) as erro:
        config(monkeypatch, tmp_path, ORQ_BASE_URL=url, ORQ_RUN_KEY=CHAVE)
    assert CHAVE not in str(erro.value)


@pytest.mark.parametrize("url", ["http://localhost:8000", "http://127.0.0.1:8000/"])
def test_http_so_vale_no_proprio_computador(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, url: str
) -> None:
    assert config(monkeypatch, tmp_path, ORQ_BASE_URL=url).orq_base_url == url.rstrip("/")


@pytest.mark.parametrize("rpm", ["0", "-1", "61", "abc"])
def test_rpm_invalido_e_recusado(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, rpm: str) -> None:
    with pytest.raises(ValidationError):
        config(monkeypatch, tmp_path, EVAL_RPM=rpm)


def test_redigir_troca_as_chaves_conhecidas_e_os_padroes_de_segredo_e_corta() -> None:
    texto = f"falhou com {CHAVE} e Bearer abc.def-123 e {GEMINI} e sk-abcdefghijklmnop1234 " + "x" * 500

    saida = redigir(texto, [CHAVE])

    for segredo in (CHAVE, "abc.def-123", GEMINI, "sk-abcdefghijklmnop1234"):
        assert segredo not in saida
    assert saida.count("[segredo]") == 4
    assert len(saida) <= 200


def test_segredos_lista_so_o_que_esta_preenchido(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert config(monkeypatch, tmp_path).segredos() == []
    assert config(monkeypatch, tmp_path, ORQ_RUN_KEY=CHAVE).segredos() == [CHAVE]
