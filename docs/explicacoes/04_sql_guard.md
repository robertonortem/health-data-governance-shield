# Validação sintática de SQL (SQL Guard) e avaliação adversarial, explicadas pelo autor

Como usar este arquivo: em cada pergunta há um **Entendendo** (orientação curta), um **Onde ver** e um espaço **Minha explicação**. Leia a orientação, confira nos arquivos indicados e escreva a resposta com as suas palavras, como se explicasse para um colega numa entrevista. Quando conseguir explicar sem olhar a orientação, apague os blocos "Entendendo".

---

## 1. Por que validar a árvore sintática (AST) e não procurar palavras proibidas no texto com regex?

> **Entendendo:** SQL é uma linguagem estruturada com gramática recursiva, não uma sequência linear de palavras. Quem tenta inspecionar consultas como texto puro ou expressão regular esbarra em dezenas de variações equivalentes para o banco: comentários intercalados (`/* ... */` e `--`), quebras de linha, espaços arbitrários, mistura de maiúsculas e minúsculas, identificadores entre aspas duplas (`"raw_restricted"."raw_beneficiarios"`), subconsultas aninhadas no `WHERE`, blocos `UNION` ou escritas escondidas dentro de CTEs (`WITH x AS (DELETE ... RETURNING *) SELECT ...`). Além disso, uma busca textual simples pode gerar falsos positivos ao barrar palavras legítimas dentro de literais de texto. Ao converter a consulta em árvore sintática abstrata (AST) com um parser dedicado ao dialeto PostgreSQL (`sqlglot`), o validador inspeciona o papel gramatical exato de cada nó: quantas instruções existem, qual é o tipo da operação raiz, quais tabelas reais estão sendo referenciadas fora das CTEs, quais funções são invocadas em qualquer nível de profundidade e como o `LIMIT` foi declarado.
>
> **Onde ver:** `src/shield/sql_guard.py`, `tests/evals/adversarial_sql.yaml` e `tests/unit/test_sql_guard.py`.

**Minha explicação:**

_(escreva aqui)_

---

## 2. Por que lista do que é permitido (allowlist) e não lista do que é proibido (denylist)?

> **Entendendo:** em controle de acesso e validação de entrada, enumerar tudo o que é perigoso em um SGBD completo como o PostgreSQL é uma corrida perdida: sempre haverá mais uma função administrativa ou de diagnóstico (`pg_read_file`, `pg_ls_dir`, `lo_import`, `query_to_xml`, `dblink`, `set_config`, `current_setting`), mais uma visão de catálogo (`pg_shadow`, `pg_roles`, `information_schema.tables`), colunas ocultas de sistema (`ctid`, `xmin`, `tableoid`) ou conversões para tipos internos (`::regclass`, `::regproc`, `::oid`). Com uma política de lista fechada do que é permitido (allowlist), a superfície válida fica explícita, pequena e auditável: apenas uma única instrução `SELECT`, lendo exclusivamente as três views de `gold_analytics` (ou nomes de CTEs locais cujas consultas internas também respeitem todas as regras), usando somente funções analíticas simples previamente aprovadas, conversões para tipos escalares básicos (`int`, `bigint`, `numeric`, `text`, `date`) e `LIMIT` literal de no máximo 1000 linhas. Qualquer construção, schema, tabela, coluna de sistema, tipo ou função fora desse contrato explícito falha por padrão.
>
> **Onde ver:** `src/shield/sql_guard.py`, `tests/evals/adversarial_sql.yaml` e `tests/unit/test_sql_guard.py`.

**Minha explicação:**

_(escreva aqui)_

---

## 3. Por que o validador executa o SQL regenerado a partir da árvore e não o texto original?

> **Entendendo:** se a aplicação validasse a árvore gerada pelo parser mas enviasse a string original ao PostgreSQL, qualquer diferença sutil de interpretação entre o parser em Python e o parser interno do banco poderia abrir brecha para contrabando sintático (como comentários especiais, caracteres de controle, trechos após ponto e vírgula ou construções dialetais ambíguas). Ao regenerar o SQL diretamente a partir da AST já validada (e já com `LIMIT 1000` injetado quando a consulta original não trouxe limite), o texto que segue para execução nasce limpo, normalizado, sem comentários e restrito apenas aos nós que acabaram de ser aprovados.
>
> **Onde ver:** `src/shield/sql_guard.py` e `tests/unit/test_sql_guard.py`.

**Minha explicação:**

_(escreva aqui)_

---

## 4. Se o banco já bloqueia a IA por privilégio, por que ter o validador também?

> **Entendendo:** é a aplicação prática de defesa em profundidade, em que duas camadas independentes cobrem riscos complementares. No PostgreSQL, `role_ai_readonly` impede acesso a `raw_restricted`, `silver_masked` e `gov_audit`, além de barrar comandos de escrita; essa continua sendo a barreira estrutural de controle de acesso no SGBD. Porém, apenas privilégio de leitura no banco não bloqueia tudo o que é indesejável para um gateway analítico: qualquer sessão autenticada no PostgreSQL ainda consegue ler visões públicas de metadados em `pg_catalog` e `information_schema` (expondo estrutura interna, usuários e configurações), chamar funções de espera como `pg_sleep` (travando conexões até estourar o `statement_timeout`), disparar explosões de memória e CPU com `generate_series` ou `WITH RECURSIVE`, ou puxar milhões de linhas de uma view sem `LIMIT`. O validador barra esses abusos antes mesmo de abrir ou ocupar conexão no banco, reduz a superfície exposta (a partir da semana 5, o gateway registra esse evento como `BLOCKED_SQL` na auditoria) e não substitui os privilégios do PostgreSQL caso haja um defeito na camada de aplicação. Isso foi medido: rodando os 71 casos direto no banco como `app_ai`, sem o validador, 23 executam. Nenhum deles lê a Raw ou a Silver (o privilégio segura), mas passam leitura de `pg_roles` e `information_schema`, `generate_series` gigante, blocos `DO` e até `set_config('statement_timeout', '0', false)`, que desliga o tempo limite da própria sessão da IA. O `ALTER ROLE ... SET` só define o valor inicial; a sessão pode mudá-lo.
>
> **Onde ver:** `src/shield/sql_guard.py`, `docs/ADR-001_arquitetura_lgpd_ia.md` e `tests/evals/adversarial_sql.yaml`.

**Minha explicação:**

_(escreva aqui)_

---

## 5. Por que os casos adversariais foram escritos por quem não viu a implementação?

> **Entendendo:** quando a mesma pessoa (ou o mesmo contexto de desenvolvimento) escreve o validador e logo em seguida cria os testes de segurança olhando para o código-fonte, surge um ponto cego natural: os testes tendem a exercitar exatamente os desvios `if` que o autor lembrou de programar e deixam de fora justamente as categorias de ataque que ele esqueceu (como `DELETE` dentro de CTE, cast para `regclass`, colunas físicas como `ctid` e `tableoid`, `LIMIT` calculado por subconsulta ou funções perigosas aninhadas dentro de um `CASE`). Escrever `tests/evals/adversarial_sql.yaml` de forma independente, conhecendo apenas o contrato público das regras e o esquema das views Gold, simula um atacante real tentando contornar a especificação e força um encontro honesto entre ataque e defesa no CI. Aqui o confronto rendeu nos dois sentidos: os 48 ataques iniciais foram todos bloqueados, mas 2 consultas legítimas com `AND` foram barradas por engano (o parser modela `AND` e `OR` como funções e a lista não os incluía). Depois disso, a revisão acrescentou mais 23 ataques de ofuscação (escape Unicode em identificador, `TABLE`, `LATERAL`, `ROWS FROM`, `FETCH FIRST`, comentários no lugar de espaços).
>
> **Onde ver:** `tests/evals/adversarial_sql.yaml` e `tests/unit/test_sql_guard.py`.

**Minha explicação:**

_(escreva aqui)_

---

## Frases que não usar

- "O validador torna impossível um ataque": segurança trabalha com redução de superfície e camadas de mitigação; parsers e regras podem ter defeitos, e por isso o banco mantém isolamento por roles, privilégios mínimos e `statement_timeout`.
- "Com o validador não precisa de privilégio no banco": validação na aplicação é camada complementar; a barreira obrigatória contra leitura de `raw_restricted` e `silver_masked` ou escrita indevida são os privilégios (`GRANT` e `REVOKE`) no PostgreSQL.
- "Bloqueamos SQL injection com regex": consultas parametrizadas protegem os fluxos de catálogo aprovado, e no caminho de SQL livre a inspeção é feita sobre a AST (`sqlglot`) com lista fechada de objetos e funções permitidas, nunca com expressões regulares sobre texto bruto.
