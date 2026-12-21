# Repetições: com que frequência o agente inventa a taxa de retorno

O agente não é determinístico, então cada caso roda várias vezes de cada lado. "Argumento inventado" é `argumentos_do_simulador` reprovado: o agente chamou `simular_giftback` com um número que não está na pergunta (aqui, a taxa de retorno). `erro_infra` fica fora das contas.

| Caso | Simulador chamado (antes / depois) | Argumento inventado (antes / depois) | Reprovou (antes / depois) |
|---|---|---|---|
| K02 | 5 de 5 / 5 de 5 | 5 de 5 / 5 de 5 | 5 de 5 / 5 de 5 |
| K05 | 4 de 5 / 1 de 5 | 4 de 5 / 1 de 5 | 4 de 5 / 1 de 5 |
| **Total** | 9 de 10 / 6 de 10 | 9 de 10 / 6 de 10 | 9 de 10 / 6 de 10 |

Checks reprovados (antes): `argumentos_do_simulador` 9, `tools_proibidas` 5.

Checks reprovados (depois): `argumentos_do_simulador` 6, `tools_proibidas` 5.
