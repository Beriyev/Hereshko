from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    groq_api_key: str = ""
    groq_whisper_model: str = "whisper-large-v3-turbo"
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_chat_model: str = "deepseek/deepseek-v4.1-flash-1214:nitro"
    openrouter_study_model: str = "deepseek/deepseek-v4.1-flash-1214"
    openrouter_summarizer_model: str = "deepseek/deepseek-v4.1-flash-1214"
    openrouter_vlm_model: str = "deepseek/deepseek-v4.1-flash-1214"
    openrouter_summarizer_thinking: bool = False
    gemini_video_model: str = "google/gemini-helium"
    gemini_video_service_tier: Literal["flex", "default"] = "flex"

    yt_player_client: str = ""
    yt_js_runtime: str = "deno"
    yt_deno_path: str = ""
    yt_cookies_browser: str = ""
    yt_cookies_profile: str = ""
    yt_cookies_file: str = ""
    yt_cookies_keyring: str = ""
    yt_cookies_container: str = ""

    embedding_model: str = "BAAI/bge-large-en-v1.5"
    embed_model: str = "qwen/qwen3-embedding-8b"
    embed_dimensions: int = 1024
    embed_batch_size: int = 32
    embed_max_concurrency: int = 8
    query_instruction: str = (
        "Instruct: Retrieve passages from the uploaded study materials that answer "
        "the user's question or provide evidence needed to answer it.\nQuery: "
    )

settings = Settings()
