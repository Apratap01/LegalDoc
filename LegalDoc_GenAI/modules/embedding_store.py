
import os
import uuid
import math

from dotenv import load_dotenv
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain.schema import Document
from pinecone import Pinecone

load_dotenv()

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")

EMBEDDING_MODEL = os.getenv(
    "EMBEDDING_MODEL",
    "models/gemini-embedding-001"
)

PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")
PINECONE_INDEX_NAME = os.getenv(
    "PINECONE_INDEX_NAME",
    "legaldoc-google-3072"
)

USE_PINECONE = bool(PINECONE_API_KEY)

if not GOOGLE_API_KEY:
    raise RuntimeError("GOOGLE_API_KEY is missing")

if not PINECONE_API_KEY:
    raise RuntimeError("PINECONE_API_KEY is missing")

pc = Pinecone(api_key=PINECONE_API_KEY)

_EMBEDDING_MODEL_INSTANCE = GoogleGenerativeAIEmbeddings(
    model=EMBEDDING_MODEL,
    google_api_key=GOOGLE_API_KEY,
    output_dimensionality=3072
)


def get_embedding_model():
    return _EMBEDDING_MODEL_INSTANCE


def init_pinecone_index(index_name=PINECONE_INDEX_NAME):
    return pc.Index(index_name)


def normalize_vector(vec):
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0:
        return vec
    return [float(x / norm) for x in vec]


def upsert_chunks_to_pinecone(
    chunks,
    metadatas=None,
    index_name=PINECONE_INDEX_NAME,
    namespace=None,
    batch_size=100
):
    embedder = get_embedding_model()
    embeddings = embedder.embed_documents(chunks)

    idx = init_pinecone_index(index_name)
    vectors_to_upsert = []
    returned_ids = []

    for i, emb in enumerate(embeddings):
        metadata = (
            metadatas[i].copy()
            if metadatas and i < len(metadatas)
            else {}
        )

        chunk_id = str(metadata.get("chunk_id", uuid.uuid4()))
        metadata["text"] = chunks[i]
        metadata["conversation_id"] = namespace

        vectors_to_upsert.append(
            (chunk_id, normalize_vector(emb), metadata)
        )
        returned_ids.append(chunk_id)

        if len(vectors_to_upsert) >= batch_size:
            idx.upsert(
                vectors=vectors_to_upsert,
                namespace=namespace
            )
            vectors_to_upsert = []

    if vectors_to_upsert:
        idx.upsert(
            vectors=vectors_to_upsert,
            namespace=namespace
        )

    return returned_ids


def query_pinecone(
    query,
    top_k=4,
    index_name=PINECONE_INDEX_NAME,
    namespace=None
):
    embedder = get_embedding_model()
    query_vector = embedder.embed_query(query)
    query_vector = normalize_vector(query_vector)

    idx = init_pinecone_index(index_name)

    result = idx.query(
        vector=query_vector,
        top_k=top_k,
        include_metadata=True,
        namespace=namespace
    )

    docs = []

    for match in result.matches:
        metadata = match.metadata or {}
        docs.append(
            Document(
                page_content=metadata.get("text", ""),
                metadata=metadata
            )
        )

    return docs


def delete_namespace_from_pinecone(
    index_name=PINECONE_INDEX_NAME,
    namespace=None
):
    if namespace:
        idx = init_pinecone_index(index_name)
        idx.delete(delete_all=True, namespace=namespace)
