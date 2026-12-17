# Assistente de consulta em cascata e avaliação cega do roteador, explicados pelo autor

Como usar este arquivo: em cada pergunta há um **Entendendo** (orientação curta), um **Onde ver** e um espaço **Minha explicação**. Leia a orientação, confira nos arquivos indicados e escreva a resposta com as suas palavras, como se explicasse para um colega numa entrevista. Quando conseguir explicar sem olhar a orientação, apague os blocos "Entendendo".

---

## 1. Por que uma cascata de especialistas pequenos e não um modelo grande que escreve SQL?

> **Entendendo:** em saúde suplementar, responder perguntas em linguagem natural precisa conviver com quatro restrições simultâneas: custo zero e nenhum envio de perguntas ou esquemas para serviços externos, execução local em CPU comum sem GPU, latência baixa (na casa de dezenas de milissegundos sem reescrita generativa) e tolerância zero para junções erradas, colunas inventadas ou leitura fora da camada agregada. Um modelo grande remoto viola o isolamento e introduz custo e dependência de rede; um modelo pequeno local gerando SQL livre (`text-to-SQL`) em CPU demora segundos e erra com frequência filtros, agrupamentos e cruzamentos. Na arquitetura em cascata, a tarefa é dividida em etapas simples e determinísticas — filtro de dado pessoal, validação de escopo e extração de parâmetros, identificação da intenção e roteamento por confiança, execução parametrizada no PostgreSQL como `app_ai` (`role_ai_readonly`), resposta por modelo de frase e gravação de auditoria com latência por etapa. Nenhuma etapa escreve SQL: o código apenas escolhe uma das onze consultas previamente homologadas em `governance/approved_queries.yaml` (todas já validadas pelo `sql_guard` em teste automatizado e restritas às views de `gold_analytics`, que suprimem células com menos de 5 beneficiários distintos). Troca-se a promessa aberta de aceitar SQL improvisado pela previsibilidade de um catálogo auditável e governado por revisão de código.
>
> **Onde ver:** `docs/ADR-002_cascata_especialistas_ia_local.md`, `src/shield/gateway.py`, `governance/approved_queries.yaml` e `tests/unit/test_assistente.py`.

**Minha explicação:**

_(escreva aqui)_

---

## 2. Por que o filtro de dado pessoal vem antes de tudo, e por que a auditoria grava a pergunta sanitizada?

> **Entendendo:** o assistente opera exclusivamente sobre agregados estatísticos; por isso, qualquer tentativa de enviar ou solicitar dados individuais precisa ser cortada na porta de entrada (`BLOCKED_PII`), antes de acionar extração de parâmetros, roteador, cache ou conexão de leitura `app_ai` no banco. O primeiro especialista (`pii_filter.verificar`) bloqueia tanto perguntas que **contêm** dado pessoal — e-mail, telefone, Cartão Nacional de Saúde (CNS) ou CPF com dígitos verificadores matematicamente válidos via `validate-docbr` (para não confundir anos como `2026` ou sequências numéricas arbitrárias de 11 dígitos com um documento real) — quanto perguntas que **pedem** informação individual mesmo sem trazer nenhum dado na frase, como listagens de pacientes, nomes, endereços, prontuários ou consulta a uma guia específica (`G00000123`). Ao mesmo tempo, a governança exige que toda requisição, inclusive a bloqueada, gere rastro em `gov_audit.ai_audit_log` por meio do usuário `app_audit` (que só tem permissão de inserir e ler registros, sem `UPDATE`, `DELETE` ou `TRUNCATE`). Se o log gravasse o texto bruto digitado, um CPF ou telefone colado por engano no chat ficaria eternizado em texto claro numa tabela imutável de auditoria, criando um novo foco de exposição de dados pessoais sob a LGPD. Por isso o filtro substitui cada padrão detectado por marcadores (`[CPF]`, `[CNS]`, `[EMAIL]`, `[TELEFONE]`) e entrega ao registrador apenas `pergunta_sanitizada`.
>
> **Onde ver:** `src/shield/pii_filter.py`, `src/shield/gateway.py`, `src/shield/auditoria.py`, `tests/unit/test_assistente.py` e `tests/integration/test_assistente_banco.py`.

**Minha explicação:**

_(escreva aqui)_

---

## 3. Como a pergunta vira consulta: medida + dimensão, parâmetros de lista fechada e roteador de reserva com limiar.

> **Entendendo:** depois de passar pelo filtro de dado pessoal, a conversão da pergunta em execução segue três travas encadeadas. Primeiro, `params.extrair` busca recortes apenas em listas fechadas do domínio — as 27 UFs (exigindo maiúsculas em siglas ambíguas como `PE`, `PA`, `ES` ou `MA` para não confundir palavras comuns, e retirando nomes como `"Rio de Janeiro"` antes de procurar o mês `"janeiro"`), especialidades e sinônimos, capítulos da CID-10, tipos de plano, faixas etárias e meses ou anos dentro da cobertura do lote. Nada fora dessas listas vira filtro (não há caminho para texto livre do usuário entrar no SQL, e os valores aceitos vão separados da consulta como parâmetros do driver `psycopg`); datas fora do período coberto ou recortes que a consulta escolhida não suporta param em `INVALID_PARAM`, enquanto dois ou mais valores do mesmo tipo (`"entre Ambulatorial, Enfermaria e Apartamento"`) são tratados em `multiplos` como pedido de agrupamento, não de filtro único. Segundo, `intencao.detectar` barra assuntos explicitamente fora do escopo (como medicamentos, UTI, glosas ou prestadores) e decompõe a frase em **medida** (`valor_medio` testado antes de `valor`, além de `beneficiarios` e `atendimentos`) e **dimensão** (`mes`, `uf`, `grupo_cid`, `faixa_etaria`, `plano`, `especialidade`, priorizando o termo que sucede marcadores como `"por"`, `"cada"` ou `"dividido por"`): quando a pergunta diz explicitamente o que medir, o par `(medida, dimensao)` ajustado pelos parâmetros aponta direto para a consulta aprovada em `CONSULTA_POR_INTENCAO`. Terceiro, quando a regra estrutural não consegue decidir (por exemplo, sem medida explícita), assume o roteador lexical de reserva (`router.py`), que calcula similaridade do cosseno sobre vetores TF-IDF de radicais e trigramas de caracteres dos exemplos de cada consulta (com bônus `+0,05` para parâmetro compatível e penalidade `-0,15` para incompatível) e só responde se o primeiro colocado atingir o limiar `0,30` com vantagem mínima de `0,02` sobre o segundo; abaixo disso, devolve `NEEDS_CLARIFICATION` com as opções mais próximas.
>
> **Onde ver:** `src/shield/params.py`, `src/shield/intencao.py`, `src/shield/router.py`, `governance/approved_queries.yaml` e `tests/unit/test_assistente.py`.

**Minha explicação:**

_(escreva aqui)_

---

## 4. Por que separar conjunto de desenvolvimento e conjunto cego, e por que o número oficial é o mais baixo?

> **Entendendo:** toda vez que olhamos para as perguntas que o roteador errou e ajustamos sinônimos, raízes ou regras para cobri-las, aquele conjunto de avaliação deixa de medir generalização e passa a refletir o quanto o código foi adaptado aos exemplos já vistos. Aqui isso ficou visível em números: no conjunto de desenvolvimento (`tests/evals/routing_eval.yaml`, 94 perguntas), o roteador inicial baseado apenas em TF-IDF acertava 62,8% (com 27,7% de rota errada e 9,6% de esclarecimento); depois de introduzir a decomposição em medida + dimensão e refinar os dicionários olhando esses casos, o acerto nesse conjunto usado para ajuste chegou a 98,9%. Para medir o desempenho real sem vazamento de informação, foi criado separadamente um conjunto cego (`tests/evals/routing_holdout.yaml`, com 95 perguntas, sendo 15 fora do escopo), escrito sem ver o código nem os exemplos anteriores. Na primeira medição às cegas, o resultado foi **83,2% de acerto**, **15,8% de rota errada** e **1,1% de esclarecimento**. Esse confronto revelou o defeito mais grave do roteador: perguntas fora do escopo eram respondidas com confiança alta porque uma única palavra do domínio (`"custo"`, `"meses"`) bastava para acionar a regra determinística — o que levou à correção estrutural em `intencao.py`, pela qual a regra só decide quando a pergunta explicita o que medir, deixando casos incompletos para o roteador de reserva com limiar. Embora essa correção tenha subido a marca para 84,2% ao reexecutar o arquivo, o número oficial permanece sendo **83,2%** (o mais baixo, colhido na primeira passagem pelo conjunto cego), porque depois que os erros de um conjunto cego são lidos ele também passa a guiar decisões de código e só um novo lote inédito pode atestar ganho verdadeiro.
>
> **Onde ver:** `docs/AVALIACAO_ROTEADOR.md`, `tests/evals/routing_holdout.yaml`, `tests/unit/test_routing_eval.py` e `src/shield/intencao.py`.

**Minha explicação:**

_(escreva aqui)_

---

## 5. Por que a resposta é montada por modelo de frase e o que garante que nenhum número é inventado?

> **Entendendo:** em indicadores financeiros e assistenciais, um texto fluente que arredonde valores por conta própria, troque grandezas ou invente uma variação inexistente destrói a confiança analítica. Por isso a resposta padrão do gateway não usa geração probabilística de texto: a função `gateway.redigir` monta a frase de forma inteiramente determinística a partir das tuplas retornadas pelo PostgreSQL e dos metadados da consulta aprovada (`descricao`, `formato` — `valor`, `serie` ou `ranking` —, `unidade` e filtros aplicados). Se o resultado vier vazio ou com agregado nulo, o modelo de frase informa que não há dados publicados para aquele recorte e explicita que células com menos de 5 beneficiários distintos são suprimidas para proteger a privacidade; se houver linhas, cada número impresso sai diretamente das células devolvidas pelo banco (o valor escalar em `valor`, a contagem de meses publicados e o ponto de maior volume calculado com `max` sobre as próprias tuplas em `serie`, ou os cinco primeiros itens seguidos da contagem exata de linhas excedentes em `ranking`). Duas barreiras garantem que nenhum número é inventado: no caminho padrão, a construção determinística do código comprovada por teste de propriedade com Hypothesis (`test_frase_so_usa_numeros_que_estao_no_resultado`, que sorteia listas arbitrárias de inteiros e verifica que todo número presente no texto final pertence estritamente aos valores de entrada ou às contagens estruturais das linhas); e, caso uma etapa opcional de reescrita em linguagem natural venha a ser habilitada conforme previsto no ADR-002, uma conferência numérica obrigatória descarta a reescrita (`LLM_DISCARDED`) e volta ao modelo de frase se surgir qualquer número ausente do resultado da consulta.
>
> **Onde ver:** `src/shield/gateway.py`, `governance/approved_queries.yaml`, `docs/ADR-002_cascata_especialistas_ia_local.md` e `tests/unit/test_assistente.py`.

**Minha explicação:**

_(escreva aqui)_

---

## Frases que não usar

- "O assistente entende qualquer pergunta": o assistente responde apenas às onze consultas homologadas em `governance/approved_queries.yaml` sobre agregados da camada Gold; pedidos fora do domínio ou ambíguos caem em `NEEDS_CLARIFICATION`, e na primeira medição do conjunto cego (`routing_holdout.yaml`) o acerto foi de 83,2% com 15,8% de rota errada.
- "A IA consulta o banco": nenhum modelo escreve SQL nem acessa o SGBD livremente; a cascata determinística apenas seleciona um identificador do catálogo e entrega parâmetros validados em lista fechada para a aplicação executar o `SELECT` fixo via `psycopg` autenticada como `app_ai` (`role_ai_readonly`).
- "97,9% de acurácia": citar percentual obtido no conjunto usado para calibrar dicionários e regras (como 97,9% ou os 98,9% finais do conjunto de desenvolvimento) confunde ajuste com generalização; a métrica oficial do roteador é 83,2% de acerto, medida na primeira execução do conjunto cego de 95 perguntas antes de qualquer correção.
- "A auditoria guarda tudo o que o usuário digitou": persistir a entrada bruta transformaria `gov_audit.ai_audit_log` em depósito de dados pessoais em texto claro; o filtro de PII roda antes de tudo, troca CPF válido, CNS, e-mail e telefone por marcadores (`[CPF]`, `[CNS]`, `[EMAIL]`, `[TELEFONE]`) e envia para `app_audit` gravar somente `pergunta_sanitizada`.
