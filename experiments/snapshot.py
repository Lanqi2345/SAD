"""Export a read-only PostgreSQL Place snapshot; never seed/migrate/write the DB."""
from experiments.common import ROOT, write_json
from app.repositories.db import SessionLocal
from app.models import Place
from app.services.trips import place_data
from sqlalchemy import select, text


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default=str(ROOT/'output'/'poc'/'places_snapshot.json'))
    args = parser.parse_args()
    with SessionLocal() as db:
        db.execute(text('SET TRANSACTION READ ONLY'))
        records = [place_data(p) for p in db.scalars(select(Place).order_by(Place.id))]
        db.rollback()
    write_json(args.output, records)
    print(f'Exported {len(records)} public place records to {args.output}')


if __name__ == '__main__':
    main()
