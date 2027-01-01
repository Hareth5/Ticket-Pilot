import asyncio
import html
import re
from datetime import datetime
from functools import lru_cache
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.config import settings
from app.models.kb_article import KBArticle
from app.models.kb_chunk import KBChunk


def split_article(title: str, content: str) -> list[str]:
    body = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", content)
    body = html.unescape(re.sub(r"<[^>]+>|[#*_`~]", " ", body))
    body = " ".join(body.split())

    if len(body) < 700:
        return [f"{title}\n{body}"]

    # Each new piece repeats the last 100 characters of the previous piece.
    chunks = []
    size = settings.KB_CHUNK_SIZE
    step = size - settings.KB_CHUNK_OVERLAP

    for start in range(0, len(body), step):
        chunks.append(f"{title}\n{body[start:start + size]}")
        if start + size >= len(body):
            break

    return chunks


@lru_cache(maxsize=1)
def _embedding_model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer("all-MiniLM-L6-v2", device="cpu")


async def load_embedding_model() -> None:
    await asyncio.to_thread(_embedding_model)


async def embed_texts(texts: list[str]) -> list[list[float]]:
    model = await asyncio.to_thread(_embedding_model)
    vectors = await asyncio.to_thread(model.encode, texts, normalize_embeddings=True)
    return vectors.tolist()


async def ingest_article(article_id: UUID, version: datetime, engine: AsyncEngine) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    try:
        async with sessions() as db:
            article = await db.get(KBArticle, article_id)
            if article is None or article.updated_at != version:
                return

            chunks = split_article(article.title, article.content)

        embeddings = await embed_texts(chunks)

        async with sessions() as db:
            article = await db.scalar(select(KBArticle).where(KBArticle.id == article_id).with_for_update())
            # A newer save may have started another task while embeddings were computed.
            if article is None or article.updated_at != version:
                return

            # Replace all old chunks together, after the new embeddings are ready.
            await db.execute(delete(KBChunk).where(KBChunk.article_id == article_id))
            db.add_all(KBChunk(article_id=article_id, content=chunk, chunk_index=index,
                               embedding=vector) for index, (chunk, vector) in enumerate(zip(chunks, embeddings)))

            article.ingestion_status = "ready"
            article.updated_at = version
            await db.commit()

    except Exception:
        async with sessions() as db:
            article = await db.scalar(select(KBArticle).where(KBArticle.id == article_id).with_for_update())
            if article is not None and article.updated_at == version:
                article.ingestion_status = "failed"
                article.updated_at = version
                await db.commit()
