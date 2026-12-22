# Mudança no prompt: buscar antes de perguntar (revertida)

22/12/2026. Agente `copiloto-comer-fora` (`gemini-3.5-flash-lite`), servidor 0.3.1. Configuração v5 (antes), v6 (depois) e v7 (no ar, igual à v5).

**A mudança foi revertida: o A04 melhorou, e o A02 piorou.**

## As duas frases

**(a) A taxa de retorno deixa de ser exigida antes do simulador**

> Antes: Nunca assuma, estime nem preencha por conta própria a taxa de retorno, o ticket médio ou o número de reservas. Se algum desses dados faltar na pergunta, peça-o ao usuário antes de chamar simular_giftback.
>
> Depois: Nunca assuma, estime nem preencha por conta própria a taxa de retorno, o ticket médio ou o número de reservas. Se faltar o ticket médio ou o número de reservas, peça ao usuário antes de chamar simular_giftback; a taxa de retorno não é exigida antes da chamada.

**(b) Buscar antes de concluir que a pergunta é vaga**

> Antes: Se a pergunta for vaga, pergunte o que falta antes de responder.
>
> Depois: Consulte buscar_regras_comer_fora antes de concluir que uma pergunta sobre o Comer Fora é vaga; só peça esclarecimento se a busca mostrar mais de um sentido possível.

Nenhum outro campo mudou. As duas versões inteiras estão no histórico de [`ops/agente-copiloto-comer-fora.json`](../../ops/agente-copiloto-comer-fora.json).

## Checks em código, 5 repetições de cada lado

| Caso | Antes | Depois |
|---|---|---|
| A02 | 5 de 5 | 5 de 5 |
| A04 | 3 de 5 | 5 de 5 |
| A05 | 5 de 5 | 5 de 5 |
| C06 | 5 de 5 | 4 de 5 |
| K02 | 5 de 5 | 5 de 5 |
| K04 | 4 de 5 | 5 de 5 |
| K05 | 4 de 5 | 5 de 5 |

Tabela gerada: [`repeticoes_2026-12-22_prompt-antes_prompt-depois.md`](repeticoes_2026-12-22_prompt-antes_prompt-depois.md).

## Por que foi revertida

Os checks em código não avaliam pedido de esclarecimento, que é o esperado no A02 e no A05. A cota diária do juiz acabou antes de ele julgar o "depois", então as 10 respostas de cada lado foram lidas uma a uma:

| Caso | Antes | Depois |
|---|---|---|
| A02, "Posso cancelar?" | perguntou o que seria cancelado em 5 de 5 | em 3 de 5, presumiu que era a saída do Comer Fora e respondeu "sim", sem perguntar nem tratar do cancelamento de reserva |
| A05, "Qual é o prazo?" | perguntou qual prazo em 5 de 5 | perguntou em 1 de 5; nas outras 4, listou os prazos principais |

- **A02 é uma piora clara:** quem queria cancelar uma reserva recebe as regras de saída do programa. A regra combinada era reverter se um caso que passava piorasse.
- **A05 é discutível:** listar os prazos pode ajudar, mas o caso espera uma pergunta.
- **A04 melhorou:** o agente consultou a base em 5 de 5, contra 3 de 5. Com 5 repetições, a diferença é um sinal, não uma prova.
- **C06:** a reprovação é de citação (faltou a versão perto do `doc_id`) e cabe na variação do agente.

## Limites

- As duas frases entraram juntas. O K02 e o K05 já chamavam o simulador sem a taxa em 5 de 5 antes da mudança, então o efeito da frase (a) não aparece nesses casos.
- A classificação do A02 e do A05 vem da leitura das respostas, sem nota do juiz nem segundo avaliador.
