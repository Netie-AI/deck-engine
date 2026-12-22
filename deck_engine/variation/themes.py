"""Eight WCAG-AA visual themes. Dataset-agnostic: colours and type only, no domain meaning."""
from __future__ import annotations

from dataclasses import dataclass, field


def _chan(c: float) -> float:
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_color: str) -> float:
    h = (hex_color or "").lstrip("#")
    if len(h) != 6:
        return 0.0
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return 0.2126 * _chan(r) + 0.7152 * _chan(g) + 0.0722 * _chan(b)


def contrast_ratio(a: str, b: str) -> float:
    L1, L2 = luminance(a), luminance(b)
    hi, lo = (L1, L2) if L1 >= L2 else (L2, L1)
    return (hi + 0.05) / (lo + 0.05)


def is_hex(s) -> bool:
    if not isinstance(s, str) or not s.startswith("#") or len(s) != 7:
        return False
    try:
        int(s[1:], 16)
        return True
    except ValueError:
        return False


@dataclass(frozen=True)
class Theme:
    id: str
    label: str
    bg: str
    surface: str
    surface2: str
    text: str
    muted: str
    accent: str
    accent2: str
    on_accent: str
    border: str
    positive: str
    negative: str
    warning: str
    series: tuple[str, ...]
    font_display: str
    font_body: str
    font_num: str
    chrome: str
    dark: bool = False
    notes: str = ""
    spacing: dict = field(default_factory=lambda: {
        "xs": 8, "sm": 12, "md": 16, "lg": 24, "xl": 32, "xxl": 48,
        "margin": 48, "gutter": 20,
    })

    def series_at(self, i: int) -> str:
        return self.series[i % len(self.series)]

    def css_vars(self) -> str:
        keys = ("bg", "surface", "surface2", "text", "muted", "accent", "accent2",
                "on_accent", "border", "positive", "negative", "warning")
        parts = [f"--{k}: {getattr(self, k)};" for k in keys]
        parts.append(f"--font-display: {self.font_display};")
        parts.append(f"--font-body: {self.font_body};")
        parts.append(f"--font-num: {self.font_num};")
        return " ".join(parts)


# Contrast floor: body text 4.5:1 on bg and surface; large/accent fills 4.5:1 with on_accent.
# Muted labels also hold 4.5:1 so captions stay readable at 14px.

THEMES: dict[str, Theme] = {
    "editorial_light": Theme(
        id="editorial_light",
        label="Editorial Light",
        bg="#F6F1E8", surface="#FFFCF7", surface2="#EFE7D8",
        text="#1C1915", muted="#5A5348",
        accent="#7A1F3D", accent2="#1E3A5F", on_accent="#FFFFFF",
        border="#D9D0C0", positive="#14532D", negative="#9F1239", warning="#92400E",
        series=("#7A1F3D", "#1E3A5F", "#B45309", "#14532D", "#5B21B6", "#0F766E"),
        font_display="Georgia, 'Times New Roman', serif",
        font_body="Calibri, 'Segoe UI', sans-serif",
        font_num="Calibri, 'Segoe UI', sans-serif",
        chrome="rule",
        notes="Warm paper, serif display, magazine thesis pages.",
    ),
    "executive_slate": Theme(
        id="executive_slate",
        label="Executive Slate",
        bg="#EEF2F6", surface="#FFFFFF", surface2="#E2E8F0",
        text="#0F172A", muted="#475569",
        accent="#1E3A8A", accent2="#B45309", on_accent="#FFFFFF",
        border="#CBD5E1", positive="#166534", negative="#B91C1C", warning="#B45309",
        series=("#1E3A8A", "#B45309", "#0F766E", "#7C2D12", "#334155", "#6D28D9"),
        font_display="Calibri, 'Segoe UI', sans-serif",
        font_body="Calibri, 'Segoe UI', sans-serif",
        font_num="Calibri, 'Segoe UI', sans-serif",
        chrome="headerbar",
        notes="Navy header bar, gold as a series accent, board-pack density.",
    ),
    "warm_consulting": Theme(
        id="warm_consulting",
        label="Warm Consulting",
        bg="#FFFBF5", surface="#FFFFFF", surface2="#F3E8D8",
        text="#1C1410", muted="#57534E",
        accent="#9A3412", accent2="#1F4D3A", on_accent="#FFFFFF",
        border="#E7D5C0", positive="#166534", negative="#9F1239", warning="#B45309",
        series=("#9A3412", "#1F4D3A", "#1E3A5F", "#A16207", "#7C2D12", "#0F766E"),
        font_display="Georgia, 'Times New Roman', serif",
        font_body="Calibri, 'Segoe UI', sans-serif",
        font_num="Calibri, 'Segoe UI', sans-serif",
        chrome="minimal",
        notes="Terracotta plus forest, wide margins, one-claim pages.",
    ),
    "boardroom_dark": Theme(
        id="boardroom_dark",
        label="Boardroom Dark",
        bg="#12151C", surface="#1C212B", surface2="#2A3140",
        text="#E8ECF2", muted="#C5CDD8",
        accent="#3B82F6", accent2="#F59E0B", on_accent="#0B1220",
        border="#3A4254", positive="#34D399", negative="#F87171", warning="#FBBF24",
        series=("#3B82F6", "#F59E0B", "#34D399", "#F472B6", "#A78BFA", "#22D3EE"),
        font_display="Calibri, 'Segoe UI', sans-serif",
        font_body="Calibri, 'Segoe UI', sans-serif",
        font_num="Calibri, 'Segoe UI', sans-serif",
        chrome="stripe",
        dark=True,
        notes="Dark slate, blue lead, high-contrast pills.",
    ),
    "emerald_fintech": Theme(
        id="emerald_fintech",
        label="Emerald Fintech",
        bg="#F1F7F4", surface="#FFFFFF", surface2="#DCECE4",
        text="#0B1F18", muted="#3F5C50",
        accent="#0F6E56", accent2="#1E3A8A", on_accent="#FFFFFF",
        border="#C5D9CE", positive="#166534", negative="#B91C1C", warning="#B45309",
        series=("#0F6E56", "#1E3A8A", "#B45309", "#7C3AED", "#BE123C", "#0E7490"),
        font_display="Calibri, 'Segoe UI', sans-serif",
        font_body="Calibri, 'Segoe UI', sans-serif",
        font_num="Calibri, 'Segoe UI', sans-serif",
        chrome="rule",
        notes="Deep emerald lead, cool surfaces, product-ops reviews.",
    ),
    "industrial_blueprint": Theme(
        id="industrial_blueprint",
        label="Industrial Blueprint",
        bg="#0B1C2C", surface="#12263A", surface2="#1B3650",
        text="#E4EEF7", muted="#B7C9D9",
        accent="#38BDF8", accent2="#F8D57E", on_accent="#082032",
        border="#2A4A66", positive="#4ADE80", negative="#FB7185", warning="#FBBF24",
        series=("#38BDF8", "#F8D57E", "#4ADE80", "#FB7185", "#A78BFA", "#FB923C"),
        font_display="Calibri, 'Segoe UI', sans-serif",
        font_body="Calibri, 'Segoe UI', sans-serif",
        font_num="Calibri, 'Segoe UI', sans-serif",
        chrome="stripe",
        dark=True,
        notes="Blueprint navy, cyan grid accent, engineering reviews.",
    ),
    "nordic_minimal": Theme(
        id="nordic_minimal",
        label="Nordic Minimal",
        bg="#F7F7F4", surface="#FFFFFF", surface2="#ECECE6",
        text="#1A1A17", muted="#52524C",
        accent="#1F4D3A", accent2="#9A3412", on_accent="#FFFFFF",
        border="#D9D9D1", positive="#166534", negative="#9F1239", warning="#B45309",
        series=("#1F4D3A", "#9A3412", "#1E3A5F", "#57534E", "#0F766E", "#7C2D12"),
        font_display="Calibri, 'Segoe UI', sans-serif",
        font_body="Calibri, 'Segoe UI', sans-serif",
        font_num="Calibri, 'Segoe UI', sans-serif",
        chrome="minimal",
        notes="Quiet sage, large gaps, few ink marks.",
    ),
    "financial_print": Theme(
        id="financial_print",
        label="Financial Print",
        bg="#FFFFFF", surface="#F4F4F1", surface2="#E8E8E2",
        text="#111111", muted="#44403C",
        accent="#111111", accent2="#1E3A5F", on_accent="#FFFFFF",
        border="#222222", positive="#14532D", negative="#9F1239", warning="#92400E",
        series=("#111111", "#1E3A5F", "#7F1D1D", "#14532D", "#44403C", "#9A3412"),
        font_display="Georgia, 'Times New Roman', serif",
        font_body="Georgia, 'Times New Roman', serif",
        font_num="Calibri, 'Segoe UI', sans-serif",
        chrome="print",
        notes="Ink on paper, double rules, print-first hierarchy.",
    ),
}

THEME_IDS = tuple(THEMES.keys())


def get_theme(name: str | None) -> Theme:
    if name and name in THEMES:
        return THEMES[name]
    return THEMES["editorial_light"]


def contrast_report(theme: Theme) -> list[dict]:
    """Pairs that must clear WCAG AA. Body text 4.5:1; on-accent 4.5:1."""
    pairs = [
        ("text/bg", theme.text, theme.bg, 4.5),
        ("text/surface", theme.text, theme.surface, 4.5),
        ("muted/bg", theme.muted, theme.bg, 4.5),
        ("muted/surface", theme.muted, theme.surface, 4.5),
        ("on_accent/accent", theme.on_accent, theme.accent, 4.5),
        ("positive/bg", theme.positive, theme.bg, 3.0),
        ("negative/bg", theme.negative, theme.bg, 3.0),
    ]
    out = []
    for name, a, b, floor in pairs:
        ratio = round(contrast_ratio(a, b), 3)
        out.append({"pair": name, "a": a, "b": b, "ratio": ratio, "floor": floor, "ok": ratio >= floor})
    return out


def verify_theme(theme: Theme) -> list[str]:
    return [f"{theme.id} {r['pair']} {r['ratio']} < {r['floor']}" for r in contrast_report(theme) if not r["ok"]]


def verify_all() -> list[str]:
    errs = []
    for t in THEMES.values():
        for key in ("bg", "surface", "surface2", "text", "muted", "accent", "accent2",
                    "on_accent", "border", "positive", "negative", "warning"):
            val = getattr(t, key)
            if not is_hex(val):
                errs.append(f"{t.id}.{key} is not #RRGGBB")
        for i, c in enumerate(t.series):
            if not is_hex(c):
                errs.append(f"{t.id}.series[{i}] is not #RRGGBB")
        errs.extend(verify_theme(t))
    return errs
