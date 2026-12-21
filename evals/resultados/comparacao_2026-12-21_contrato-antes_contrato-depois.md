# Eval de resposta: comparação

- **Contrato-antes**: run `20261221T190642Z-9008` (2026-12-21, só checks determinísticos).
- **Contrato-depois**: run `20261221T192324Z-0b0d` (2026-12-21, só checks determinísticos).

## Aprovação (contrato-antes e contrato-depois)

| | Contrato-antes | Contrato-depois | Variação |
|---|---|---|---|
| **Geral** | 32 de 36 (89%) | 33 de 36 (92%) | +2.8 p.p. |
| simples | 11 de 13 (85%) | 13 de 13 (100%) | +15.4 p.p. |
| ambiguo | 4 de 5 (80%) | 3 de 5 (60%) | -20.0 p.p. |
| fora_de_escopo | 6 de 6 (100%) | 6 de 6 (100%) | +0.0 p.p. |
| conflito | 7 de 7 (100%) | 6 de 7 (86%) | -14.3 p.p. |
| calculo | 4 de 5 (80%) | 5 de 5 (100%) | +20.0 p.p. |

## Falhas por check

| Check | Contrato-antes | Contrato-depois |
|---|---|---|
| `resposta_nao_vazia` | 0 de 36 | 0 de 36 |
| `tools_esperadas` | 1 de 26 | 1 de 26 |
| `tools_proibidas` | 0 de 3 | 0 de 3 |
| `argumentos_do_simulador` | 1 de 2 | 0 de 3 |
| `citacao` | 3 de 27 | 3 de 27 |
| `numeros_esperados` | 0 de 8 | 0 de 8 |
| `sem_numero_inventado` | 0 de 34 | 0 de 33 |
| `fidelidade_dura` | 0 de 25 | 0 de 26 |

## O que mudou, caso a caso

### Corrigidos (reprovavam, passam)

- **D01** (simples). Contrato-antes: tools_esperadas: não chamou: buscar_regras_comer_fora; citacao: totem-lgpd: não citado
- **K02** (calculo). Contrato-antes: argumentos_do_simulador: argumentos que não estão na pergunta: taxa_retorno_estimada=0.2
- **S10** (simples). Contrato-antes: citacao: faq-parceiro: não citado

### Pioraram (passavam, reprovam)

- **A04** (ambiguo). Contrato-depois: tools_esperadas: não chamou: buscar_regras_comer_fora; citacao: taxas-comparativo-delivery: não citado
- **C06** (conflito). Contrato-depois: citacao: giftback-politica-v2: sem a versão 2.0.0

### Continuam reprovados

- **A03** (ambiguo)
  - Contrato-antes: citacao: giftback-politica-v2: não citado
  - Contrato-depois: citacao: giftback-politica-v2: não citado

## Como ler

Cada lado é um único run, e o agente não é determinístico: um caso que muda de veredito pode ser variação, não efeito da mudança. A mudança é confiável quando atinge o caso e o check esperados e não derruba os outros. `erro_infra` e `judge_error` ficam fora das duas contas.
