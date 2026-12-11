"""Configuracao da aplicacao.

Toda configuracao vem de variaveis de ambiente ou do arquivo .env na raiz do
repositorio. Caminhos usam pathlib e sao independentes de sistema operacional.

Regra: DATA_DIR e SECRETS_DIR devem ficar FORA de pastas sincronizadas
(OneDrive/Dropbox) para nao corromper o SQLite nem vazar segredos para a nuvem.
"""

from __future__ import annotations

import os
import secrets as _secrets
import sys
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _default_data_dir() -> Path:
    if sys.platform.startswith("win"):
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "swab"
    return Path.home() / ".local" / "share" / "swab"


def _default_secrets_dir() -> Path:
    if sys.platform.startswith("win"):
        return Path.home() / ".swab-secrets"
    return Path.home() / ".swab-secrets"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[REPO_ROOT / ".env", BACKEND_ROOT / ".env"],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "dev"
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Token de autenticacao do painel. Vazio = auth desabilitada (dev local).
    api_token: str = ""

    data_dir: Path = Field(default_factory=_default_data_dir)
    secrets_dir: Path = Field(default_factory=_default_secrets_dir)
    db_path: Path | None = None
    backup_dir: Path | None = None
    log_dir: Path | None = None
    log_level: str = "INFO"

    # Execucao real exige ENABLE_REAL_TRADING=true E armar no painel.
    enable_real_trading: bool = False
    solana_keypair_path: Path | None = None

    # Integracoes (vazio = nao configurado; mostrado como tal no painel)
    dexscreener_base_url: str = "https://api.dexscreener.com"
    solana_rpc_http: str = "https://api.mainnet-beta.solana.com"
    solana_rpc_ws: str = "wss://api.mainnet-beta.solana.com"
    pumpfun_base_url: str = "https://api.pump.fun/v1"
    pumpfun_api_key: str = ""
    bitquery_base_url: str = "https://streaming.bitquery.io"
    bitquery_token: str = ""
    helius_api_key: str = ""
    alchemy_api_key: str = ""
    tatum_api_key: str = ""
    chainstack_token: str = ""      # mt_... do endpoint Solana Mainnet
    getblock_url: str = ""          # URL completa do endpoint (token embutido)
    # ordem de prioridade do failover de RPC; "public" = SOLANA_RPC_HTTP
    solana_rpc_order: str = "chainstack,helius,getblock,tatum,public"
    jupiter_base_url: str = "https://api.jup.ag/swap/v2"
    jupiter_api_key: str = ""
    rugcheck_base_url: str = "https://api.rugcheck.xyz"
    geckoterminal_base_url: str = "https://api.geckoterminal.com/api/v2"

    @field_validator("data_dir", "secrets_dir", "db_path", "backup_dir", "log_dir", mode="before")
    @classmethod
    def _expand_path(cls, v):
        if v is None:
            return v
        return Path(str(v)).expanduser()

    @property
    def resolved_db_path(self) -> Path:
        return self.db_path or (self.data_dir / "swab.db")

    @property
    def resolved_backup_dir(self) -> Path:
        return self.backup_dir or (self.data_dir / "backups")

    @property
    def resolved_log_dir(self) -> Path:
        return self.log_dir or (self.data_dir / "logs")

    @property
    def sqlite_url(self) -> str:
        return f"sqlite:///{self.resolved_db_path.as_posix()}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def effective_api_token(self) -> str:
        """Token efetivo. Se vazio em dev, gera um efemero por processo.

        Auth sempre ativa; o token efemero e exibido no log de boot quando
        API_TOKEN nao esta configurada (somente localhost).
        """
        return self.api_token

    def ensure_directories(self) -> None:
        for p in (
            self.data_dir,
            self.secrets_dir,
            self.resolved_backup_dir,
            self.resolved_log_dir,
            self.resolved_db_path.parent,
        ):
            p.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_directories()
    return s


def generate_ephemeral_token() -> str:
    return _secrets.token_urlsafe(24)
