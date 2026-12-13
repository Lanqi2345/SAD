from app.schemas import TripInput


def inputs(**fields):
    return TripInput.model_validate({"name": "旅行", "city": "杭州", "first": "2027-04-03",
                                     "last": "2027-04-03", **fields})


def places():
    return {key: dict(id=key, name=key, city="杭州", category=category, aliases=[], map_poi=None,
                      minimum_stay=30, suggested_stay=60)
            for key, category in (("a", "历史文化"), ("b", "自然风光"))}

