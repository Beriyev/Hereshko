import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from app.core.chunking import ChildChunk
from app.services.rag.weaviate_service import WeaviateService


class ChildOrderTests(unittest.TestCase):
    def setUp(self):
        self.service = WeaviateService.__new__(WeaviateService)
        self.collection = Mock()
        self.service.client = Mock()
        self.service.client.collections.get.return_value = self.collection
        self.properties = {
            "child_id": "child", "parent_id": "parent", "document_id": "doc",
            "notebook_id": "notebook", "content": "text", "source_type": "pdf",
            "source_name": "source", "source_identifier": "source-id",
        }

    def test_order_round_trip_and_legacy_record(self):
        child = ChildChunk(**self.properties, order=2, locations=[{"page_number": 4}])
        self.service.insert_child(child, [0.1])
        self.assertEqual(self.collection.data.insert.call_args.kwargs["properties"]["order"], 2)
        saved = self.collection.data.insert.call_args.kwargs["properties"]
        self.collection.query.hybrid.return_value.objects = [
            SimpleNamespace(properties=saved),
            SimpleNamespace(properties=self.properties),
        ]
        children = self.service.retrieve_chunks("query", [0.1], "notebook")
        self.assertEqual([item.order for item in children], [2, None])
        self.assertEqual(children[0].locations[0].page_number, 4)
        self.assertEqual(children[1].locations, [])
        self.service.insert_child(ChildChunk(**self.properties), [0.1])
        self.assertNotIn("order", self.collection.data.insert.call_args.kwargs["properties"])

    def test_existing_collection_adds_missing_property_once(self):
        self.service.client.collections.exists.return_value = True
        self.collection.config.get.return_value.properties = []
        self.service.create_collection()
        self.assertEqual(
            {call.args[0].name for call in self.collection.config.add_property.call_args_list},
            {"order", "locations"},
        )
        self.collection.config.reset_mock()
        self.collection.config.get.return_value.properties = [SimpleNamespace(name="order"), SimpleNamespace(name="locations")]
        self.service.create_collection()
        self.collection.config.add_property.assert_not_called()

    def test_new_child_collection_has_order(self):
        self.service.client.collections.exists.side_effect = [True, False]
        self.service.create_collection()
        properties = self.service.client.collections.create.call_args.kwargs["properties"]
        self.assertIn("order", [prop.name for prop in properties])


if __name__ == "__main__":
    unittest.main()
