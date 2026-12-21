from datetime import date
from pathlib import Path
from typing import get_args

import pytest

from comer_fora_mcp.adapters.kb_loader import BaseInvalidaError, carregar_secoes
from comer_fora_mcp.domain.conhecimento import Categoria, Documento, Secao, agrupar_por_assunto

META = {
    "id": "doc",
    "titulo": "Documento",
    "categoria": "faq",
    "versao": "1.0.0",
    "status": "vigente",
    "vigente_desde": "2026-01-01",
    "vigente_ate": "null",
    "dono": "Time",
    "substitui": "null",
}
GLOSSARIO = (
    "\n".join(f"{k}: {v}" for k, v in (META | {"id": "glossario"}).items()) + "\ntermos: {Totem: Uma tela.}\n"
)


def base_com(tmp_path: Path, meta: dict[str, str] | None, corpo: str = "## Seção\nTexto.") -> Path:
    (tmp_path / "docs").mkdir()
    (tmp_path / "glossario.yaml").write_text(GLOSSARIO, encoding="utf-8")
    cabecalho = "" if meta is None else "---\n" + "\n".join(f"{k}: {v}" for k, v in meta.items()) + "\n---\n"
    (tmp_path / "docs" / "doc.md").write_text(cabecalho + corpo, encoding="utf-8")
    return tmp_path


def test_divide_o_documento_por_secao_e_carrega_os_metadados(tmp_path: Path) -> None:
    primeira, segunda, termo = carregar_secoes(
        base_com(tmp_path, META, "# T\n\nintro\n\n## A\num\n\n## B\ndois\n")
    )

    assert [(s.titulo, s.texto) for s in (primeira, segunda)] == [("A", "um"), ("B", "dois")]
    assert primeira.documento == segunda.documento
    assert primeira.documento.vigente_desde == date(2026, 1, 1)
    assert (termo.documento.id, termo.titulo) == ("glossario", "Totem")


def test_rejeita_documento_sem_front_matter(tmp_path: Path) -> None:
    with pytest.raises(BaseInvalidaError, match="front matter ausente"):
        carregar_secoes(base_com(tmp_path, None))


@pytest.mark.parametrize("campo", META)
def test_rejeita_front_matter_sem_campo_obrigatorio(tmp_path: Path, campo: str) -> None:
    incompleto = {k: v for k, v in META.items() if k != campo}
    with pytest.raises(BaseInvalidaError, match=campo):
        carregar_secoes(base_com(tmp_path, incompleto))


@pytest.mark.parametrize(
    "invalido",
    [{"versao": "v1"}, {"categoria": "outra"}, {"status": "revogado"}, {"vigente_ate": "2025-01-01"}],
    ids=str,
)
def test_rejeita_metadado_invalido(tmp_path: Path, invalido: dict[str, str]) -> None:
    with pytest.raises(BaseInvalidaError):
        carregar_secoes(base_com(tmp_path, META | invalido))


def test_yaml_malformado_aponta_o_arquivo(tmp_path: Path) -> None:
    with pytest.raises(BaseInvalidaError, match=r"doc\.md: YAML inválido"):
        carregar_secoes(base_com(tmp_path, META | {"titulo": "um: dois"}))


@pytest.mark.parametrize("corpo", ["texto solto", "## Vazia\n\n## Outra\ntexto"])
def test_rejeita_documento_sem_secao_util(tmp_path: Path, corpo: str) -> None:
    with pytest.raises(BaseInvalidaError, match="seç"):
        carregar_secoes(base_com(tmp_path, META, corpo))


def documento(id: str, desde: int, substitui: str | None = None, revogado: bool = True) -> Documento:
    status, ate = ("revogado", date(2030, 1, 1)) if revogado else ("vigente", None)
    return Documento(id, id, "faq", "1.0.0", status, date(desde, 1, 1), ate, "Time", substitui)  # type: ignore[arg-type]


def test_agrupa_todas_as_versoes_no_mesmo_assunto() -> None:
    versoes = [
        documento("v3", 2027, "v2", revogado=False),
        documento("v1", 2025),
        documento("v2", 2026, "v1"),
    ]
    assert agrupar_por_assunto(versoes) == {"v1": "v1", "v2": "v1", "v3": "v1"}


@pytest.mark.parametrize(
    "documentos",
    [
        [documento("a", 2025), documento("a", 2026)],
        [documento("b", 2026, "inexistente")],
        [documento("a", 2025, revogado=False), documento("b", 2026, "a")],
    ],
    ids=["id repetido", "substitui ausente", "substituido ainda vigente"],
)
def test_rejeita_cadeia_de_versoes_incoerente(documentos: list[Documento]) -> None:
    with pytest.raises(ValueError):
        agrupar_por_assunto(documentos)


def test_base_real_e_coerente(secoes: list[Secao], kb_dir: Path) -> None:
    documentos = {s.documento.id: s.documento for s in secoes}

    assert 15 <= len(list(kb_dir.glob("docs/*.md"))) <= 20
    assert {d.categoria for d in documentos.values() if d.status == "vigente"} == set(get_args(Categoria))
    agrupar_por_assunto(documentos.values())
    for caminho in kb_dir.glob("docs/*.md"):
        assert caminho.stem in documentos
        assert "Conteúdo fictício para fins de case" in caminho.read_text(encoding="utf-8").split("## ")[0]
