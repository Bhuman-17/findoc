"""LlamaIndex's supported KV interface, scoped dynamically per current owner.

Only vectors are stored. Text/query values become hashes inside cache keys; no
cache enumeration is exposed. Authorization of source nodes precedes retrieval.
"""
import asyncio
from hashlib import sha256
import math
from app.core.settings import settings
from app.db.scope import PRINCIPAL
from app.services import cache_service as cache


def embedding_cache():
    if not cache.enabled(): return None
    from llama_index.core.storage.kvstore.types import BaseKVStore

    class ScopedEmbeddings(BaseKVStore):
        def identity(self,key,collection):
            return {'text_hash':sha256(key.encode()).hexdigest(),'collection':collection,
                'provider':settings.llm_provider,'model':settings.embedding_model,'dimension':settings.embed_dim,
                'endpoint_hash':sha256(settings.model_endpoint.encode()).hexdigest(),
                'api_version':settings.provider_version,'version':'llama-kv-v1'}
        def get(self,key,collection='data'):
            owner=PRINCIPAL.get()
            if not owner:return None
            value=cache.get('embeddings',self.identity(key,collection),owner=owner)
            if not isinstance(value,dict) or len(value)!=1:return None
            vector=next(iter(value.values()))
            if not isinstance(vector,list) or len(vector)!=settings.embed_dim or not all(
                isinstance(v,(int,float)) and math.isfinite(v) for v in vector):return None
            cache._count('embedding_calls_avoided')
            return value
        def put(self,key,val,collection='data'):
            owner=PRINCIPAL.get()
            if owner:cache.put('embeddings',self.identity(key,collection),val,ttl=86400,owner=owner)
        def delete(self,key,collection='data'):
            owner=PRINCIPAL.get()
            return bool(owner) and cache.invalidate('embeddings',self.identity(key,collection),owner=owner)
        def get_all(self,collection='data'):
            raise NotImplementedError('Private embedding enumeration is disabled')
        async def aget(self,key,collection='data'):
            return await asyncio.to_thread(self.get,key,collection)
        async def aput(self,key,val,collection='data'):
            return await asyncio.to_thread(self.put,key,val,collection)
        async def adelete(self,key,collection='data'):
            return await asyncio.to_thread(self.delete,key,collection)
        async def aget_all(self,collection='data'):
            raise NotImplementedError('Private embedding enumeration is disabled')
    return ScopedEmbeddings()
