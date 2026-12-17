# ADR-001: Segregação LGPD em Camadas e Defesa em Duas Camadas para Acesso de IA

- **Status:** Aprovado
- **Data:** 2026-12-17
- **Responsável:** Roberto Carlos da Silva

## 1. Contexto e Problema
Em ambientes regulados (saúde suplementar, cooperativas, bancos), o desafio não é só montar um ETL ou ligar uma IA a um banco SQL. O desafio é demonstrar **defesa em profundidade**: dados pessoais e dados pessoais sensíveis (LGPD, Art. 5º, I e II, e Art. 11) não podem vazar nem pela camada analítica, nem por injeção de prompt, nem por SQL gerado ou enviado por um cliente.

## 2. Opções Avaliadas

### A) Isolamento de dados e acesso
- **Opção 1: SQLite local.** Simples, mas não permite demonstrar papéis de banco (RBAC, privilégio mínimo) nem schemas isolados.
- **Opção 2: PostgreSQL 17 em Docker, com schemas e roles segregados (escolhida).** Permite provar em teste que `role_ai_readonly` é impedida **pelo próprio SGBD** de ler `raw_restricted`, mesmo que o código da aplicação falhe.

### B) Validação de SQL vindo de fora
- **Opção 1: regex bloqueando `DROP` e `DELETE`.** Frágil contra desvios (comentários, CTEs, `pg_catalog`, `UNION`).
- **Opção 2: parser AST (`sqlglot`) com listas de views e funções permitidas, mais a role somente-SELECT no PostgreSQL (escolhida).** Defesa em duas camadas (aplicação e banco), auditável e testável com casos adversariais.

### C) Dependência de LLM no CI
- **Opção 1: chamar uma API paga nos testes.** Gera custo, instabilidade e risco de credencial no CI.
- **Opção 2: interface de provedor com implementação determinística (mock) no CI (escolhida).** A suíte de segurança e governança inteira roda offline e a custo zero. O modelo real é local (ADR-002).

## 3. Decisão
- **PostgreSQL 17** (imagem `pgvector/pgvector`, fixada por digest) com schemas `raw_restricted`, `silver_masked`, `gold_analytics` e `gov_audit`.
- **Roles de grupo** sem login (`role_etl_writer`, `role_ai_readonly`, `role_audit_writer`) e usuários de login membros delas. `CONNECT` e o schema `public` são revogados de `PUBLIC`.
- **Pseudonimização** com HMAC-SHA256, **redação** de identificadores diretos, **generalização** (faixa etária) e **supressão de células pequenas** (menos de 5 beneficiários distintos) nas views Gold.
- **Validação AST** (`sqlglot`) com listas de views e funções permitidas.
- **Auditoria** em `gov_audit.ai_audit_log`, que só aceita inclusões (a role de auditoria tem só `INSERT`).

## 4. Precisão Conceitual
- **Pseudonimização não é anonimização.** A Silver com token HMAC continua sendo dado pessoal (LGPD, Art. 12 e Art. 13, §4º) e é tratada como restrita.
- **Supressão de células pequenas não é k-anonimato.** O limiar `>= 5` protege agregados; k-anonimato é uma propriedade de microdados linha a linha.
- **Limite da supressão simples:** ela não impede o ataque por diferença (subtrair totais de views ou recortes diferentes para estimar uma célula suprimida). Evolução possível: supressão complementar ou privacidade diferencial. Recortes finos também custam utilidade: com 500 beneficiários, a view por especialidade, UF e mês suprime cerca de 86% das células.
- **Privilégio não basta sozinho, validador não basta sozinho.** Medido nos testes: dos 71 casos adversariais, 23 executam no banco como `app_ai` sem o validador (catálogo do sistema, `generate_series`, `DO`, `set_config('statement_timeout', '0', false)`); nenhum lê Raw ou Silver. O validador bloqueia os 71 antes do banco. Endurecimento futuro no banco: revogar `USAGE` em `plpgsql` e `EXECUTE` em funções administrativas para o grupo da IA.
- **`default_transaction_read_only` não é barreira.** É uma defesa adicional que a própria sessão pode desligar. A barreira real são os privilégios, e os testes provam isso tentando escrever com a sessão em modo leitura e escrita.

## 5. Gestão da Chave HMAC
- A chave fica em variável de ambiente (`SHIELD_HMAC_KEY`), nunca no código, no Git ou em logs. O `.env.example` traz apenas um marcador.
- **Se a chave vazar:** quem tiver a chave e uma lista de CPFs consegue recalcular os tokens e reidentificar pessoas. A resposta é rotacionar a chave, regerar a Silver e invalidar extrações feitas com a chave antiga.
- **Rotação:** a coluna `token_key_version` indica com qual versão da chave cada token foi gerado, o que permite uma migração gradual.

## 6. Consequências, Riscos e Mitigações
- **Trade-off aceito:** os testes de integração de RBAC exigem Docker. Eles usam testcontainers (Postgres real, igual na máquina local e no CI); os testes unitários rodam sem banco.
- **Risco:** complexidade excessiva com NLP pesado (por exemplo, Presidio com modelos grandes) já na primeira versão.
  **Mitigação:** o filtro de PII começa com detectores determinísticos de alta precisão para padrões brasileiros (CPF e CNS com dígito verificador, e-mail, telefone) e fica com interface extensível.
