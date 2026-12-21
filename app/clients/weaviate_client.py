from threading import Lock

from app.services.rag.weaviate_service import WeaviateService

service: WeaviateService | None = None
service_lock = Lock()

def get_weaviate_service() -> WeaviateService:
    global service
    with service_lock:
        if service is None:
            service = WeaviateService()
        return service

def close_weaviate_service() -> None:
    global service
    with service_lock:
        if service is not None:
            service.close()
            service = None


