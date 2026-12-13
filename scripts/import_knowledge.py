"""Import a versioned UTF-8 catalog and optionally rebuild local vectors."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.models import Knowledge, Place
from app.rag.local import index_document, model
from app.repositories.db import SessionLocal
from app.schemas import KnowledgeInput, PlaceInput
from sqlalchemy import select


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path, nargs="?")
    parser.add_argument("--index", action="store_true")
    parser.add_argument("--download-model", action="store_true")
    args = parser.parse_args()
    if args.download_model:
        from app.core.config import MODEL_CACHE, MODEL_NAME

        os.environ.setdefault("HF_HOME", MODEL_CACHE)
        from sentence_transformers import SentenceTransformer

        SentenceTransformer(MODEL_NAME, device="cpu", cache_folder=MODEL_CACHE, trust_remote_code=False)
        return
    if args.path is None:
        parser.error("provide a catalog or --download-model")
    payload = json.loads(args.path.read_text(encoding="utf-8-sig"))
    if args.index:
        model()
    with SessionLocal.begin() as db:
        for entry in payload:
            data = PlaceInput.model_validate(entry["place"])
            place = db.get(Place, data.id)
            if not place:
                db.add(Place(**data.model_dump()))
                db.flush()
            elif place.city != data.city:
                raise ValueError(f"City mismatch for existing place {place.id}")
            elif not place.map_poi and data.map_poi:
                place.map_poi = data.map_poi
            for item in entry["documents"]:
                record = KnowledgeInput.model_validate(item)
                values = dict(**record.model_dump(exclude={"facts"}), facts=record.facts.model_dump(mode="json"))
                doc = db.scalar(select(Knowledge).where(Knowledge.place_id == data.id, Knowledge.source == record.source,
                                                        Knowledge.version == record.version).with_for_update())
                if doc and any(getattr(doc, key) != value for key, value in values.items()):
                    raise ValueError(f"Existing material changed without a new version: {data.id} / {record.version}")
                if not doc:
                    doc = Knowledge(place_id=data.id, **values)
                    db.add(doc)
                    db.flush()
                if args.index:
                    index_document(db, doc)


if __name__ == "__main__":
    main()

