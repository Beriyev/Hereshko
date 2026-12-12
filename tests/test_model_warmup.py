import unittest
from unittest.mock import patch

from app.main import app, lifespan


class ModelWarmupTests(unittest.IsolatedAsyncioTestCase):
    async def test_embedding_is_warmed_before_startup_completes(self):
        with patch("app.main.init_db"), \
             patch("app.main.embed_query") as embed, \
             patch("app.main.close_embeddings_client") as close_embeddings, \
             patch("app.main.close_weaviate_service"):
            async with lifespan(app):
                embed.assert_awaited_once_with("Warm-up query")
                close_embeddings.assert_not_awaited()
            close_embeddings.assert_awaited_once_with()


if __name__ == "__main__":
    unittest.main()
