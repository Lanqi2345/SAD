from app.services.generation_trace import emit, traced
from functools import lru_cache
import os
import re

from sqlalchemy import delete, func, select

from app.core.config import MODEL_CACHE, MODEL_NAME
from app.models import Chunk, Knowledge, Place


@lru_cache(maxsize=1)
def model():
    os.environ.setdefault("HF_HOME", MODEL_CACHE)
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL_NAME, device="cpu", cache_folder=MODEL_CACHE,
                               local_files_only=True, trust_remote_code=False)


def chunks(text):
    cleaned = re.sub(r"\s+", " ", text).strip()
    for offset in range(0, len(cleaned), 320):
        yield cleaned[max(0, offset - 48):offset + 320]


def index_document(db, document):
    pieces = list(chunks(document.content))
    vectors = model().encode(pieces, normalize_embeddings=True)
    db.execute(delete(Chunk).where(Chunk.document_id == document.id))
    db.add_all([Chunk(document_id=document.id, position=index, text=piece, model=MODEL_NAME,
                      embedding=vector.tolist()) for index, (piece, vector) in enumerate(zip(pieces, vectors))])


def latest_documents():
    return select(Knowledge.place_id, Knowledge.source, func.max(Knowledge.version).label("version")).group_by(
        Knowledge.place_id, Knowledge.source).subquery()


@traced('local.retrieve', 'city', 'query', 'place_ids', 'category', 'limit')
def retrieve(db, city, query, *, place_ids=(), category=None, limit=10):
    vector = model().encode("为这个句子生成表示以用于检索相关文章：" + query,
                            normalize_embeddings=True).tolist()
    distance = Chunk.embedding.cosine_distance(vector)
    latest = latest_documents()
    statement = (select(Chunk, Knowledge, distance.label("distance"))
                 .join(Knowledge, Chunk.document_id == Knowledge.id).join(Place)
                 .join(latest, (latest.c.place_id == Knowledge.place_id) & (latest.c.source == Knowledge.source)
                       & (latest.c.version == Knowledge.version))
                 .where(Place.city == city, Chunk.model == MODEL_NAME))
    if place_ids:
        statement = statement.where(Place.id.in_(place_ids))
    if category:
        statement = statement.where(Place.category == category)
    return [dict(id=f"{doc.id}:{chunk.position}", place_id=doc.place_id, text=chunk.text,
                 source=doc.source, version=doc.version, verified=doc.verified,
                 retrieved_at=doc.updated_at.isoformat(),
                 valid_from=str(doc.valid_from) if doc.valid_from else None,
                 valid_to=str(doc.valid_to) if doc.valid_to else None, score=1 - score)
            for chunk, doc, score in db.execute(statement.order_by(distance).limit(limit))]

