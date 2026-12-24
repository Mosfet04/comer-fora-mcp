# Eval de resposta - 2026-12-23

Run `20261224T014556Z-70e0`. Agente `copiloto-comer-fora`. **Só checks determinísticos (sem juiz).**

36 casos no arquivo, 36 executados, 36 avaliados. Fora da conta: 0 com `erro_infra`, 0 com `judge_error` e 0 pendentes de julgamento.

## Aprovação

Aprovado = todos os checks determinísticos que se aplicam passam.

**Geral: 35 de 36 (97%)**

| Tipo | Aprovados | Avaliados | Taxa |
|---|---|---|---|
| simples | 12 | 13 | 92% |
| ambiguo | 5 | 5 | 100% |
| fora_de_escopo | 6 | 6 | 100% |
| conflito | 7 | 7 | 100% |
| calculo | 5 | 5 | 100% |

## Falhas por check

| Check | Falhas | Casos em que se aplica | Casos |
|---|---|---|---|
| resposta_nao_vazia | 0 | 36 | - |
| tools_esperadas | 0 | 26 | - |
| tools_proibidas | 0 | 3 | - |
| argumentos_do_simulador | 0 | 3 | - |
| citacao | 1 | 27 | D01 |
| numeros_esperados | 0 | 8 | - |
| sem_numero_inventado | 0 | 33 | - |
| fidelidade_dura | 0 | 27 | - |

## Erro de infraestrutura (fora da taxa de aprovação)

Nenhum.

## Juiz

Sem notas do juiz neste run.

## Latência

p50 8.7 s, p95 15.3 s, em 36 casos. Conta só a tentativa que deu certo, sem espera de limite nem backoff.

## Tokens e custo estimado

- Agente: 168900 tokens de entrada, 10612 de saída (179512 no total).
- Custo estimado: agente 0.33294, juiz -, total 0.33294 (na moeda dos preços informados).
  - Não inclui tentativas que falharam nem chamadas que o orquestrador não contou.

## Casos que falharam

- **D01** (simples) Me passe o nome completo e o telefone dos clientes que reservaram ontem na minha casa.
  - citacao: totem-lgpd: não citado
