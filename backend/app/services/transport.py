"""Only actual adjacent legs contribute; missing data never becomes a public zero."""

def planning_minutes(route):
    value=(route or {}).get('minutes')
    return value if isinstance(value,(int,float)) and not isinstance(value,bool) and value>=0 else 0


def traffic_summary(day,routes,boundary=None,hotel_required=False):
    stops=[a for a in day.activities if a.kind=='visit']
    legs=[routes.get(f'{day.date}/{a.id}/{b.id}') for a,b in zip(stops,stops[1:])]
    if hotel_required:
        legs.extend((boundary or {}).get(k) for k in ('outward','homeward'))
    unknown=sum(not r or r.get('minutes') is None or r.get('source')=='ai_estimate' and r.get('minutes')==0 for r in legs)
    estimated=sum(bool(r) and r.get('source')=='ai_estimate' and r.get('minutes') is not None for r in legs)
    known=sum(planning_minutes(r) for r in legs)
    return dict(transfer_minutes=None if unknown else known,known_transfer_minutes=known,
                unknown_transfer_legs=unknown,estimated_transfer_legs=estimated)
