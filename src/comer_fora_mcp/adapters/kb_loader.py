"""Lê a base de conhecimento do disco e a converte para o domínio."""

import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import TypeAdapter, ValidationError

from comer_fora_mcp.domain.conhecimento import Documento, Secao
from comer_fora_mcp.domain.simulator import RegraGiftback

FRONT_MATTER = re.compile(r"\A---\n(?P<meta>.*?)\n---\n(?P<corpo>.*)\Z", re.DOTALL)
TITULO_DE_SECAO = re.compile(r"^## +(.+?) *$", re.MULTILINE)

_documento = TypeAdapter(Documento)
_regras_giftback = TypeAdapter(list[RegraGiftback])


class BaseInvalidaError(Exception):
    """Arquivo da base fora do formato esperado."""


def carregar_secoes(kb_dir: Path) -> list[Secao]:
    """Seções de ``docs/*.md`` e termos de ``glossario.yaml``, em ordem estável."""
    secoes = [secao for caminho in sorted(kb_dir.glob("docs/*.md")) for secao in _ler_markdown(caminho)]
    return secoes + _ler_glossario(kb_dir / "glossario.yaml")


def carregar_regra_giftback(kb_dir: Path) -> RegraGiftback:
    """A única regra vigente de ``regras/giftback.yaml``."""
    caminho = kb_dir / "regras" / "giftback.yaml"
    regras = _validar(caminho, _regras_giftback, _ler_yaml(caminho, caminho.read_text(encoding="utf-8")))
    vigentes = [regra for regra in regras if regra.status == "vigente"]
    if len(vigentes) != 1:
        raise BaseInvalidaError(f"{caminho.name}: esperada 1 regra vigente, encontradas {len(vigentes)}")
    return vigentes[0]


def _ler_markdown(caminho: Path) -> list[Secao]:
    partes = FRONT_MATTER.match(caminho.read_text(encoding="utf-8"))
    if partes is None:
        raise BaseInvalidaError(f"{caminho.name}: front matter ausente")
    documento = _validar(caminho, _documento, _ler_yaml(caminho, partes["meta"]))
    # split com grupo devolve [introdução, título, texto, título, texto, ...]; a introdução só traz o aviso.
    _, *pedacos = TITULO_DE_SECAO.split(partes["corpo"])
    pares = list(zip(pedacos[::2], map(str.strip, pedacos[1::2]), strict=True))
    if not pares or not all(texto for _, texto in pares):
        raise BaseInvalidaError(f"{caminho.name}: documento sem seções ou com seção vazia")
    return [Secao(documento, titulo, texto) for titulo, texto in pares]


def _ler_glossario(caminho: Path) -> list[Secao]:
    dados = _ler_yaml(caminho, caminho.read_text(encoding="utf-8"))
    documento = _validar(caminho, _documento, dados)
    return [Secao(documento, termo, definicao) for termo, definicao in dados["termos"].items()]


def _ler_yaml(caminho: Path, texto: str) -> Any:
    try:
        return yaml.safe_load(texto)
    except yaml.YAMLError as erro:
        raise BaseInvalidaError(f"{caminho.name}: YAML inválido") from erro


def _validar[T](caminho: Path, tipo: TypeAdapter[T], dados: Any) -> T:
    try:
        return tipo.validate_python(dados)
    except ValidationError as erro:
        campos = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in erro.errors())
        raise BaseInvalidaError(f"{caminho.name}: {campos}") from erro
