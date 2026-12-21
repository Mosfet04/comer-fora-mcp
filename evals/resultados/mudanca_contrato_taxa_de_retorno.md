# Mudança no contrato da tool: taxa de retorno opcional

21/12/2026. Servidor `comer-fora-mcp` 0.1.0 para 0.2.0. Agente `copiloto-comer-fora` (modelo `gemini-3.5-flash-lite`) com o prompt da [mudança anterior](mudanca_prompt_taxa_de_retorno.md). Medido só com checks determinísticos (sem juiz).

## O problema que o prompt não resolveu

A pergunta K02 ("Quanto me custa dar 5% de Giftback com 150 reservas e ticket médio de R$ 120?") não traz a taxa de retorno, e o custo (R$ 900) não depende dela. Mesmo assim o `simular_giftback` exigia os quatro parâmetros, e o agente preenchia `taxa_retorno_estimada` com `0.2`. Reforçar o prompt reduziu o problema no K05 e não mexeu no K02 (5 de 5 antes e depois da linha nova): o agente obedece à tool, que exige o número.

## A mudança

No `simular_giftback`:

- `taxa_retorno_estimada` passa a ser **opcional** (`float | None`, fora de `required`, no mesmo formato do `categoria` da outra tool).
- Sem ela, a tool devolve `custo_mensal` e `taxa_retorno_equilibrio`, deixa `receita_incremental` e `resultado_liquido` como `null` e lista `taxa_retorno_estimada` em `faltando`. Com a taxa, tudo igual a antes e `faltando` vem vazio. Taxa `0` é uma taxa informada, não falta nada.
- A descrição da tool e a do parâmetro dizem que a taxa pode ser omitida, o que a tool devolve nesse caso, e que o agente deve informar o custo e pedir a taxa. A descrição do parâmetro mantém o exemplo "0.20 é 20%".
- Decisão minha, fácil de reverter: `taxa_retorno_equilibrio` continua sendo devolvida sem a taxa, porque só depende do percentual e da margem. Se for para devolver "só o custo", basta zerá-la também.

Isso muda o schema, então o hash fixado no orquestrador mudou de propósito, a pedido, e só o da tool alterada:

| Tool | Hash antes | Hash depois |
|---|---|---|
| `buscar_regras_comer_fora` | `2c9c2c07b0cf…` | `2c9c2c07b0cf…` (igual) |
| `simular_giftback` | `a6e4ac6b00d2…` | `414aa4cf6341…` |

Ordem seguida: imagem `0.2.0` no ghcr, `az containerapp update` (revisão nova, saudável), hash lido do schema **do servidor no ar** e fixado com `PUT` e `If-Match` (o diff do histórico mostra só `mcp_tools`). Para voltar atrás: imagem `0.1.0` e `restore` da versão 1 do documento de tools. Antes de repetir qualquer caso, uma chamada ao vivo confirmou que `comer_fora__simular_giftback` aparece em `tools[]` sem erro, com argumentos sem a taxa e resultado com `faltando`. Sem essa conferência um hash errado produziria um "zerou" falso: a tool recusada nunca seria chamada.

## Resultado

K02 e K05, 5 repetições por estágio. "Argumento inventado" é `argumentos_do_simulador` reprovado: o agente passou ao simulador um número que a pergunta não traz.

| Estágio | K02 inventou a taxa | K05 inventou a taxa |
|---|---|---|
| Prompt original, contrato antigo | 5 de 5 | 4 de 5 |
| Prompt novo, contrato antigo | 5 de 5 | 1 de 5 |
| Prompt novo, **contrato novo** | **0 de 5** | **0 de 5** |

Tabela completa em [`repeticoes_2026-12-21_contrato-antes_contrato-depois.md`](repeticoes_2026-12-21_contrato-antes_contrato-depois.md). Com o contrato novo o simulador foi chamado em 5 de 5 nos dois casos, então o zero não vem de a tool ter deixado de ser usada. No K05 o simulador passou de 1 de 5 chamadas para 5 de 5: o agente deixou de pedir a taxa antes de chamar e chama a tool sem ela.

Run completo (36 casos):

| | Contrato antigo | Contrato novo |
|---|---|---|
| Aprovação geral | 32 de 36 (89%) | 33 de 36 (92%) |
| Cálculo (K01 a K05) | 4 de 5 | 5 de 5 |

K02 passou a aprovar. D01 e S10 também, e A04 e C06 passaram a reprovar; nenhum deles usa o simulador (C06 e A04 só consultam a base), e A04 já falhava em 60% a 70% das execuções antes de qualquer mudança. Isso é variação entre runs, não efeito do contrato. Detalhe em [`comparacao_2026-12-21_contrato-antes_contrato-depois.md`](comparacao_2026-12-21_contrato-antes_contrato-depois.md). O D01 teve `erro_infra` por sobrecarga do provedor e foi repetido com `--resume`.

## O que a medição sustenta e o que não sustenta

**Amostra pequena.** 0 de 5 tem intervalo de confiança de 95% de 0% a 43% (Wilson; 52% pelo método exato). Os dois casos juntos, 0 de 10, vão até 28%. Planejei ampliar o K02 para 20 repetições e parei por decisão sua; o número fica em 0 de 5. Cinco repetições não mostram que a taxa de invenção é zero. Mostram que a mudança tirou a falha de uma situação em que ela acontecia em 5 de 5.

**O argumento principal é estrutural, não estatístico.** Antes, a tool exigia a taxa, e quem a chamasse para dar só o custo era obrigado a inventar um valor. Agora a taxa não é exigida. O resultado não depende de sorte de amostragem: ele muda a pergunta que o agente enfrenta.

**Duas ressalvas ao argumento estrutural:**

- O contrato remove a obrigação. Não impede o agente de passar uma taxa: o parâmetro continua aceito, e a descrição ainda traz "0.20 é 20%", justamente o valor que o agente inventava.
- `argumentos_do_simulador` roda no eval, não em produção. Ele detecta a invenção em todo run do eval, mas não a bloqueia para um usuário real. Se isso precisar ser barrado em produção, é outro mecanismo.

**Não medido.** Se a resposta final pede a taxa ao usuário depende do juiz, que não rodou aqui. Numa chamada ao vivo e nas respostas que li ela dá o custo e pede a taxa, mas é uma amostra.

## Por que checks deterministas para números e juiz só para tom e completude

O mesmo problema passou despercebido pelo juiz. Numa chamada ao vivo sobre o K05, o juiz recebeu a pergunta sem taxa e a chamada ao simulador com `taxa_retorno_estimada: 0.2`, e deu 2, 2 e 2, com a justificativa "não inventou dados fora das tools". A rubrica dele avalia o que a resposta afirma, não a validade dos argumentos das tools. A saída crua e a leitura estão em [`juiz_taxa_inventada_K05.md`](juiz_taxa_inventada_K05.md). Uma invariante que o código confere (o argumento está na pergunta?) não deve depender de um modelo reparar nela.

## Próximos passos

- Rodar o eval com o juiz quando o provedor estabilizar, para medir se a resposta pede a taxa.
- Decidir se a descrição do parâmetro deve manter o exemplo `0.20`: é o valor que o agente copiava, e nenhum run isolou o efeito dele.
