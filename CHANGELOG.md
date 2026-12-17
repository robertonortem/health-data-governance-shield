# Changelog

## [0.2.1] - 2026-12-17

### Corrigido
- "Em qual estado mais gastou" respondia o total geral: novas consultas de valor por estado e por especialidade.
- Idades em anos ("de 19 a 23 anos") viram a faixa da ANS; intervalo que cruza faixas é recusado com explicação.
- Perguntas sobre hospital, laboratório e óbitos passam a ser recusadas como fora do escopo.

## [0.2.0] - 2026-12-17

### Adicionado
- Assistente de consulta em português (`shield ask`, `shield ui`): cascata de especialistas sem modelo de linguagem, rodando em CPU.
- Filtro de dado pessoal (CPF com dígito verificador, e-mail, telefone, cartão SUS, pedido de dado individual) antes de qualquer etapa.
- Extração de parâmetros por listas fechadas; intenção por medida + dimensão; roteador TF-IDF de reserva com limiar.
- 11 consultas aprovadas em `governance/approved_queries.yaml`, todas validadas pelo `sql_guard`.
- Trilha de auditoria `gov_audit.ai_audit_log` só de inclusão, com pergunta sanitizada; novas sondagens na matriz de acesso.
- Interface Streamlit (chat, catálogo, auditoria, sobre), só em `localhost`, sem telemetria; testada com `AppTest`.
- Avaliação do roteador com conjunto cego: 83,2% de acerto, 15,8% de rota errada (`docs/AVALIACAO_ROTEADOR.md`).

## [0.1.0] - 2026-12-17

Primeira versão pública.

### Adicionado
- Modelo de acesso no PostgreSQL 17: quatro camadas (Raw, Silver, Gold, auditoria), roles de grupo sem login, usuários de login por perfil, `app_ai` só com `SELECT` em três views Gold.
- Matriz de acesso verificável (`shield db check`) e teste de sabotagem.
- Massa sintética reprodutível com anomalias injetadas; carga pelo usuário de ETL.
- Quality Gate com Pandera e quarentena que guarda só chave e regras.
- Catálogo de dados com classificação LGPD por coluna, conferido contra o banco.
- Silver pseudonimizada (HMAC-SHA256, redação por projeção, faixa etária da ANS).
- Views Gold com supressão de células abaixo de 5 beneficiários distintos.
- `sql_guard`: validação por árvore sintática com listas do que é permitido; 71 casos adversariais.
- Testes de propriedade (Hypothesis), integração com PostgreSQL real e medição de defesa em profundidade.
- `shield setup` para criar o `.env` local com segredos aleatórios.
