from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.kb_article import KBArticle
from app.models.kb_chunk import KBChunk
from app.services.kb_ingestion import embed_texts


async def retrieve_chunks(db: AsyncSession, text: str) -> list[dict]:
    vector = (await embed_texts([text]))[0]
    distance = KBChunk.embedding.cosine_distance(vector)

    query = (
        select(
            KBChunk.id.label("chunk_id"),
            KBChunk.article_id,
            KBArticle.title,
            KBChunk.content,
            (1 - distance).label("similarity"),
        )
        .join(KBArticle, KBArticle.id == KBChunk.article_id)
        .where(
            KBArticle.is_published.is_(True),
            KBArticle.ingestion_status == "ready",
            distance <= 1 - settings.KB_SIMILARITY_THRESHOLD,
        )
        .order_by(distance, KBChunk.id)
        .limit(settings.KB_TOP_K)
    )


    result = await db.execute(query)
    return [dict(row) for row in result.mappings()]
