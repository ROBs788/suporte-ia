"""Configuração lida do ambiente (.env). Um único lugar para trocar modelo e versão do prompt."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str = ""
    modelo: str = "claude-opus-5-5"
    modelo_juiz: str = "claude-opus-5-5"
    esforco: str = "low"  # low | medium | high | xhigh | max
    versao_prompt: str = "v2"
    versao_juiz: str = "v2"
    versao_agente: str = "v1"
    max_passos_agente: int = 8

    modelo_embedding: str = "BAAI/bge-small-en-v1.5"  # 384 dimensões, como em db/init.sql
    k_trechos: int = 4  # quantos tickets parecidos vão para o modelo

    # Limites de uso (app/limites.py)
    limite_pedidos_por_dia: int = 10   # por usuário
    orcamento_diario_usd: float = 1.0  # somando todos os usuários
    max_tokens_resposta: int = 2048    # teto de cada resposta (inclui o raciocínio)

    database_url: str = "postgresql://suporte:suporte@localhost:5433/suporte"


@lru_cache
def obter_config() -> Config:
    return Config()
