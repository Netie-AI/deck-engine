"""Past mistake: engine.preview governed the deck but never ran the craft critic."""


def preview(spec):
    from deck_engine import critic

    info, measured, fits, eff_spec = spec, [], [], spec
    report = critic.review(info, measured, fits, eff_spec)
    return {"report": report}
