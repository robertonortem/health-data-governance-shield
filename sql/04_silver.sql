-- 04_silver.sql
-- Silver: pseudonimizada. Sem nome, e-mail, telefone, CPF nem data de nascimento.
-- Continua sendo dado pessoal (token HMAC + chave = reidentificação): schema restrito.

CREATE TABLE IF NOT EXISTS silver_masked.beneficiarios (
    beneficiario_token  TEXT        PRIMARY KEY CHECK (beneficiario_token ~ '^[0-9a-f]{64}$'),
    token_key_version   SMALLINT    NOT NULL CHECK (token_key_version > 0),
    faixa_etaria        TEXT        NOT NULL,
    plano               TEXT        NOT NULL,
    uf                  CHAR(2)     NOT NULL,
    municipio           TEXT        NOT NULL,
    processado_em       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Aqui os CHECKs de negócio existem: na Silver só entra o que passou pelo Quality Gate.
-- Se algo ruim chegar até aqui, a carga falha em vez de seguir em silêncio.
CREATE TABLE IF NOT EXISTS silver_masked.atendimentos (
    guia                TEXT          PRIMARY KEY,
    beneficiario_token  TEXT          NOT NULL REFERENCES silver_masked.beneficiarios,
    especialidade       TEXT          NOT NULL,
    grupo_cid           TEXT          NOT NULL,
    tipo_procedimento   TEXT          NOT NULL,
    valor_cobrado       NUMERIC(12,2) NOT NULL CHECK (valor_cobrado >= 0),
    data_atendimento    DATE          NOT NULL,
    prestador           TEXT          NOT NULL,
    processado_em       TIMESTAMPTZ   NOT NULL DEFAULT now()
);
