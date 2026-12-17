-- 03_quarentena.sql
-- Quarentena: aponta quais registros da Raw falharam em quais regras.
-- Guarda só a chave e as regras, nunca uma cópia do registro (minimização: o dado pessoal
-- continua num lugar só, a Raw). A Silver lê apenas o que NÃO está aqui.

CREATE TABLE IF NOT EXISTS raw_restricted.quarentena (
    quarentena_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tabela_origem   TEXT        NOT NULL CHECK (tabela_origem IN ('raw_beneficiarios', 'raw_atendimentos')),
    chave           TEXT        NOT NULL,
    regras_falhas   TEXT[]      NOT NULL CHECK (cardinality(regras_falhas) > 0),
    detectado_em    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tabela_origem, chave)
);
