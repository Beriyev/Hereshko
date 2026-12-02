import unittest
from unittest.mock import Mock, patch

from app.main import app, lifespan


class ModelWarmupTests(unittest.IsolatedAsyncioTestCase):
    async def test_models_are_warmed_before_startup_completes(self):
        reranker = Mock()
        with patch("app.main.init_db"), \
             patch("app.main.embed_query") as embed, \
             patch("app.main.initialize_reranker", return_value=reranker), \
             patch("app.main.close_weaviate_service"):
            async with lifespan(app):
                embed.assert_called_once_with("Warm-up query")
                reranker.rerank.assert_called_once_with("Warm-up query", ["Warm-up text"])


if __name__ == "__main__":
    unittest.main()
