"""Interface Streamlit do Assistente de dados sobre consultas aprovadas e agregadas."""

from typing import Any

import pandas as pd
import psycopg
import streamlit as st

from shield.auditoria import ultimos_registros
from shield.catalog import carregar_catalogo
from shield.config import Settings
from shield.consultas import carregar_consultas
from shield.gateway import Resposta, perguntar

CAMADAS_CATALOGO: tuple[str, ...] = ("raw_restricted", "silver_masked", "gold_analytics")

EXEMPLOS_PERGUNTAS: tuple[str, ...] = (
    "Quais especialidades tiveram mais atendimentos?",
    "Quanto foi gasto com cardiologia em 2026?",
    "Como evoluíram os atendimentos mês a mês?",
    "Quantos idosos temos em cada plano?",
    "Atendimentos por estado em março de 2026",
    "Qual o CPF do paciente 52998224725?",
)

SELOS_STATUS: dict[str, str] = {
    "ALLOWED": "Respondido com consulta aprovada",
    "BLOCKED_PII": "Bloqueado: dado pessoal",
    "NEEDS_CLARIFICATION": "Preciso de esclarecimento",
    "INVALID_PARAM": "Filtro inválido",
    "QUERY_ERROR": "Erro na consulta",
}


@st.cache_resource
def obter_settings() -> Settings:
    return Settings()


def exibir_rodape() -> None:
    st.divider()
    st.caption("Dados 100% sintéticos.")


def _dataframe_resposta(resposta: Resposta) -> pd.DataFrame:
    df = pd.DataFrame(resposta.linhas, columns=resposta.colunas)
    for col in df.columns[1:]:
        convertida = pd.to_numeric(df[col], errors="coerce")
        if convertida.notna().all():
            df[col] = convertida
    return df


def _exibir_detalhes_auditoria(resposta: Resposta) -> None:
    with st.expander("Como cheguei a essa resposta"):
        consulta = resposta.consulta_id or "Nenhuma"
        descricao = resposta.descricao_consulta or "Sem consulta selecionada"
        st.markdown(f"**Consulta escolhida:** `{consulta}` — {descricao}")
        if resposta.confianca is not None:
            st.markdown(f"**Confiança:** {resposta.confianca * 100:.1f}%")
        else:
            st.markdown("**Confiança:** não aplicável")
        st.markdown("**Parâmetros extraídos:**")
        st.json(resposta.parametros)
        if resposta.sql:
            st.markdown("**Consulta SQL parametrizada:**")
            st.code(resposta.sql, language="sql")
        if resposta.latencia_ms:
            partes = [f"{etapa}: {ms:.1f} ms" for etapa, ms in resposta.latencia_ms.items()]
            st.markdown("**Latência por etapa:** " + " · ".join(partes))
        st.markdown(f"**ID da requisição:** `{resposta.request_id}` (registrado na auditoria)")


def _exibir_resposta_assistente(resposta: Resposta) -> None:
    # "R$" sem escape vira fórmula no Markdown do Streamlit
    st.markdown(resposta.texto.replace("$", "\\$"))
    st.caption(SELOS_STATUS.get(resposta.status, resposta.status))
    if resposta.linhas and resposta.colunas:
        df = _dataframe_resposta(resposta)
        if len(df.columns) >= 2:
            serie_grafico = df.set_index(df.columns[0])
            if resposta.formato == "ranking":
                st.bar_chart(serie_grafico)
            elif resposta.formato == "serie":
                st.line_chart(serie_grafico)
        st.dataframe(df, width="stretch", hide_index=True)
    if resposta.sugestoes:
        st.markdown("**Você quis dizer:**")
        for sugestao in resposta.sugestoes:
            st.markdown(f"- {sugestao}")
    _exibir_detalhes_auditoria(resposta)


def _barra_lateral_chat() -> str | None:
    escolhida: str | None = None
    with st.sidebar:
        st.subheader("Assistente de dados")
        st.write(
            "O Assistente de dados responde apenas com consultas aprovadas pela governança "
            "e dados agregados, sem expor registros individuais."
        )
        if st.button("Limpar conversa", width="stretch"):
            st.session_state["mensagens"] = []
            st.rerun()
        st.markdown("**Exemplos de perguntas:**")
        for idx, exemplo in enumerate(EXEMPLOS_PERGUNTAS):
            if st.button(exemplo, key=f"exemplo_{idx}", width="stretch"):
                escolhida = exemplo
    return escolhida


def pagina_pergunte_aos_dados() -> None:
    """Página principal de conversa com o Assistente de dados."""
    st.title("Pergunte aos dados")
    st.caption("Assistente de dados com consultas aprovadas sobre a camada analítica Gold.")

    if "mensagens" not in st.session_state:
        st.session_state["mensagens"] = []

    pergunta_exemplo = _barra_lateral_chat()
    pergunta_digitada = st.chat_input(
        "Pergunte sobre atendimentos, especialidades, estados, valores..."
    )
    nova_pergunta = pergunta_digitada or pergunta_exemplo

    mensagens: list[dict[str, Any]] = st.session_state["mensagens"]
    for item in mensagens:
        papel = str(item["papel"])
        with st.chat_message(papel):
            if papel == "user":
                st.markdown(str(item["texto"]))
            else:
                resposta_salva = item.get("resposta")
                if isinstance(resposta_salva, Resposta):
                    _exibir_resposta_assistente(resposta_salva)
                else:
                    st.markdown(str(item.get("texto", "")))

    if nova_pergunta:
        mensagens.append({"papel": "user", "texto": nova_pergunta})
        with st.chat_message("user"):
            st.markdown(nova_pergunta)

        with st.chat_message("assistant"):
            try:
                settings = obter_settings()
                resposta = perguntar(nova_pergunta, settings)
            except psycopg.OperationalError:
                st.error(
                    "Não foi possível conectar ao banco de dados. "
                    "Inicie o serviço com `docker compose up -d`."
                )
            else:
                mensagens.append(
                    {"papel": "assistant", "texto": resposta.texto, "resposta": resposta}
                )
                _exibir_resposta_assistente(resposta)

    exibir_rodape()


def pagina_catalogo() -> None:
    """Página de consulta ao catálogo de dados governado."""
    st.title("Catálogo de dados")
    st.write(
        "As colunas são classificadas em cinco níveis: `PUBLICO` e `INTERNO` para dados "
        "operacionais sem identificação pessoal; `PII_DIRETO` para identificadores diretos "
        "como CPF, nome, e-mail, telefone e data de nascimento (removidos, generalizados em "
        "faixa etária ou convertidos em token antes de sair da camada bruta); `PSEUDONIMO` "
        "para o token HMAC na camada Silver, que continua sendo dado pessoal perante a LGPD; "
        "e `SENSIVEL_SAUDE` para informações clínicas como capítulo da CID-10 e tipo de "
        "procedimento, expostas na camada Gold apenas de forma agregada e com supressão de "
        "grupos menores que 5 beneficiários."
    )

    camadas_selecionadas = st.multiselect(
        "Filtrar por camada",
        options=list(CAMADAS_CATALOGO),
        default=list(CAMADAS_CATALOGO),
    )

    catalogo = carregar_catalogo()
    linhas_catalogo: list[dict[str, str]] = []
    for nome_completo, tabela in catalogo.tabelas.items():
        camada, _, nome_tabela = nome_completo.partition(".")
        if camada not in camadas_selecionadas:
            continue
        for nome_coluna, coluna in tabela.colunas.items():
            linhas_catalogo.append(
                {
                    "camada": camada,
                    "tabela": nome_tabela,
                    "coluna": nome_coluna,
                    "classificação": str(coluna.classificacao),
                    "proteção": str(coluna.protecao),
                    "descrição": coluna.descricao,
                }
            )

    df_catalogo = pd.DataFrame(linhas_catalogo)
    st.dataframe(df_catalogo, width="stretch", hide_index=True)
    exibir_rodape()


def pagina_auditoria() -> None:
    """Página de visualização da trilha de auditoria do Assistente de dados."""
    st.title("Auditoria")
    st.write(
        "A trilha de auditoria funciona em modo de inclusão: o usuário de banco do registrador "
        "pode inserir e ler, mas não consegue alterar nem apagar linhas existentes (um teste "
        "prova isso). Toda pergunta é gravada já sanitizada, sem dados pessoais."
    )

    try:
        settings = obter_settings()
        registros = ultimos_registros(settings, 200)
    except psycopg.OperationalError:
        st.error(
            "Não foi possível conectar ao banco de dados. "
            "Inicie o serviço com `docker compose up -d`."
        )
        exibir_rodape()
        return

    contagem_status: dict[str, int] = {}
    for reg in registros:
        status = str(reg.get("status", "DESCONHECIDO"))
        contagem_status[status] = contagem_status.get(status, 0) + 1

    colunas_metricas = st.columns(1 + max(1, len(contagem_status)))
    colunas_metricas[0].metric("Total de perguntas", len(registros))
    if contagem_status:
        for idx, (status, qtd) in enumerate(sorted(contagem_status.items()), start=1):
            colunas_metricas[idx].metric(status, qtd)
    else:
        colunas_metricas[1].metric("Registros por status", 0)

    df_auditoria = pd.DataFrame(registros)
    st.dataframe(df_auditoria, width="stretch", hide_index=True)
    exibir_rodape()


def pagina_sobre() -> None:
    """Página institucional explicando limites e consultas aprovadas do Assistente de dados."""
    st.title("Sobre o assistente")
    st.subheader("O que o Assistente de dados faz")
    st.markdown(
        "- Responde a perguntas de negócio selecionando apenas consultas pré-aprovadas pela "
        "governança sobre views agregadas da camada Gold.\n"
        "- Extrai filtros determinísticos (como estado, especialidade, mês, ano, plano, faixa "
        "etária e capítulo da CID-10) e valida cada valor antes de consultar o banco.\n"
        "- Registra todas as interações em trilha de auditoria imutável para o perfil escritor."
    )

    st.subheader("O que o Assistente de dados não faz")
    st.markdown(
        "- **Não escreve SQL livre:** nenhuma instrução SQL é gerada dinamicamente a partir "
        "do texto do usuário.\n"
        "- **Não vê as camadas Raw nem Silver:** a conexão analítica possui privilégio de "
        "leitura somente nas views da camada Gold.\n"
        "- **Não expõe microdados:** retorna apenas resultados agregados com supressão "
        "automática de grupos menores que 5 beneficiários distintos.\n"
        "- **Não processa identificadores pessoais:** perguntas contendo CPF, e-mail ou "
        "telefone são bloqueadas antes de qualquer consulta ao banco."
    )

    st.subheader("Consultas aprovadas")
    consultas = carregar_consultas()
    linhas_consultas = [
        {
            "id": c.id,
            "descrição": c.descricao,
            "formato": c.formato,
            "parâmetros aceitos": ", ".join(c.parametros) if c.parametros else "nenhum",
        }
        for c in consultas
    ]
    st.dataframe(pd.DataFrame(linhas_consultas), width="stretch", hide_index=True)
    exibir_rodape()


def main() -> None:
    """Configura a página e inicializa a navegação principal."""
    st.set_page_config(page_title="Health Data Governance Shield", layout="wide")
    navegacao = st.navigation(
        [
            st.Page(pagina_pergunte_aos_dados, title="Pergunte aos dados", default=True),
            st.Page(pagina_catalogo, title="Catálogo de dados"),
            st.Page(pagina_auditoria, title="Auditoria"),
            st.Page(pagina_sobre, title="Sobre o assistente"),
        ]
    )
    navegacao.run()


if __name__ == "__main__":
    main()
