# Changelog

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
