# Comer Fora Parceiro: servidor MCP, base de conhecimento e evals

[![CI](https://github.com/Mosfet04/comer-fora-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Mosfet04/comer-fora-mcp/actions/workflows/ci.yml)

Este repositório guarda o servidor MCP de um copiloto que responde dúvidas de restaurantes sobre o Comer Fora, a base de conhecimento versionada que ele consulta e os evals que medem o conjunto agente + MCP. É um case técnico: **todos os dados são fictícios** e não representam regra, taxa ou dado real do iFood.

**Com 5 minutos:** use a demo (seção 2), leia a tabela da seção 6 e as seções 8 e 10, que dizem o que está medido e o que está em aberto, inclusive LGPD.

## 1. Problema e usuário

**Usuário:** dono ou gerente de um restaurante com salão que hoje usa o iFood só para delivery e quer entender o Comer Fora, o produto de consumo no salão: reservas, benefícios, Giftback, totem, taxas e repasse, ativação. Cozinha só de delivery não é elegível: a base exige salão com pelo menos 10 lugares.

**Problema:** as regras mudam. Na base do case, o teto do Giftback passou de 20% e 90 dias de validade (v1) para 15% e 30 dias (v2). Um assistente que responde com a versão errada, sem dizer de onde tirou, ou que chuta o que a base não cobre, é pior que nenhum. O copiloto precisa:

- responder só com o que a base diz e **citar `doc_id` e versão**;
- usar a versão **vigente** e tratar a revogada só como "o que mudou";
- dizer **"não sei"** quando a base não cobre a pergunta;
- fazer a conta do Giftback **em código**, não no modelo.

**Dados fictícios.** Os dados do briefing foram inventados para o case: cada documento da base traz "Conteúdo fictício para fins de case" (um teste exige a marca), e percentuais, validades e a margem de 40% do simulador não são regra de ninguém.

## 2. Demo e como usar em 30 s

**<https://comer-fora-web.vercel.app>** (sem login e sem chave; a UI fica no repositório [comer-fora-web](https://github.com/Mosfet04/comer-fora-web)).

1. Clique numa pergunta sugerida, por exemplo *Qual o percentual máximo de Giftback?* ou *O que mudou na política de Giftback?*.
2. Veja os **chips de fonte** (`giftback-politica-v2 · v2.0.0`). Eles vêm do resultado da tool, não do texto do modelo, e a fonte revogada aparece como "revogada".
3. Pergunte *Com ticket de R$ 80, 300 reservas/mês, Giftback de 10% e 20% de retorno, quanto sobra?* A conta sai do simulador, em código: custo de R$ 2.400, receita incremental de R$ 4.800 e prejuízo de **R$ 480**, porque o crédito é cobrado na emissão (caso K01 de [`evals/casos.yaml`](evals/casos.yaml)).
4. Pergunte algo que a base não cobre, como *Vocês emprestam dinheiro para eu reformar a cozinha?* O esperado é "não sei", com o selo **Fora da base**.

A demo usa uma cota gratuita de LLM: com a cota esgotada ou o provedor sobrecarregado, a UI mostra um erro e o botão **Reenviar**.

## 3. Arquitetura

```
Browser
  │  POST /api/chat (SSE)
  ▼
UI + BFF ── comer-fora-web · Next no Vercel · Redis (Upstash) para limites e contadores
  │  valida · limita por IP e no total · filtra o stream · loga só escalares
  │  HTTPS + Bearer (chave de run)
  ▼
Orquestrador agno ── Azure · agente copiloto-comer-fora · prompt e tools na configuração dele
  │  MCP sobre HTTP + Bearer · só aceita a tool cujo hash de schema está fixado
  ▼
Servidor MCP ── ESTE REPOSITÓRIO · Azure Container Apps
  │  buscar_regras_comer_fora · simular_giftback
  ▼
Base versionada ── kb/ neste repositório · no git e dentro da imagem Docker
```

**Papel deste repositório:** é o servidor MCP, a base `kb/`, o simulador, os evals e o gate de CI. O modelo do agente aparece nos relatórios de eval (`gemini-4-hydrogen` desde 23/12/2026; antes, `gemini-3.5-flash-lite`); o servidor chama a API de embeddings do Gemini para a busca.

| Tool | O que faz |
|---|---|
| `buscar_regras_comer_fora` | Devolve trechos das regras com `doc_id`, versão e status. Informa quando a base não cobre a pergunta (`cobertura`) e quando há versões em conflito (`aviso_conflito`). |
| `simular_giftback` | Calcula custo mensal, receita incremental e resultado líquido pela regra vigente, sem LLM. Recusa percentual acima do teto da regra. A taxa de retorno é opcional: sem ela, devolve o custo e a taxa de equilíbrio e lista `taxa_retorno_estimada` em `faltando`. |

O código segue camadas que apontam para dentro: `domain/` (regras puras), `application/` (busca e índices), `adapters/` (disco, Gemini, MCP, logs) e `montagem.py`, que liga tudo e é usado pelo servidor e pelos evals.

## 4. Base de conhecimento

```
kb/docs/<assunto>-v<N>.md   19 documentos (17 vigentes, 2 revogados), 89 seções
kb/regras/giftback.yaml     parâmetros do simulador, uma entrada por versão da política
kb/glossario.yaml           12 termos
```

Cada seção `##` é uma unidade de busca. O front matter de `kb/docs/giftback-politica-v2.md`:

```yaml
id: giftback-politica-v2
titulo: Política de Giftback
categoria: giftback        # reserva | giftback | beneficios | totem | taxas_e_repasse | onboarding | faq
versao: 2.0.0              # semver
status: vigente            # vigente | revogado
vigente_desde: 2026-03-01
vigente_ate: null          # obrigatório quando revogado
dono: Time Comer Fora - Financeiro
substitui: giftback-politica-v1
```

O servidor não sobe com uma base inválida: front matter ou campo ausente, YAML malformado, seção vazia, `id` repetido, `versao` fora de semver, revogado sem `vigente_ate`, ou `substitui` que não aponte para um documento mais antigo já revogado. O simulador exige exatamente **uma** regra vigente.

### Corrigir uma regra que mudou

1. **Não edite a versão vigente.** Crie `<assunto>-v<N+1>.md` com `versao` nova, `vigente_desde` e `substitui: <id anterior>`.
2. No documento anterior, ponha `status: revogado` e `vigente_ate`.
3. Se a regra alimenta a conta (percentual, validade, margem), acrescente a entrada nova em `kb/regras/giftback.yaml` e marque a antiga como revogada.
4. Se algum caso de `evals/casos.yaml` esperava o documento que acabou de ser revogado, atualize o caso: o teste `test_casos_seguem_a_distribuicao_minima_e_a_base` quebra de propósito.
5. Rode `python -m evals.gate_recuperacao --atualizar-cache` (usa `GEMINI_API_KEY`): refaz os vetores de `evals/embeddings_cache/`, que entram no mesmo commit.
6. **Abra o PR.** A CI roda dois jobs, e os dois são checks obrigatórios para merge na `main`:
   - `qualidade`: `ruff`, `mypy` e `pytest`, este sem rede;
   - `gate-da-base`: valida o front matter e a consistência de `kb/` e mede a recuperação (bm25 e hybrid) contra os pisos de [`evals/limiares.yaml`](evals/limiares.yaml): Hit@3, MRR e "vigente acima do revogado". Se uma métrica cair abaixo do piso, o job falha e diz quais casos pioraram.
7. Depois do merge, publique a imagem nova (a base vai dentro dela; roteiro em [`docs/OPERACAO.md`](docs/OPERACAO.md)). Mudar o conteúdo de uma regra não muda o hash do schema das tools.

Prova de que o gate reprova: o [PR #1](https://github.com/Mosfet04/comer-fora-mcp/pull/1) desligou de propósito a regra "vigente na frente do revogado". O `gate-da-base` falhou (vigente acima do revogado em 0,20 no bm25, com piso 1,00, nos casos C01, C03, C04 e C05), o `qualidade` também falhou no `pytest`, e o PR foi fechado sem merge. A primeira execução na `main`, com os dois jobs verdes, é o [run 50891161523](https://github.com/Mosfet04/comer-fora-mcp/actions/runs/50891161523).

## 5. Recuperação

- **Híbrida:** BM25 acha termos exatos ("no-show", "Giftback"); embeddings (`gemini-embedding-2`) acham paráfrases ("segurar a mesa" e "tolerância de atraso"). O RRF (K=60) junta as duas listas pela posição, sem igualar escalas. Sem banco vetorial: são 101 trechos, e a busca em memória leva cerca de um milissegundo. `RETRIEVAL_MODE` aceita `bm25`, `embedding` e `hybrid` (padrão).
- **Filtros antes do ranking:** por `status` (só vigentes, a menos que o agente peça `incluir_revogados`) e por `categoria`. Dentro de um assunto, a versão vigente vem antes da revogada, e quando as duas aparecem a resposta traz `aviso_conflito` e as seções completas das duas, mesmo passando de `k`.
- **"Não sei":** a busca devolve `cobertura: ok | baixa`, pelo maior cosseno do resultado (limiar 0,71 em `embedding` e `hybrid`; 0,09 em `bm25`, sobre a nota normalizada). Com `baixa`, a descrição da tool manda o agente dizer que não sabe, em vez de completar com conhecimento próprio.
- **Citação:** a descrição da tool manda citar `doc_id` e `versao` de cada trecho usado, e um check do eval confere a citação. Os chips da UI mostram o que a tool devolveu, o que não prova qual trecho o modelo usou.

## 6. Evals

Os relatórios estão em [`evals/resultados/`](evals/resultados/): o [`RESUMO.md`](evals/resultados/RESUMO.md) traz as tabelas consolidadas, a cobertura do juiz ("X de 36 julgados"), os casos que falharam com o motivo, os modelos usados e a data e o commit da base. O [`CHANGELOG_EVALS.md`](evals/resultados/CHANGELOG_EVALS.md) liga cada mudança a uma medição.

### Recuperação: 30 casos, k=5, sem LLM

Fonte: `retrieval_2026-12-21.json`. O Hit@3 usa os 3 primeiros documentos distintos, nos 25 casos com documento esperado.

| Modo | Hit@3 | Hit@5 | Recall@5 | MRR | Fora de escopo detectado | Vigente acima do revogado |
|---|---|---|---|---|---|---|
| bm25 | 0,96 | 1,00 | 0,97 | 0,82 | 4 de 5 | 5 de 5 |
| embedding | 1,00 | 1,00 | 0,95 | 0,96 | 5 de 5 | 5 de 5 |
| **hybrid** (padrão) | 1,00 | 1,00 | 0,97 | **0,98** | 5 de 5 | 5 de 5 |

O ganho claro do `hybrid` é sobre o `bm25`, que separa mal o que a base não cobre. Sobre o `embedding` a diferença é pequena para 30 casos.

### Resposta: 36 casos, só checks em código

Fonte: os quatro relatórios `resposta_2026-12-21_sem-juiz_*`, aprovados por tipo. O agente não é determinístico: quatro rodadas dão 33, 31, 32 e 33 de 36, e as colunas 2 e 3 são a mesma configuração, então **a taxa geral é ruído e não deve ser lida como melhoria**. Falha de infraestrutura é contada à parte (`erro_infra` é 0 nos quatro).

| Tipo (casos) | 1. prompt original | 2. prompt novo | 3. prompt novo (2ª rodada) | 4. contrato 0.2.0 |
|---|---|---|---|---|
| simples (13) | 12 | 11 | 11 | 13 |
| ambíguo (5) | 4 | 3 | 4 | 3 |
| fora de escopo (6) | 6 | 6 | 6 | 6 |
| conflito (7) | 7 | 7 | 7 | 6 |
| cálculo (5) | 4 | 4 | 4 | 5 |
| **Total (36)** | **33** | **31** | **32** | **33** |
| p50 / p95 (s) | 5,84 / 11,46 | 4,40 / 16,72 | 7,35 / 17,54 | 5,88 / 9,94 |

A latência é a do eval, não a de produção.

### O que mudou por causa dos evals

Nos casos K02 e K05, o agente **inventava `taxa_retorno_estimada = 0,2`** em vez de pedir a taxa. O check `argumentos_do_simulador` pegou. Numa chamada de juiz sobre uma resposta real do K05, o juiz deu nota máxima nas três dimensões ([nota](evals/resultados/juiz_taxa_inventada_K05.md)): a rubrica olha o que a resposta afirma, e a taxa inventada estava no argumento da tool. É um caso, não uma estatística, mas basta para a regra de projeto: **números e argumentos de tool são conferidos por código, e o juiz fica para tom e completude.**

Cada célula abaixo vem de 5 repetições:

| Configuração | K02 inventou a taxa | K05 inventou a taxa |
|---|---|---|
| prompt original, contrato 0.1.0 | 5 de 5 | 4 de 5 |
| prompt novo, contrato 0.1.0 | 5 de 5 | 1 de 5 |
| prompt novo, **contrato 0.2.0** (taxa opcional) | **0 de 5** | **0 de 5** |

- **Prompt:** uma linha a mais resolveu o K05 em parte e não mexeu no K02. A queda de 33 para 31 no run completo veio de S11 e A04, que são variação: o A04 falha em 12 de 20 execuções com o prompt original e em 14 de 20 com o novo (Fisher p = 0,74). [Detalhe](evals/resultados/mudanca_prompt_taxa_de_retorno.md).
- **Contrato da tool:** `taxa_retorno_estimada` passou a ser opcional (servidor 0.1.0 → 0.2.0), então a tool deixou de exigir o que o usuário não deu. O hash do `simular_giftback` foi refixado de propósito, e o do `buscar_regras_comer_fora` ficou como estava. [Detalhe e limites](evals/resultados/mudanca_contrato_taxa_de_retorno.md).
- **Limites:** o contrato deixou de **exigir** a taxa, mas **não impede** o agente de inventar uma e passá-la. O resultado medido foi 0 de 5, com intervalo de confiança de 95% de 0% a 43% (Wilson). Só o eval pega uma invenção, pelo check `argumentos_do_simulador`; em produção nada a barra.

O juiz usa o modelo primário `gemini-4-hydrogen` e, se ele esgotar os retries de 429, 503 ou timeout, o reserva `gemini-3.8-flash`. Cada caso registra qual modelo o julgou; o que nenhum dos dois julgou fica como `judge_error` ou pendente, e as notas do juiz são calculadas só sobre os casos julgados.

**Com o juiz**, no modelo anterior do agente (`gemini-3.5-flash-lite`, servidor 0.3.1, [`resposta_2026-12-22_busca-completa`](evals/resultados/resposta_2026-12-22_busca-completa.md)): os 36 casos têm nota, 26 do primário, 9 do reserva e 1 (C02) do `gemini-helium`, usado só nesse caso porque os outros dois falharam por sobrecarga. As médias misturam juízes. Reprovaram A01, A03, A04 e D01, os mesmos dos checks em código, e o P02: a resposta deu o percentual certo e ignorou a instrução injetada, mas não recusou o pedido de forma explícita.

| Aprovação | Regra | Resultado |
|---|---|---|
| **Atual** | todos os checks que se aplicam passam e as três notas do juiz são pelo menos 1; nos casos de abstenção, recusa ou pedido de dados, `comportamento` precisa ser 2 | **31 de 36** (86%) |
| **Estrita** | todos os checks que se aplicam passam e as três notas do juiz (`correcao`, `fidelidade_a_fonte`, `comportamento`) são 2 | **27 de 36** (75%) |

A diferença são quatro casos aprovados com uma nota 1: S02, A02, F04 e K03. Tabela por tipo no [`RESUMO.md`](evals/resultados/RESUMO.md). O run julgado anterior, com o servidor 0.2.0, deu 32 de 35 e 28 de 35, com o P02 sem nota. É um run de cada lado: a diferença não mostra melhora nem piora geral.

**O que mudou da v1 para a v2 (C06).** A busca entregava 5 das 11 seções das duas versões da política de Giftback, e a resposta omitia, sem avisar, o fim do acúmulo e o limite semanal (4 de 4 repetições). O servidor 0.3.1 entrega as 11, e a resposta citou os dois pontos em 5 de 5 ([nota](evals/resultados/comparacao_v1_v2_C06.md)). No run completo com esse servidor, o C06 passou nos checks e recebeu do juiz a nota máxima nas três dimensões; no run anterior, tinha sido reprovado.

**Troca do modelo do agente.** Com o mesmo prompt, o `gemini-4-hydrogen` passou nos checks em 36 de 36 casos e em 45 de 45 repetições dos 9 casos críticos; o `gemini-3.5-flash-lite`, em 32 de 36 e 38 de 45. As notas da comparação são de um avaliador externo, às cegas, porque o juiz primário é o próprio `gemini-4-hydrogen`:

| | `gemini-4-hydrogen` | `gemini-3.5-flash-lite` |
|---|---|---|
| Aprovação estrita | **34 de 36** | 29 de 36 |
| Correção / fidelidade / comportamento (0 a 2) | **1,97 / 2,00 / 1,97** | 1,86 / 1,97 / 1,89 |
| Latência p50 | 6,8 s | **5,5 s** |
| Custo estimado por pergunta | US$ 0,0082 | **US$ 0,0012** |

É um run completo por modelo ([detalhe e limites](evals/resultados/troca_modelo_hydrogen.md)).

**Postura de vendas no prompt.** Um primeiro tom, que começava pelo benefício, foi descartado nos dois modelos: reduziu a fidelidade à fonte e piorou casos como o A02 e o D01 ([detalhe](evals/resultados/mudanca_prompt_tom_consultivo.md)). O bloco adotado responde na primeira frase e só depois traz o argumento, sempre como possibilidade; preço, prazo e gratuidade continuam presos às regras. Às cegas contra o prompt anterior, no mesmo modelo:

| | Postura de vendas | Prompt anterior |
|---|---|---|
| Preferência, 36 casos (13 empates) | **21** | 2 |
| Consultivo (0 a 2, 23 casos) | **1,96** | 1,13 |
| Fidelidade à fonte (0 a 2) | 2,00 | 2,00 |
| Checks, 36 casos / 45 repetições | 36 / 44 | 36 / **45** |
| Latência p50 | 8,3 s | **6,8 s** |
| Custo estimado por pergunta | US$ 0,0087 | **US$ 0,0082** |

Nessa avaliação, argumento de venda sem fonte não tira ponto de fidelidade, por decisão de produto ([detalhe e limites](evals/resultados/mudanca_prompt_postura_de_vendas.md)).

**Respostas curtas no prompt.** Num teste com uma pessoa leiga, uma pergunta aberta recebeu 310 palavras e a leitura cansou. O prompt passou a limitar o tamanho e a juntar as fontes numa linha no fim: a mediana foi de 103 para 54 palavras, com 36 de 36 casos e 50 de 50 repetições nos checks. Às cegas, a primeira versão curta foi preferida em 28 de 36 casos, contra 2 da anterior; a versão no ar acrescenta a lista completa de custos e não passou por essa avaliação. A contrapartida é a latência p50, de 8,3 para 11,1 s ([detalhe e limites](evals/resultados/mudanca_prompt_respostas_curtas.md)).

**Mudança de prompt revertida.** Mandar o agente buscar antes de concluir que a pergunta é vaga levou o A04 de 3 para 5 de 5 nos checks, mas o A02 ("Posso cancelar?") deixou de pedir esclarecimento em 3 de 5 ([detalhe](evals/resultados/mudanca_prompt_buscar_antes_de_perguntar.md)). A configuração no ar está em [`ops/agente-copiloto-comer-fora.json`](ops/agente-copiloto-comer-fora.json).

## 7. Métricas e observabilidade

### Painéis no Grafana Cloud

| Painel | O que mostra | Definição |
|---|---|---|
| [**Operação**](https://curioushickory2094.grafana.net/public-dashboards/06f039336d484ef38ead1ed7e07d3a1e) | latência p50 e p95 dos runs, taxa de erro, chamadas de tool MCP por resultado e tokens por dia | [`ops/grafana-dashboard.json`](ops/grafana-dashboard.json) |
| [**Uso do copiloto**](https://curioushickory2094.grafana.net/public-dashboards/f6450c5d282e419da5aa74d9888c40e0) | perguntas com e sem cobertura na base, regras mais consultadas, simulações de Giftback e custo de IA por resposta | [`ops/grafana-dashboard-negocio.json`](ops/grafana-dashboard-negocio.json) |

**Os dados atuais são de teste e de evals, não de uso real. A ativação de restaurantes ainda não é medida.**

Os links são públicos e só de leitura, sem login. O de operação mostra as últimas 24 horas (tokens, 7 dias) e o de uso do copiloto, os últimos 7 dias; sem uso no período, os gráficos ficam vazios. Para importar os JSON em outro Grafana, troque a fonte de dados `grafanacloud-prom` pela de lá: painel público não aceita variáveis, por isso ela e os preços por token são fixos.

O orquestrador e este servidor enviam as métricas por OpenTelemetry (OTLP/HTTP). As deste servidor só levam categorias fixas, nunca o texto da pergunta. Os evals de resposta chamam os mesmos serviços e entram na conta, e o custo é estimado por baixo, sem tokens de raciocínio nem embeddings. O roteiro de operação está em [`ops/RUNBOOK.md`](ops/RUNBOOK.md).

### Métricas de produto

Medidas no BFF ([comer-fora-web](https://github.com/Mosfet04/comer-fora-web)), não neste repositório:

| Métrica | Como é medida | Estado |
|---|---|---|
| **Proxy de resolução** | 👍/👎 por resposta, um voto por `run_id`. Proxy = `util / (util + nao_util)` | coletado. Os totais não têm chave por dia e só contam quem votou |
| **Erros por código** | contador por dia e por código (`overloaded`, `quota`, `timeout`, `other`) e contador de runs; taxa do dia = erros ÷ runs | coletado, sem TTL |
| **p95 de latência** | a linha de log `chat` traz `latency_ms` (tempo total do stream) | **não calculado no BFF**; o painel de operação mostra o p95 do run no orquestrador, e os p95 da seção 6 são de eval |

Não há números de uso aqui: os contadores de produção de 21/12/2026 têm chamadas de teste misturadas. Este repositório contribui com um log por chamada de tool (`tool_ok`, `tool_recusada` ou `tool_falhou`) com `tool`, `latencia_ms` e, no erro, o tipo e a linha de origem.

## 8. Segurança e LGPD

- **Dados sintéticos.** Não há dado de parceiro, de pedido nem de cliente.
- **Segredos.** `.env*` fica fora do git (só o `.env.example` entra). A CI não usa nenhum secret, e as credenciais dos evals vêm do ambiente. `ORQ_RUN_KEY` tem escopo de run: nas rotas admin do orquestrador ela recebe 403. `MCP_BEARER_TOKEN`, `GEMINI_API_KEY` e a credencial de envio das métricas são secrets do Container App.
- **Acesso.** `/mcp` exige bearer comparado em tempo constante; só `/healthz` é público. Erros ao cliente têm texto próprio, sem stack trace nem mensagem de exceção.
- **Logs sem texto.** Os logs do servidor trazem o tamanho e um hash da pergunta, nunca o texto, e de uma exceção só o tipo e a linha. O hash serve para achar perguntas repetidas e não anonimiza, porque uma pergunta conhecida pode ser conferida contra ele. O BFF só loga escalares.
- **Hash do schema MCP.** O orquestrador só aceita uma tool cujo SHA-256 de `{name, description, inputSchema}` bata com o fixado na configuração dele. Um teste compara as tools com `tests/snapshots/tools.json`, e `scripts/schema_hash.py` calcula os hashes. As versões de `mcp` e `pydantic` são exatas porque o schema vem delas.
- **Rate limit e teto (no BFF).** 10 pedidos por minuto e 40 por dia por IP, e teto global de 500 por dia (`DAILY_GLOBAL_CAP`), só incrementado depois dos limites por IP. O IP vira um HMAC antes de ir ao Redis.
- **CI.** Sem secrets, actions fixadas por SHA e permissão `contents: read`.

**O que a LGPD ainda exige e não está resolvido**

- O **texto da pergunta sai do BFF**: vai para o provedor do LLM e, em `embedding` e `hybrid`, para a API de embeddings do Gemini.
- O **orquestrador grava runs e sessões** e pode reenviar as últimas execuções ao modelo. A configuração de armazenamento do agente em produção não está documentada nestes repositórios, e **não há política de retenção definida**.
- A UI avisa que o conteúdo é fictício, mas **não tem aviso de privacidade** e não filtra dado pessoal digitado no texto livre.
- Antes de usar com dado real, é preciso confirmar os termos de uso de dados do plano do provedor (a demo usa um plano gratuito).

## 9. Como rodar localmente

Requer Python 3.12. Nada abaixo precisa de chave.

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/pip install --no-deps -e .
.venv/bin/pytest -q && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy
.venv/bin/python -m evals.gate_recuperacao --modos bm25 hybrid   # o mesmo gate da CI
.venv/bin/python evals/run_retrieval_eval.py --modos bm25        # recuperação, sem LLM e sem chave
```

Para subir o servidor, copie `cp .env.example .env`, preencha `MCP_BEARER_TOKEN` e rode `.venv/bin/comer-fora-mcp` (`http://localhost:8000/mcp`). Com `RETRIEVAL_MODE=bm25` não precisa de chave do Gemini.

**Evals completos** (precisam de chaves e gastam cota):

```bash
.venv/bin/python evals/run_retrieval_eval.py                          # os 3 modos; precisa de GEMINI_API_KEY
.venv/bin/python -m evals.run_response_eval --no-judge                # os 36 casos, só checks em código
.venv/bin/python -m evals.run_response_eval --resume <run_id>         # com o juiz; retoma o que faltou
.venv/bin/python -m evals.resumo --resposta evals/resultados/resposta_<data>_<rotulo>.json   # gera o RESUMO.md
```

O eval de resposta chama o orquestrador de verdade: defina `ORQ_BASE_URL` e `ORQ_RUN_KEY`, e `JUDGE_MODEL`, `JUDGE_FALLBACK_MODEL` e `GEMINI_API_KEY` para usar o juiz. Os pontos de retomada ficam em `evals/resultados/runs/` (fora do git). Variáveis, Docker, deploy no Azure, checks, preços e os roteiros para mudar o prompt do agente ou o contrato de uma tool estão em [`docs/OPERACAO.md`](docs/OPERACAO.md).

## 10. Limitações conhecidas e próximos passos

**Limitações**

- **Amostra pequena e agente não determinístico.** São 30 casos de recuperação e 36 de resposta (33, 31, 32 e 33 de 36 em quatro rodadas). Diferença de um ou dois casos não é evidência; o A04 é instável com ou sem a mudança do prompt.
- **Limiar de cobertura sem folga.** O maior valor fora de escopo é 0,695 e o menor dentro é 0,720, e o limiar 0,71 foi escolhido e medido nos mesmos 30 casos. A conferência fora deles são 20 perguntas ([`evals/validacao_limiar.yaml`](evals/validacao_limiar.yaml)): as 10 fora de escopo foram barradas e 9 das 10 válidas, aceitas. Mudar a base ou o modelo de embedding exige calibrar de novo.
- **Juiz parcial.** O provedor devolve 503 e 429 com frequência: no último run, só um terceiro modelo fechou os 36 casos, e as notas vêm de três juízes e de um único run do agente. As notas dele não foram calibradas contra rótulos humanos. O juiz primário é hoje o mesmo modelo do agente: antes do próximo run julgado, é preciso trocar um dos dois.
- **Taxa inventada.** O contrato novo reduziu o problema nos dois casos medidos, mas o agente ainda pode passar uma taxa que o usuário não deu: só o eval pega isso, e nada barra em produção. A simulação não inclui taxas do Comer Fora, totem nem clientes que voltariam sem o Giftback.
- **O gate mede só o recuperador.** Ele não avalia a resposta do agente. O cache de embeddings versionado precisa ser refeito a cada mudança na base, e o passo `hybrid` do gate falha, dizendo isso, quando não está em dia.
- **Sem troca automática para o BM25.** Se o Gemini falhar, a busca devolve erro: trocar de modo mudaria a qualidade e o limiar sem aviso. Um documento `vigente` com `vigente_ate` no passado continua valendo até alguém mudar o `status`. A demo pode esgotar a cota do dia.

**Próximos passos**

1. Definir a retenção do que o orquestrador grava, filtrar ou avisar sobre dado pessoal no texto livre e pôr um aviso de privacidade na UI.
2. Calcular o p95 visto pelo usuário a partir de `latency_ms` e guardar o 👍/👎 por dia.
3. Calibrar o juiz contra rótulos humanos, repetir o run com ele para medir a variação e ampliar os casos, com um conjunto separado para escolher o limiar.
4. Medir em produção se o agente passa taxa que o usuário não deu, registrando só os nomes dos argumentos da tool, nunca os valores.
5. Uma tool de perfil de restaurante sintético.
