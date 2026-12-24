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
    reports_bucket: str = ""  # S3 instead of the folder
    queue_url: str = ""  # SQS instead of the table alone
    daily_limit_usd: float = 5.0
    visitor_daily_reviews: int = 3
    visitor_secret: SecretStr = SecretStr("development")
    # Only for comparing the search; the live site has neither
    azure_search_endpoint: str = Field("", validation_alias="AZURE_SEARCH_ENDPOINT")
    azure_search_key: SecretStr = Field(SecretStr(""), validation_alias="AZURE_SEARCH_KEY")
    langfuse_public_key: str = Field("", validation_alias="LANGFUSE_PUBLIC_KEY")
    langfuse_secret_key: SecretStr = Field(SecretStr(""), validation_alias="LANGFUSE_SECRET_KEY")
    langfuse_base_url: str = Field(
        "https://us.cloud.langfuse.com", validation_alias="LANGFUSE_BASE_URL"
    )
