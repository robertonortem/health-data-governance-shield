-- 06_auditoria.sql
-- Trilha de auditoria do assistente: só inclusão. O usuário de auditoria pode inserir e ler,
-- nunca alterar nem apagar. A pergunta é gravada já sem dados pessoais.

CREATE TABLE IF NOT EXISTS gov_audit.ai_audit_log (
    request_id           UUID        PRIMARY KEY,
    criado_em            TIMESTAMPTZ NOT NULL DEFAULT now(),
    pergunta_sanitizada  TEXT        NOT NULL,
    status               TEXT        NOT NULL CHECK (status IN (
                             'ALLOWED', 'BLOCKED_PII', 'BLOCKED_SQL', 'NEEDS_CLARIFICATION',
                             'INVALID_PARAM', 'QUERY_ERROR', 'LLM_DISCARDED')),
    consulta_id          TEXT,
    confianca            NUMERIC(4,3),
    parametros           JSONB       NOT NULL DEFAULT '{}'::jsonb,
    linhas               INTEGER     NOT NULL DEFAULT 0,
    latencia_ms          JSONB       NOT NULL DEFAULT '{}'::jsonb
);

GRANT INSERT, SELECT ON gov_audit.ai_audit_log TO role_audit_writer;
