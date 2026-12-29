HOW = {"huawei-red": {"msg_style": "rail", "bg_tone": "white"}}
LOOKS = tuple(HOW)


def pack_cycle():
    from ..style import list_packs
    names = [p["name"] for p in list_packs("deck")]
    return [n for n in LOOKS if n in names]
