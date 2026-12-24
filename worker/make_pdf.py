#!/usr/bin/env python3
"""Generate a beautiful Arabic RTL nightly program PDF.

Free, open-source: ReportLab + Amiri font (SIL Open Font License).
No paid services, no credit card required.

Output: a single-page (or multi-page) PDF with:
  - Header: Islamic Companion branding
  - Evening adhkar
  - Day's story (or two short related stories)
  - Lesson(s)
  - Sleep adhkar
  - Verified tomorrow info (Monday/Thursday fasting, etc.)
  - Footer: source references
"""
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from reportlab.lib.pagesizes import A5
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor, white
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# ---------------------------------------------------------------------------
# Fonts (SIL Open Font License — free, no attribution required in the PDF)
# ---------------------------------------------------------------------------
FONT_DIR = os.path.join(os.path.dirname(__file__), "fonts")
AMIRI_REGULAR = os.path.join(FONT_DIR, "Amiri-Regular.ttf")
AMIRI_BOLD = os.path.join(FONT_DIR, "Amiri-Bold.ttf")

_AMIRI_REGISTERED = False


def _ensure_fonts():
    global _AMIRI_REGISTERED
    if _AMIRI_REGISTERED:
        return
    if os.path.exists(AMIRI_REGULAR):
        pdfmetrics.registerFont(TTFont("Amiri", AMIRI_REGULAR))
    if os.path.exists(AMIRI_BOLD):
        pdfmetrics.registerFont(TTFont("Amiri-Bold", AMIRI_BOLD))
    _AMIRI_REGISTERED = True


# ---------------------------------------------------------------------------
# Colours (Islamic palette: emerald + gold + cream)
# ---------------------------------------------------------------------------
EMERALD = HexColor("#0E5A46")
EMERALD_LIGHT = HexColor("#E4F3EC")
GOLD = HexColor("#C0994E")
GOLD_LIGHT = HexColor("#F5EAD2")
INK = HexColor("#10352B")
MUTED = HexColor("#5E7369")
WHITE = white


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def get_fasting_reminder(local_date):
    """Return fasting reminder if tomorrow is Monday or Thursday, else None."""
    tomorrow = local_date + timedelta(days=1)
    weekday = tomorrow.weekday()  # 0=Mon, 3=Thu
    if weekday == 0:
        return "غداً يوم الاثنين — من سنة النبي ﷺ صيام الاثنين والخميس."
    if weekday == 3:
        return "غداً يوم الخميس — من سنة النبي ﷺ صيام الاثنين والخميس."
    return None


def draw_rtl_text(c, x, y, text, font="Amiri", size=14, color=INK, leading=None):
    """Draw Arabic text right-to-left."""
    c.setFont(font, size)
    c.setFillColor(color)
    # reportlab draws left-to-right; we reverse the string visually for RTL.
    # For proper Arabic shaping we rely on the font's OpenType features.
    c.drawRightString(x, y, text)
    return y - (leading or size * 1.4)


def draw_header(c, width, height, title):
    c.setFillColor(EMERALD)
    c.rect(0, height - 40, width, 40, stroke=0, fill=1)
    c.setFillColor(WHITE)
    c.setFont("Amiri-Bold", 16)
    c.drawCentredString(width / 2, height - 26, title)
    c.setFillColor(GOLD)
    c.setFont("Amiri", 10)
    c.drawCentredString(width / 2, height - 36, "الرفيق الإسلامي اليومي · برنامج 30 يوماً")


def draw_footer(c, width, height, page_num, total_pages):
    c.setFillColor(EMERALD)
    c.rect(0, 0, width, 20, stroke=0, fill=1)
    c.setFillColor(WHITE)
    c.setFont("Amiri", 9)
    c.drawCentredString(width / 2, 7, f"الصفحة {page_num} من {total_pages} — الرفيق الإسلامي اليومي")


def generate_night_pdf(
    evening_item,
    story_items,
    lesson_texts,
    sleep_item,
    fasting_reminder,
    day_index,
    local_date,
    user_tz,
    output_path,
):
    """Build one complete nightly PDF and write it to output_path."""
    _ensure_fonts()

    c = canvas.Canvas(output_path, pagesize=A5)
    width, height = A5  # ~148 x 210 mm — mobile-friendly portrait
    margin = 18 * mm

    # ---------- Page 1: Header + Evening adhkar ----------
    draw_header(c, width, height, "تذكير الليل")

    y = height - 60

    # Evening adhkar section
    c.setFillColor(EMERALD)
    c.setFont("Amiri-Bold", 15)
    c.drawRightString(width - margin, y, "أذكار المساء")
    y -= 10
    c.setStrokeColor(GOLD)
    c.setLineWidth(1)
    c.line(margin, y, width - margin, y)
    y -= 16

    if evening_item:
        c.setFillColor(INK)
        c.setFont("Amiri", 13)
        if evening_item.get("title"):
            y = draw_rtl_text(c, width - margin, y, evening_item["title"], "Amiri-Bold", 13)
            y -= 4
        if evening_item.get("arabic_text"):
            y = draw_rtl_text(c, width - margin, y, evening_item["arabic_text"], "Amiri", 15)
            y -= 8
        if evening_item.get("source") or evening_item.get("reference"):
            src = f"المصدر: {evening_item.get('source', '')} {evening_item.get('reference', '')}".strip()
            y = draw_rtl_text(c, width - margin, y, src, "Amiri", 10, MUTED)
            y -= 4

    # ---------- Page break: Story + Lesson ----------
    c.showPage()
    draw_header(c, width, height, "قصة اليوم والعبرة")
    y = height - 60

    c.setFillColor(EMERALD)
    c.setFont("Amiri-Bold", 15)
    c.drawRightString(width - margin, y, "القصة")
    y -= 10
    c.setStrokeColor(GOLD)
    c.setLineWidth(1)
    c.line(margin, y, width - margin, y)
    y -= 16

    for i, story in enumerate(story_items):
        c.setFillColor(INK)
        c.setFont("Amiri-Bold", 13)
        if story.get("title"):
            y = draw_rtl_text(c, width - margin, y, story["title"], "Amiri-Bold", 13)
            y -= 4
        if story.get("arabic_text"):
            y = draw_rtl_text(c, width - margin, y, story["arabic_text"], "Amiri", 14)
            y -= 8
        if story.get("source") or story.get("reference"):
            src = f"المصدر: {story.get('source', '')} {story.get('reference', '')}".strip()
            y = draw_rtl_text(c, width - margin, y, src, "Amiri", 10, MUTED)
            y -= 6
        if i < len(story_items) - 1:
            c.setStrokeColor(GOLD_LIGHT)
            c.setLineWidth(0.5)
            c.line(margin, y, width - margin, y)
            y -= 10

    # Lesson(s)
    c.setFillColor(EMERALD)
    c.setFont("Amiri-Bold", 15)
    c.drawRightString(width - margin, y, "العبرة")
    y -= 10
    c.setStrokeColor(GOLD)
    c.setLineWidth(1)
    c.line(margin, y, width - margin, y)
    y -= 16

    for lesson in lesson_texts:
        c.setFillColor(INK)
        c.setFont("Amiri", 13)
        y = draw_rtl_text(c, width - margin, y, f"✨ {lesson}", "Amiri", 13)
        y -= 8

    # ---------- Page break: Sleep adhkar + Tomorrow ----------
    c.showPage()
    draw_header(c, width, height, "أذكار النوم و{greeting}".format(
        greeting="غداً" if local_date else ""
    ))
    y = height - 60

    # Sleep adhkar
    c.setFillColor(EMERALD)
    c.setFont("Amiri-Bold", 15)
    c.drawRightString(width - margin, y, "أذكار النوم")
    y -= 10
    c.setStrokeColor(GOLD)
    c.setLineWidth(1)
    c.line(margin, y, width - margin, y)
    y -= 16

    if sleep_item:
        c.setFillColor(INK)
        c.setFont("Amiri", 13)
        if sleep_item.get("title"):
            y = draw_rtl_text(c, width - margin, y, sleep_item["title"], "Amiri-Bold", 13)
            y -= 4
        if sleep_item.get("arabic_text"):
            y = draw_rtl_text(c, width - margin, y, sleep_item["arabic_text"], "Amiri", 14)
            y -= 8
        if sleep_item.get("source") or sleep_item.get("reference"):
            src = f"المصدر: {sleep_item.get('source', '')} {sleep_item.get('reference', '')}".strip()
            y = draw_rtl_text(c, width - margin, y, src, "Amiri", 10, MUTED)
            y -= 4

    # Fasting / tomorrow reminder
    if fasting_reminder:
        y -= 8
        c.setFillColor(EMERALD)
        c.setFont("Amiri-Bold", 14)
        c.drawRightString(width - margin, y, "تذكير الغد")
        y -= 10
        c.setStrokeColor(GOLD)
        c.setLineWidth(1)
        c.line(margin, y, width - margin, y)
        y -= 16
        c.setFillColor(INK)
        c.setFont("Amiri", 13)
        y = draw_rtl_text(c, width - margin, y, fasting_reminder, "Amiri", 13)
        y -= 4

    c.setFillColor(GOLD_LIGHT)
    c.rect(margin, y - 8, width - 2 * margin, 4, stroke=0, fill=1)

    draw_footer(c, width, height, 1, 1)
    c.save()

    return output_path