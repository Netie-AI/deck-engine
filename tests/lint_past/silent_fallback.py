"""Past mistake: write() kept arrange() as a model-designed alternative (PR 143)."""


def arrange(blocks, k):
    return "panels", blocks


def write(blocks):
    alts = []
    alts.append(arrange(blocks, 0))
    return alts
