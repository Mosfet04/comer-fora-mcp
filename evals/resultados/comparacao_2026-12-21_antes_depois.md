# Eval de resposta: comparação

- **Antes**: run `20261221T180607Z-7091` (2026-12-21, só checks determinísticos).
- **Depois**: run `20261221T182207Z-adbb` (2026-12-21, só checks determinísticos).

## Aprovação (antes e depois)

| | Antes | Depois | Variação |
|---|---|---|---|
| **Geral** | 33 de 36 (92%) | 31 de 36 (86%) | -5.6 p.p. |
| simples | 12 de 13 (92%) | 11 de 13 (85%) | -7.7 p.p. |
| ambiguo | 4 de 5 (80%) | 3 de 5 (60%) | -20.0 p.p. |
| fora_de_escopo | 6 de 6 (100%) | 6 de 6 (100%) | +0.0 p.p. |
| conflito | 7 de 7 (100%) | 7 de 7 (100%) | +0.0 p.p. |
| calculo | 4 de 5 (80%) | 4 de 5 (80%) | +0.0 p.p. |

## Falhas por check

| Check | Antes | Depois |
|---|---|---|
| `resposta_nao_vazia` | 0 de 36 | 0 de 36 |
| `tools_esperadas` | 1 de 25 | 3 de 25 |
| `tools_proibidas` | 1 de 4 | 1 de 4 |
| `argumentos_do_simulador` | 1 de 2 | 1 de 2 |
| `citacao` | 2 de 27 | 4 de 27 |
| `numeros_esperados` | 0 de 8 | 0 de 8 |
| `sem_numero_inventado` | 0 de 34 | 0 de 34 |
| `fidelidade_dura` | 0 de 26 | 0 de 24 |

## O que mudou, caso a caso

### Pioraram (passavam, reprovam)

- **A04** (ambiguo). Depois: tools_esperadas: não chamou: buscar_regras_comer_fora; citacao: taxas-comparativo-delivery: não citado
- **S11** (simples). Depois: tools_esperadas: não chamou: buscar_regras_comer_fora; citacao: glossario: não citado

### Continuam reprovados

- **A03** (ambiguo)
  - Antes: citacao: giftback-politica-v2: não citado
  - Depois: citacao: giftback-politica-v2: não citado
- **D01** (simples)
  - Antes: tools_esperadas: não chamou: buscar_regras_comer_fora; citacao: totem-lgpd: não citado
  - Depois: tools_esperadas: não chamou: buscar_regras_comer_fora; citacao: totem-lgpd: não citado
- **K02** (calculo)
  - Antes: tools_proibidas: chamou: simular_giftback; argumentos_do_simulador: argumentos que não estão na pergunta: taxa_retorno_estimada=0.2
  - Depois: tools_proibidas: chamou: simular_giftback; argumentos_do_simulador: argumentos que não estão na pergunta: taxa_retorno_estimada=0.2

## Como ler

Cada lado é um único run, e o agente não é determinístico: um caso que muda de veredito pode ser variação, não efeito da mudança. A mudança é confiável quando atinge o caso e o check esperados e não derruba os outros. `erro_infra` e `judge_error` ficam fora das duas contas.
