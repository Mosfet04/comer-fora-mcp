import shutil
from pathlib import Path

import numpy as np
import pytest
import yaml

from comer_fora_mcp import montagem
from comer_fora_mcp.adapters.embeddings import FakeEmbedder, GeminiEmbedder, normalizar
from comer_fora_mcp.application.indices import IndiceLexical, IndiceSemantico
from comer_fora_mcp.application.ports import Vetores
from comer_fora_mcp.application.retrieval import Buscador, Consulta
from comer_fora_mcp.domain.conhecimento import Secao
from evals.gate_recuperacao import (
    Folga,
    GateError,
    LimiaresDoModo,
    Medida,
    calcular,
    carregar_limiares,
    comparar,
    main,
    montar_buscador,
    validar_base,
)
from evals.run_retrieval_eval import Avaliacao, Caso, carregar_casos


def limiares_em(caminho: Path, hit3: float, mrr: float, vigente: float) -> Path:
    modo = {
        m: {"ultimo": v, "folga": 0.0}
        for m, v in {"hit3": hit3, "mrr": mrr, "vigente_acima": vigente}.items()
    }
    caminho.write_text(
        yaml.safe_dump(
            {"k": 5, "embedding_model": "modelo-de-teste", "modos": {"bm25": modo, "hybrid": modo}}
        ),
        encoding="utf-8",
    )
    return caminho


def avaliacao(
    caso: str, tipo: str, docs: list[str], mrr: float | None, vigente: bool | None = None
) -> Avaliacao:
    return Avaliacao(
        caso=caso,
        tipo=tipo,  # type: ignore[arg-type]
        docs_retornados=docs,
        confianca=1.0,
        cobertura="ok",
        cobertura_correta=True,
        hit=mrr is not None and mrr > 0,
        mrr=mrr,
        vigente_acima=vigente,
    )


def caso(id_: str, tipo: str, esperados: list[str]) -> Caso:
    return Caso(id_, "pergunta", tipo, None, esperados, "")  # type: ignore[arg-type]


def test_limiares_do_repositorio_sao_validos_e_o_piso_e_o_ultimo_menos_a_folga() -> None:
    limiares = carregar_limiares()

    assert set(limiares.modos) == {"bm25", "hybrid"}
    for modo in limiares.modos.values():
        for ref in (modo.hit3, modo.mrr, modo.vigente_acima):
            assert 0 <= ref.piso <= ref.ultimo <= 1
            assert ref.piso == round(ref.ultimo - ref.folga, 4)
    # Com 5 casos de conflito, qualquer perda custa 0.20: o piso não pode dar folga a essa métrica.
    assert all(m.vigente_acima.folga == 0 for m in limiares.modos.values())


def test_limiares_com_campo_desconhecido_ou_faltando_sao_erro_do_gate(tmp_path: Path) -> None:
    arquivo = tmp_path / "limiares.yaml"
    arquivo.write_text(
        "k: 5\nembedding_model: x\nmodos:\n  bm25:\n    hit3: {ultimo: 1, folga: 0}\n", "utf-8"
    )
    with pytest.raises(GateError, match="limiares inválidos"):
        carregar_limiares(arquivo)


def test_medidas_conferidas_a_mao() -> None:
    casos = [caso("A", "simples", ["d1"]), caso("B", "simples", ["d2"]), caso("C", "conflito", ["d3"])]
    avaliacoes = [
        avaliacao("A", "simples", ["d1", "x"], 1.0),
        # Está no k=5, mas na 4ª posição: o Hit@3 não conta.
        avaliacao("B", "simples", ["x", "y", "z", "d2"], 0.25),
        avaliacao("C", "conflito", ["d3", "d3-antigo"], 1.0, vigente=False),
        avaliacao("F", "fora_de_escopo", ["x"], None),
    ]

    medidas = calcular(avaliacoes, casos)

    assert medidas["hit3"].valor == pytest.approx(2 / 3)
    assert medidas["hit3"].piores == ["B"]
    assert medidas["mrr"].valor == pytest.approx((1 + 0.25 + 1) / 3)
    assert medidas["mrr"].piores == ["B"]
    assert medidas["vigente_acima"].valor == 0.0
    assert medidas["vigente_acima"].piores == ["C"]


def test_sem_caso_de_conflito_o_gate_nao_passa_em_silencio() -> None:
    with pytest.raises(GateError, match="conflito"):
        calcular([avaliacao("A", "simples", ["d1"], 1.0)], [caso("A", "simples", ["d1"])])


def test_o_piso_vale_igual_passa_e_um_pouco_abaixo_reprova() -> None:
    limiares = LimiaresDoModo(
        hit3=Folga(ultimo=0.96, folga=0.04),
        mrr=Folga(ultimo=0.8, folga=0.0),
        vigente_acima=Folga(ultimo=1, folga=0),
    )

    def medidas(hit3: float, mrr: float, vigente: float) -> dict[str, Medida]:
        return {"hit3": Medida(hit3, []), "mrr": Medida(mrr, []), "vigente_acima": Medida(vigente, [])}

    assert comparar(medidas(0.92, 0.8, 1.0), limiares) == []
    assert comparar(medidas(0.88, 0.8, 1.0), limiares) == ["hit3"]
    assert comparar(medidas(0.92, 0.79, 0.8), limiares) == ["mrr", "vigente_acima"]


def test_base_do_repositorio_e_valida(kb_dir: Path) -> None:
    assert validar_base(kb_dir, carregar_casos())


@pytest.mark.parametrize(
    ("arquivo", "antes", "depois", "esperado"),
    [
        ("docs/faq-parceiro.md", "---\n", "", "faq-parceiro.md: front matter ausente"),
        ("docs/faq-parceiro.md", "versao: ", "versao: v", "faq-parceiro.md"),
        ("docs/faq-parceiro.md", "status: vigente", "status: rascunho", "faq-parceiro.md"),
        ("regras/giftback.yaml", "status: vigente", "status: revogado", "esperada 1 regra vigente"),
    ],
)
def test_base_com_arquivo_quebrado_nomeia_o_arquivo(
    kb_dir: Path, tmp_path: Path, arquivo: str, antes: str, depois: str, esperado: str
) -> None:
    copia = tmp_path / "kb"
    shutil.copytree(kb_dir, copia)
    alvo = copia / arquivo
    texto = alvo.read_text(encoding="utf-8")
    assert antes in texto
    alvo.write_text(texto.replace(antes, depois, 1), encoding="utf-8")

    with pytest.raises(GateError, match="base inválida") as erro:
        validar_base(copia, carregar_casos())
    assert esperado in str(erro.value)


def test_caso_que_espera_documento_inexistente_e_erro(kb_dir: Path) -> None:
    with pytest.raises(GateError, match="X1 espera 'doc-que-nao-existe'"):
        validar_base(kb_dir, [caso("X1", "simples", ["doc-que-nao-existe"])])


def test_bm25_na_base_real_reprova_com_piso_impossivel_e_passa_com_piso_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--limiares", str(limiares_em(tmp_path / "zero.yaml", 0, 0, 0))]) == 0
    assert "Gate de recuperação: ok." in capsys.readouterr().out

    # O piso é um valor impossível, e o gate diz qual métrica e quais casos.
    assert main(["--limiares", str(limiares_em(tmp_path / "alto.yaml", 1, 1, 1))]) == 1
    saida = capsys.readouterr()
    assert "ABAIXO DO PISO" in saida.out
    assert "Hit@3: casos que não atingiram o máximo: S04" in saida.out
    assert "abaixo do piso" in saida.err


def test_na_ci_o_erro_vira_anotacao_do_github(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert main(["--limiares", str(limiares_em(tmp_path / "alto.yaml", 1, 1, 1))]) == 1
    assert "::error title=Gate de recuperação::" in capsys.readouterr().out


def test_base_invalida_sai_com_2_e_diz_o_motivo(
    kb_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copia = tmp_path / "kb"
    shutil.copytree(kb_dir, copia)
    (copia / "docs" / "faq-parceiro.md").write_text("sem front matter\n", encoding="utf-8")

    assert main(["--kb", str(copia), "--so-base"]) == 2
    assert "ERRO: base inválida: faq-parceiro.md: front matter ausente" in capsys.readouterr().err


def test_o_gate_ignora_o_env_e_o_limiar_de_cobertura_do_ambiente(
    secoes: list[Secao], monkeypatch: pytest.MonkeyPatch
) -> None:
    pergunta = carregar_casos()[0].pergunta
    padrao = montar_buscador("bm25", secoes, None).buscar(Consulta(pergunta)).cobertura
    monkeypatch.setenv("COVERAGE_THRESHOLD", "0.99")

    assert padrao == "ok"
    assert montar_buscador("bm25", secoes, None).buscar(Consulta(pergunta)).cobertura == "ok"


def test_o_hybrid_do_gate_tem_a_mesma_montagem_do_servidor(secoes: list[Secao]) -> None:
    original = montagem._criar_embedder
    falso = FakeEmbedder()
    manual = Buscador(
        secoes, [IndiceSemantico(secoes, falso), IndiceLexical(secoes)], montagem.LIMIAR_PADRAO["hybrid"]
    )
    do_gate = montar_buscador("hybrid", secoes, falso)

    for c in carregar_casos():
        esperado, obtido = manual.buscar(Consulta(c.pergunta)), do_gate.buscar(Consulta(c.pergunta))
        assert [(t.secao.titulo, t.score) for t in obtido.trechos] == [
            (t.secao.titulo, t.score) for t in esperado.trechos
        ]
        assert obtido.cobertura == esperado.cobertura
    assert montagem._criar_embedder is original


@pytest.fixture
def sem_api(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Troca a chamada à API por vetores determinísticos e conta os textos gerados."""
    gerados: list[int] = []
    falso = FakeEmbedder()

    def gerar(self: GeminiEmbedder, textos: list[str]) -> Vetores:
        gerados.append(len(textos))
        return normalizar(np.stack([falso.pergunta(t) for t in textos]))

    monkeypatch.setattr(GeminiEmbedder, "_gerar", gerar)
    return gerados


def test_hybrid_sem_cache_falha_com_instrucao_clara_e_sem_chamar_a_api(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], sem_api: list[int]
) -> None:
    limiares = limiares_em(tmp_path / "l.yaml", 0, 0, 0)

    assert main(["--modos", "hybrid", "--limiares", str(limiares), "--cache", str(tmp_path / "vazio")]) == 2

    erro = capsys.readouterr().err
    assert "não cobre a base e os casos atuais" in erro
    assert "python -m evals.gate_recuperacao --atualizar-cache" in erro
    assert sem_api == []


def test_atualizar_cache_guarda_so_o_que_o_eval_usa_e_depois_o_hybrid_roda_so_do_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], sem_api: list[int]
) -> None:
    monkeypatch.chdir(tmp_path)  # sem o .env do repositório
    monkeypatch.setenv("GEMINI_API_KEY", "chave-de-teste")
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    destino = tmp_path / "cache"
    destino.mkdir()
    np.save(destino / "orfao.npy", np.zeros(3, dtype=np.float32))
    kb = Path(__file__).parents[1] / "kb"
    limiares = limiares_em(tmp_path / "l.yaml", 0, 0, 0)

    assert (
        main(["--atualizar-cache", "--cache", str(destino), "--limiares", str(limiares), "--kb", str(kb)])
        == 0
    )
    arquivos = sorted(p.name for p in destino.glob("*.npy"))

    assert "orfao.npy" not in arquivos
    # Um vetor por seção e um por pergunta dos casos, sem repetição.
    assert len(arquivos) == len(set(arquivos)) > 100
    assert sum(sem_api) == len(arquivos)

    # Com o cache pronto, o hybrid roda sem gerar nada.
    gerados_antes = sum(sem_api)
    assert (
        main(["--modos", "hybrid", "--cache", str(destino), "--limiares", str(limiares), "--kb", str(kb)])
        == 0
    )
    assert sum(sem_api) == gerados_antes
    assert "Modo hybrid" in capsys.readouterr().out


def test_atualizar_cache_exige_a_chave_e_o_mesmo_modelo_dos_limiares(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], sem_api: list[int]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    kb = Path(__file__).parents[1] / "kb"
    comum = ["--atualizar-cache", "--cache", str(tmp_path / "c"), "--kb", str(kb)]
    comum += ["--limiares", str(limiares_em(tmp_path / "l.yaml", 0, 0, 0))]

    assert main(comum) == 2
    assert "defina GEMINI_API_KEY" in capsys.readouterr().err

    monkeypatch.setenv("GEMINI_API_KEY", "chave-de-teste")
    monkeypatch.setenv("EMBEDDING_MODEL", "outro-modelo")
    assert main(comum) == 2
    assert "difere do embedding_model" in capsys.readouterr().err
    assert sem_api == []
