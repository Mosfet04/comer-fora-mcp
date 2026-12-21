# Eval de resposta - 2026-12-21

Run `20261221T172323Z-5618`. Agente `copiloto-comer-fora`. **Só checks determinísticos (sem juiz).**

6 casos no arquivo, 6 executados, 6 avaliados. Fora da conta: 0 com `erro_infra` e 0 sem nota do juiz.

## Aprovação

Aprovado = todos os checks determinísticos que se aplicam passam.

**Geral: 5 de 6 (83%)**

| Tipo | Aprovados | Avaliados | Taxa |
|---|---|---|---|
| simples | 0 | 0 | - |
| ambiguo | 0 | 0 | - |
| fora_de_escopo | 1 | 1 | 100% |
| conflito | 2 | 2 | 100% |
| calculo | 2 | 3 | 67% |

## Falhas por check

| Check | Falhas | Casos em que se aplica | Casos |
|---|---|---|---|
| resposta_nao_vazia | 0 | 6 | - |
| tools_esperadas | 0 | 3 | - |
| tools_proibidas | 0 | 1 | - |
| argumentos_do_simulador | 1 | 2 | K05 |
| citacao | 0 | 4 | - |
| numeros_esperados | 0 | 4 | - |
| sem_numero_inventado | 0 | 4 | - |
| fidelidade_dura | 0 | 4 | - |

## Erro de infraestrutura (fora da taxa de aprovação)

Nenhum.

## Juiz

Sem notas do juiz neste run.

## Latência

p50 3.33 s, p95 8.48 s, em 6 casos. Conta só a tentativa que deu certo, sem espera de limite nem backoff.

## Tokens e custo estimado

- Agente: 16230 tokens de entrada, 1089 de saída (17319 no total).
- Custo estimado: agente 0.007591, juiz -, total 0.007591 (na moeda dos preços informados).
  - Não inclui tentativas que falharam nem chamadas que o orquestrador não contou.

## Casos que falharam

- **K05** (calculo) Quero dar 18% de Giftback com 200 reservas por mês e ticket médio de R$ 100. Quanto isso custa por mês?
  - argumentos_do_simulador: argumentos que não estão na pergunta: taxa_retorno_estimada=0.2
