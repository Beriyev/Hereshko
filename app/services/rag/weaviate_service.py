import asyncio

import weaviate
from weaviate.classes.init import AdditionalConfig, Timeout 
from weaviate.classes.query import Filter, Sort
from weaviate.classes.config import Tokenization
from app.core.chunking import Chunk, ParentChunk, ChildChunk
from app.core.exceptions import IngestionError, RetrievalError
from typing import cast
from app.core.normalization import SourceType
import json

class WeaviateService:
    def __init__(self) -> None:
        self.client = weaviate.connect_to_local(
            additional_config=AdditionalConfig(
                timeout=Timeout(
                    init = 120,
                    insert = 120,
                    query = 30
                )
            )
        )
        try:
            self.create_collection()
        except Exception:
            self.client.close()
            raise

    def close(self) -> None:
        self.client.close()

    def create_collection(self) -> None:
        if not self.client.collections.exists("ParentChunks"):
            self.client.collections.create(
                name="ParentChunks",
                vector_config=weaviate.classes.config.Configure.Vectors.self_provided(),
                properties=[
                    weaviate.classes.config.Property(name="parent_id", data_type=weaviate.classes.config.DataType.TEXT, tokenization=Tokenization.FIELD),
                    weaviate.classes.config.Property(name="document_id", data_type=weaviate.classes.config.DataType.TEXT, tokenization=Tokenization.FIELD),
                    weaviate.classes.config.Property(name="notebook_id", data_type=weaviate.classes.config.DataType.TEXT, tokenization=Tokenization.FIELD),
                    weaviate.classes.config.Property(name="content", data_type=weaviate.classes.config.DataType.TEXT),
                    weaviate.classes.config.Property(name="source_type", data_type=weaviate.classes.config.DataType.TEXT),
                    weaviate.classes.config.Property(name="source_name", data_type=weaviate.classes.config.DataType.TEXT),
                    weaviate.classes.config.Property(name="source_identifier", data_type=weaviate.classes.config.DataType.TEXT),
                    weaviate.classes.config.Property(name="locations", data_type=weaviate.classes.config.DataType.TEXT),
                    weaviate.classes.config.Property(name="blocks", data_type=weaviate.classes.config.DataType.TEXT),
                ],
            )

        if not self.client.collections.exists("ChildChunks"):
            self.client.collections.create(
                name="ChildChunks",
                vector_config=weaviate.classes.config.Configure.Vectors.self_provided(),
                properties=[
                    weaviate.classes.config.Property(name="child_id", data_type=weaviate.classes.config.DataType.TEXT, tokenization=Tokenization.FIELD),
                    weaviate.classes.config.Property(name="parent_id", data_type=weaviate.classes.config.DataType.TEXT, tokenization=Tokenization.FIELD),
                    weaviate.classes.config.Property(name="order", data_type=weaviate.classes.config.DataType.INT),
                    weaviate.classes.config.Property(name="locations", data_type=weaviate.classes.config.DataType.TEXT),
                    weaviate.classes.config.Property(name="document_id", data_type=weaviate.classes.config.DataType.TEXT, tokenization=Tokenization.FIELD),
                    weaviate.classes.config.Property(name="notebook_id", data_type=weaviate.classes.config.DataType.TEXT, tokenization=Tokenization.FIELD),
                    weaviate.classes.config.Property(name="content", data_type=weaviate.classes.config.DataType.TEXT),
                    weaviate.classes.config.Property(name="source_type", data_type=weaviate.classes.config.DataType.TEXT),
                    weaviate.classes.config.Property(name="source_name", data_type=weaviate.classes.config.DataType.TEXT),
                    weaviate.classes.config.Property(name="source_identifier", data_type=weaviate.classes.config.DataType.TEXT),
                ],
            )
        else:
            collection = self.client.collections.get("ChildChunks")
            existing_properties = {prop.name for prop in collection.config.get().properties}
            for name, data_type in (("order", weaviate.classes.config.DataType.INT),
                                    ("locations", weaviate.classes.config.DataType.TEXT)):
                if name not in existing_properties:
                    collection.config.add_property(
                        weaviate.classes.config.Property(name=name, data_type=data_type)
                    )

    def reset_collection(self) -> None:
        self.client.collections.delete("Chunks")
        self.create_collection()

    def insert_parent(self, parent: ParentChunk) -> None:
        collection = self.client.collections.get("ParentChunks")
        data = parent.model_dump(mode="json")
        try:
            collection.data.insert(
                uuid=parent.parent_id,
                properties={
                    "parent_id": parent.parent_id,
                    "document_id": parent.document_id,
                    "notebook_id": parent.notebook_id,
                    "content": parent.content,
                    "source_type": parent.source_type.value,
                    "source_name": parent.source_name,
                    "source_identifier": parent.source_identifier,
                    "locations": json.dumps(data["locations"]),
                    "blocks": json.dumps(data["blocks"]),
                },
            )
        except Exception as error:
            raise IngestionError(f"Failed to insert parent chunk: {error}") from error

    def insert_child(self, child: ChildChunk, embedding: list[float]) -> None:
        collection = self.client.collections.get("ChildChunks")
        try:
            properties: dict[str, str | int] = {
                "child_id": child.child_id,
                "parent_id": child.parent_id,
                "document_id": child.document_id,
                "notebook_id": child.notebook_id,
                "content": child.content,
                "source_type": child.source_type.value,
                "source_name": child.source_name,
                "source_identifier": child.source_identifier,
                "locations": json.dumps(child.model_dump(mode="json")["locations"]),
            }
            if child.order is not None:
                properties["order"] = child.order
            collection.data.insert(
                uuid=child.child_id,
                properties=properties,
                vector=embedding,
            )
        except Exception as error:
            raise IngestionError(f"Failed to insert child chunk: {error}") from error

    def indexed_image_ids(self, document_id: str, block_ids: list[str]) -> set[str]:
        collection = self.client.collections.get("ChildChunks")
        response = collection.query.fetch_objects_by_ids(block_ids, limit=len(block_ids))
        return {
            str(child.uuid) for child in response.objects
            if child.properties.get("document_id") == document_id
        }

    def update_image_child(self, block_id: str, content: str, embedding: list[float]) -> None:
        collection = self.client.collections.get("ChildChunks")
        collection.data.update(uuid=block_id, properties={"content": content}, vector=embedding)

    def delete_document_chunks(self, document_id: str) -> None:
        parent_collection = self.client.collections.get("ParentChunks")
        child_collection = self.client.collections.get("ChildChunks")
        try:
            parent_collection.data.delete_many(
                where=Filter.by_property("document_id").equal(document_id)
            )
            child_collection.data.delete_many(
                where=Filter.by_property("document_id").equal(document_id)
            )
        except Exception as e:
            raise IngestionError(
                f"Failed to delete document chunks from Weaviate: {e}"
            ) from e

    def delete_notebook_chunks(self, notebook_id: str) -> None:
        parent_collection = self.client.collections.get("ParentChunks")
        child_collection = self.client.collections.get("ChildChunks")
        try:
            parent_collection.data.delete_many(
                where=Filter.by_property("notebook_id").equal(notebook_id)
            )
            child_collection.data.delete_many(
                where=Filter.by_property("notebook_id").equal(notebook_id)
            )
        except Exception as e:
            raise IngestionError(
                f"Failed to delete notebook chunks from Weaviate: {e}"
            ) from e

    async def retrieve_l1_chunks(
        self, query: str, notebook_id: str, seen_parent_ids: list[str] | None = None,
        parent_limit: int = 3, *, embedding: list[float],
        source_ids: list[str] | None = None,
    ) -> list[ChildChunk]:
        parent_ids = await self.retrieve_l1_parent_ids(
            query=query, notebook_id=notebook_id, seen_parent_ids=seen_parent_ids,
            parent_limit=parent_limit, embedding=embedding, source_ids=source_ids,
        )
        if not parent_ids:
            return []
        return await asyncio.to_thread(
            self.get_ordered_children, parent_ids=parent_ids,
            notebook_id=notebook_id, limit=None, source_ids=source_ids,
        )

    async def retrieve_l1_parent_ids(
        self, query: str, notebook_id: str, seen_parent_ids: list[str] | None = None,
        parent_limit: int = 3, *, embedding: list[float],
        source_ids: list[str] | None = None,
    ) -> list[str]:
        from app.services.rag.reranker import rerank_chunks

        retrieved_chunks = await asyncio.to_thread(
            self.retrieve_chunks,
            query=query,
            embeddings=embedding,
            notebook_id=notebook_id,
            limit=30,
            seen_parent_ids=seen_parent_ids,
            source_ids=source_ids,
        )
        if not retrieved_chunks:
            return []

        condensed_children = []

        parent_count_map = {}

        for chunk in retrieved_chunks:
            count = parent_count_map.get(chunk.parent_id,0)
            if count < 3:
                condensed_children.append(chunk)
                parent_count_map[chunk.parent_id] = count+1

        reranked_children = await rerank_chunks(query=query, chunks=condensed_children)
        parent_ids = dict.fromkeys(chunk.parent_id for chunk in reranked_children)
        return list(parent_ids)[:max(0, parent_limit)]

    def retrieve_chunks(
        self,
        query: str,
        embeddings: list[float],
        notebook_id: str,
        limit: int = 25,
        seen_parent_ids: list[str] | None = None,
        *,
        source_ids: list[str] | None = None,
    ) -> list[ChildChunk]:
        if source_ids == []:
            return []

        child_collection = self.client.collections.get("ChildChunks")
        filters = Filter.by_property("notebook_id").equal(notebook_id)
        if source_ids is not None:
            filters &= Filter.by_property("document_id").contains_any(source_ids)
        for parent_id in seen_parent_ids or []:
            filters &= Filter.by_property("parent_id").not_equal(parent_id)
        try:
            response_chunks = child_collection.query.hybrid(
                query=query,
                alpha=0.6,
                vector=embeddings,
                limit=limit,
                filters=filters
            )
        except Exception as e:
            raise RetrievalError(
                f"Failed to retrieve chunks from Weaviate: {e}:"
            ) from e
        child_chunk_list = []
        for chunk in response_chunks.objects:
            parent_id = cast(str, chunk.properties["parent_id"])
            child_chunk = ChildChunk(
                child_id=cast(str, chunk.properties["child_id"]),
                parent_id=parent_id,
                order=cast(int | None, chunk.properties.get("order")),
                locations=json.loads(cast(str, chunk.properties.get("locations") or "[]")),
                document_id=cast(str, chunk.properties["document_id"]),
                notebook_id=cast(str, chunk.properties["notebook_id"]),
                content=cast(str, chunk.properties["content"]),
                source_type=SourceType(cast(str, chunk.properties["source_type"])),
                source_name=cast(str, chunk.properties["source_name"]),
                source_identifier=cast(str, chunk.properties["source_identifier"])
            )
            child_chunk_list.append(child_chunk)
        return child_chunk_list

    def get_parents(self, children_list: list[ChildChunk], limit: int = 5) -> list[ParentChunk]:
        parents_id_set: set[str] = set()
        parent_ids: list[str] = []

        if limit <= 0:
            return []

        for child in children_list:
            if child.parent_id in parents_id_set:
                continue
            parents_id_set.add(child.parent_id)
            parent_ids.append(child.parent_id)
            if len(parent_ids) == limit:
                break

        return self.get_parents_by_ids(parent_ids)

    def get_parents_by_ids(self, parent_ids: list[str]) -> list[ParentChunk]:
        if not parent_ids:
            return []

        parent_collection = self.client.collections.get("ParentChunks")
        try:
            response = parent_collection.query.fetch_objects_by_ids(parent_ids, limit=len(parent_ids))
        except Exception as error:
            raise RetrievalError(f"Failed to fetch parent chunks: {error}") from error

        parent_chunk_list: list[ParentChunk] = []

        ordered_parents = []

        for parent_id in parent_ids:
            for parent in response.objects:
                if parent.properties["parent_id"]==parent_id:
                    ordered_parents.append(parent)
                    break
            else:
                raise RetrievalError(f"Parent chunk not found: {parent_id}")

        for parent in ordered_parents:
            properties = dict(parent.properties)
            properties["blocks"] = json.loads(cast(str, properties["blocks"]))
            properties["locations"] = json.loads(cast(str, properties["locations"]))
            parent_chunk_list.append(ParentChunk.model_validate(properties))

        return parent_chunk_list

    def get_ordered_children(
        self,
        children: list[ChildChunk] | None = None,
        *,
        notebook_id: str,
        parent_ids: list[str] | None = None,
        limit: int | None = 3,
        source_ids: list[str] | None = None,
    ) -> list[ChildChunk]:
        if (children is None) == (parent_ids is None):
            raise ValueError("Pass either children or parent_ids.")
        if children is not None:
            parent_ids = [child.parent_id for child in children]
        parent_ids = list(dict.fromkeys(parent_ids or []))
        if limit is not None:
            parent_ids = parent_ids[:max(0, limit)]
        if not parent_ids or source_ids == []:
            return []
        filters = Filter.by_property("notebook_id").equal(notebook_id)
        if source_ids is not None:
            filters &= Filter.by_property("document_id").contains_any(source_ids)
        collection = self.client.collections.get("ChildChunks")
        result: list[ChildChunk] = []
        try:
            for parent_id in parent_ids:
                parent_filter = filters & Filter.by_property("parent_id").equal(parent_id)
                offset = 0
                page_size = 100
                group: list[ChildChunk] = []
                while True:
                    response = collection.query.fetch_objects(
                        filters=parent_filter,
                        sort=Sort.by_property("order", ascending=True),
                        limit=page_size,
                        offset=offset,
                    )
                    for obj in response.objects:
                        properties = dict(obj.properties)
                        locations = json.loads(cast(str, properties.get("locations") or "[]"))
                        group.append(ChildChunk.model_validate({**properties, "locations": locations}))
                    if len(response.objects) < page_size:
                        break
                    offset += page_size
                if not group and source_ids is not None:
                    continue
                if not group or any(child.order is None for child in group):
                    raise RetrievalError("Child order is missing; reindex the source before searching it.")
                result.extend(group)
        except RetrievalError:
            raise
        except Exception as error:
            raise RetrievalError(f"Failed to fetch ordered child chunks: {error}") from error
        return result
        

        
