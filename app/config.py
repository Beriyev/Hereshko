from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Hereshko"
    debug: bool = False
    env: str = "development"

    groq_api_key: str = ""
    groq_whisper_model: str = "whisper-large-v3-turbo"
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_chat_model: str = "deepseek/deepseek-v4.1-flash-1017"
    openrouter_study_model: str = "google/gemini-3.5-flash-lite"
    openrouter_summarizer_model: str = "deepseek/deepseek-v4.1-flash-1017:nitro"
    openrouter_summarizer_thinking: bool = False

    yt_player_client: str = ""
    yt_js_runtime: str = "deno"
    yt_deno_path: str = ""
    yt_cookies_browser: str = ""
    yt_cookies_profile: str = ""
    yt_cookies_file: str = ""
    yt_cookies_keyring: str = ""
    yt_cookies_container: str = ""

    embedding_model: str = "BAAI/bge-large-en-v1.5"
    embedding_device: str = "cuda"
    embedding_batch_size: int = 8

    tavily_api_key: str = ""
    weaviate_url: str = "http://localhost:8080"


settings = Settings()
