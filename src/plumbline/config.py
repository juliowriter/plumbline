from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PLUMBLINE_", env_file=".env", extra="ignore")

    database_url: SecretStr = SecretStr("")
    github_token: SecretStr = SecretStr("")
    anthropic_api_key: SecretStr = Field(SecretStr(""), validation_alias="ANTHROPIC_API_KEY")
    model: str = "claude-sonnet-5-6"
    aws_region: str = "us-east-2"
    review_limit_usd: float = 0.50
    reports_dir: str = "reports"
