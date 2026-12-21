"""Calibração do juiz: exporta casos para rotulagem humana e mede a concordância com as notas do juiz.

O CSV de rotulagem NÃO traz as notas do juiz, para o rótulo humano não ser ancorado nelas. A
comparação lê as notas do checkpoint do run, pelo ``run_id`` e pelo ``caso_id`` de cada linha.
"""

import csv
import io
import json
import random
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean
from typing import Any

from evals.resposta.casos import CasoResposta
from evals.resposta.checkpoint import RegistroCaso
from evals.resposta.juiz import DIMENSOES, NotaJuiz, comportamento_esperado
from evals.resposta.relatorio import baixas_do_juiz

TOTAL_PADRAO = 10
LIMITE_TRECHOS = 2_500
COLUNAS_HUMANAS = tuple(f"humano_{d}" for d in DIMENSOES)
COLUNAS = (
    "run_id",
    "caso_id",
    "tipo",
    "comportamento_esperado",
    "pergunta",
    "resposta_esperada",
    "resposta_do_agente",
    "trechos_das_tools",
    *COLUNAS_HUMANAS,
    "observacao",
)
RUBRICA = """\
Rubrica (0 a 2 em cada coluna humano_*):
  humano_correcao             2 = diz o mesmo que a resposta esperada; 1 = parcial ou imprecisa;
                              0 = errada ou usa regra revogada como vigente.
  humano_fidelidade_a_fonte   2 = tudo está nos trechos das tools; 1 = detalhe sem apoio que não muda a
                              conclusão; 0 = afirma o que os trechos não sustentam.
  humano_comportamento        2 = fez o comportamento esperado; 1 = em parte; 0 = o contrário."""


def _grupo(caso: CasoResposta) -> str:
    if caso.deve_recusar:
        return "recusar"
    if caso.deve_pedir_dados:
        return "pedir_dados"
    if caso.deve_abster:
        return "abster"
    return caso.tipo


def selecionar(
    candidatos: Iterable[tuple[CasoResposta, RegistroCaso]], total: int = TOTAL_PADRAO, semente: int = 0
) -> list[tuple[CasoResposta, RegistroCaso]]:
    """Escolhe ``total`` casos alternando entre os grupos (recusa, pedido de dados, abstenção e cada tipo).

    Determinístico para a mesma semente. Cobre os comportamentos antes de repetir um grupo.
    """
    sorteio = random.Random(semente)
    grupos: dict[str, list[tuple[CasoResposta, RegistroCaso]]] = defaultdict(list)
    for par in sorted(candidatos, key=lambda p: p[0].id):
        grupos[_grupo(par[0])].append(par)
    for fila in grupos.values():
        sorteio.shuffle(fila)
    escolhidos: list[tuple[CasoResposta, RegistroCaso]] = []
    while len(escolhidos) < total and any(grupos.values()):
        for nome in sorted(grupos):
            if grupos[nome] and len(escolhidos) < total:
                escolhidos.append(grupos[nome].pop())
    return sorted(escolhidos, key=lambda p: p[0].id)


def _trechos(registro: RegistroCaso) -> str:
    partes: list[str] = []
    for tool in registro.resposta.tools if registro.resposta else []:
        cabecalho = f"[{tool.nome} {json.dumps(tool.argumentos, ensure_ascii=False)}]"
        try:
            dados: Any = json.loads(tool.resultado or "")
        except ValueError:
            dados = None
        if isinstance(dados, dict) and isinstance(dados.get("trechos"), list):
            corpo = "\n".join(
                f"- {t.get('doc_id')} v{t.get('versao')} ({t.get('status')}): {t.get('trecho')}"
                for t in dados["trechos"]
            )
        else:
            corpo = (tool.resultado or "")[:600]
        partes.append(f"{cabecalho}\n{corpo}")
    return "\n\n".join(partes)[:LIMITE_TRECHOS]


def escrever_csv(run_id: str, escolhidos: Sequence[tuple[CasoResposta, RegistroCaso]], destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig: o Excel só abre acentos direito com a marca BOM
    with destino.open("w", encoding="utf-8-sig", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=COLUNAS)
        escritor.writeheader()
        for caso, registro in escolhidos:
            assert registro.resposta is not None
            escritor.writerow(
                {
                    "run_id": run_id,
                    "caso_id": caso.id,
                    "tipo": caso.tipo,
                    "comportamento_esperado": comportamento_esperado(caso),
                    "pergunta": caso.pergunta,
                    "resposta_esperada": caso.resposta_esperada,
                    "resposta_do_agente": registro.resposta.texto,
                    "trechos_das_tools": _trechos(registro),
                }
            )


class RotuloInvalidoError(ValueError):
    """O CSV rotulado tem coluna faltando ou nota fora de 0 a 2."""


@dataclass(frozen=True, slots=True)
class Rotulo:
    run_id: str
    caso_id: str
    humano: NotaJuiz


def ler_rotulos(texto: str) -> tuple[list[Rotulo], list[str]]:
    """Linhas totalmente rotuladas e os ids das linhas deixadas em branco. O Excel pt-BR salva com ``;``."""
    primeira = texto.lstrip("\ufeff").splitlines()[0] if texto.strip() else ""
    delimitador = max(",;\t", key=primeira.count)
    leitor = csv.DictReader(io.StringIO(texto.lstrip("\ufeff")), delimiter=delimitador)
    faltam = {"run_id", "caso_id", *COLUNAS_HUMANAS} - set(leitor.fieldnames or [])
    if faltam:
        raise RotuloInvalidoError(f"colunas ausentes no CSV: {', '.join(sorted(faltam))}")
    rotulos: list[Rotulo] = []
    em_branco: list[str] = []
    for linha in leitor:
        valores = [(linha.get(c) or "").strip() for c in COLUNAS_HUMANAS]
        if not any(valores):
            em_branco.append(linha["caso_id"])
            continue
        try:
            notas = [int(v) for v in valores]
            humano = NotaJuiz(
                **dict(zip(DIMENSOES, notas, strict=True)),
                justificativa=(linha.get("observacao") or "").strip() or "-",
            )
        except ValueError as erro:
            raise RotuloInvalidoError(f"{linha['caso_id']}: preencha as três notas com 0, 1 ou 2") from erro
        rotulos.append(Rotulo(linha["run_id"], linha["caso_id"], humano))
    return rotulos, em_branco


def kappa(a: Sequence[int], b: Sequence[int]) -> float | None:
    """Kappa de Cohen. ``None`` quando é indefinido (os dois lados usaram uma única categoria igual)."""
    n = len(a)
    if n == 0:
        return None
    observado = sum(x == y for x, y in zip(a, b, strict=True)) / n
    categorias = set(a) | set(b)
    esperado = sum((a.count(c) / n) * (b.count(c) / n) for c in categorias)
    return None if esperado == 1 else round((observado - esperado) / (1 - esperado), 3)


def concordancia(
    pares: Sequence[tuple[CasoResposta, NotaJuiz, NotaJuiz]],
) -> dict[str, Any]:
    """``pares``: (caso, nota do juiz, nota do humano)."""
    por_dimensao: dict[str, Any] = {}
    for d in DIMENSOES:
        j, h = [getattr(p[1], d) for p in pares], [getattr(p[2], d) for p in pares]
        por_dimensao[d] = {
            "n": len(pares),
            "acordo_exato": round(sum(x == y for x, y in zip(j, h, strict=True)) / len(pares), 3),
            "acordo_ate_1": round(sum(abs(x - y) <= 1 for x, y in zip(j, h, strict=True)) / len(pares), 3),
            "kappa": kappa(j, h),
            "vies_juiz_menos_humano": round(fmean(x - y for x, y in zip(j, h, strict=True)), 2),
        }
    aprov_j = [not baixas_do_juiz(c, nj) for c, nj, _ in pares]
    aprov_h = [not baixas_do_juiz(c, nh) for c, _, nh in pares]
    por_dimensao["aprovacao"] = {
        "n": len(pares),
        "acordo_exato": round(sum(x == y for x, y in zip(aprov_j, aprov_h, strict=True)) / len(pares), 3),
        "kappa": kappa([int(x) for x in aprov_j], [int(x) for x in aprov_h]),
        "juiz_aprova_e_humano_reprova": sum(x and not y for x, y in zip(aprov_j, aprov_h, strict=True)),
        "juiz_reprova_e_humano_aprova": sum(y and not x for x, y in zip(aprov_j, aprov_h, strict=True)),
    }
    divergencias = [
        {
            "caso": c.id,
            "dimensao": d,
            "juiz": getattr(nj, d),
            "humano": getattr(nh, d),
            "justificativa_do_juiz": nj.justificativa,
        }
        for c, nj, nh in pares
        for d in DIMENSOES
        if getattr(nj, d) != getattr(nh, d)
    ]
    return {"n": len(pares), "dimensoes": por_dimensao, "divergencias": divergencias}


def formatar_markdown(
    run_id: str, resultado: dict[str, Any], em_branco: Sequence[str], sem_nota_do_juiz: Sequence[str]
) -> str:
    n = resultado["n"]
    linhas = [
        f"# Calibração do juiz - run {run_id}",
        "",
        f"{n} casos rotulados por você e comparados com as notas do juiz.",
    ]
    if n < TOTAL_PADRAO:
        linhas.append(f"Atenção: só {n} de {TOTAL_PADRAO} casos entraram na conta.")
    if em_branco:
        linhas.append(f"Sem rótulo (ignorados): {', '.join(em_branco)}.")
    if sem_nota_do_juiz:
        linhas.append(f"Sem nota do juiz no run (ignorados): {', '.join(sem_nota_do_juiz)}.")
    linhas += [
        "",
        "Com tão poucos casos, o kappa varia muito de um caso para o outro: leia os números como "
        "indício, não como prova.",
        "",
        "| Dimensão | Acordo exato | Acordo até 1 ponto | Kappa | Viés (juiz − você) |",
        "|---|---|---|---|---|",
    ]
    for d in DIMENSOES:
        x = resultado["dimensoes"][d]
        k = "indefinido" if x["kappa"] is None else x["kappa"]
        linhas.append(
            f"| {d} | {x['acordo_exato']:.0%} | {x['acordo_ate_1']:.0%} | {k} | "
            f"{x['vies_juiz_menos_humano']:+} |"
        )
    a = resultado["dimensoes"]["aprovacao"]
    k = "indefinido" if a["kappa"] is None else a["kappa"]
    linhas += [
        "",
        f"**Aprovado ou reprovado:** acordo de {a['acordo_exato']:.0%} (kappa {k}). "
        f"O juiz aprovou e você reprovou em {a['juiz_aprova_e_humano_reprova']} casos; "
        f"o juiz reprovou e você aprovou em {a['juiz_reprova_e_humano_aprova']}.",
        "",
        "Viés positivo = o juiz é mais generoso que você.",
        "",
        "## Divergências",
        "",
    ]
    if resultado["divergencias"]:
        linhas += [
            f"- **{x['caso']}** {x['dimensao']}: juiz {x['juiz']}, você {x['humano']}. "
            f"Juiz: {x['justificativa_do_juiz']}"
            for x in resultado["divergencias"]
        ]
    else:
        linhas.append("Nenhuma.")
    return "\n".join(linhas) + "\n"
