"""Builds the decorated Arabic RTL HTML reminder and converts it to PDF via Gotenberg.

Usage: python build_pdf.py [--out PATH]
Reads:  content_item.json (verified row from content_library)
Posts:  multipart to http://localhost:3000/forms/chromium/convert/html
"""
import json, os, subprocess, sys, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
ITEM_FILE = os.path.join(BASE, "content_item.json")
HTML_FILE = os.path.join(BASE, "index.html")
OUT_PDF = r"C:\n8n\pdf-test\sample.pdf"

CATEGORY_AR = {
    "morning_adhkar": "أذكار الصباح",
    "evening_adhkar": "أذكار المساء",
    "midday_hadith": "حديث وفائدة",
    "night_adhkar": "قصة وأذكار النوم",
    "quran": "تلاوة وذكر",
    "dua": "دعاء",
}

item = json.load(open(ITEM_FILE, encoding="utf-8"))[0]
cat_ar = CATEGORY_AR.get(item.get("category"), item.get("category") or "تذكير")
today = datetime.date.today().strftime("%Y-%m-%d")
title = item.get("title") or cat_ar
text = (item.get("arabic_text") or "").strip()
source = item.get("source") or ""
reference = item.get("reference") or ""
grade = item.get("grading") or ""

html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<style>
  @font-face {{ font-family: 'Amiri'; src: url('Amiri-Regular.ttf'); font-weight: 400; }}
  @font-face {{ font-family: 'Amiri'; src: url('Amiri-Bold.ttf'); font-weight: 700; }}
  @page {{ size: A4; margin: 0; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: 'Amiri', serif; background: #fbf8f0; color: #2f3a33; }}
  .page {{
    width: 210mm; min-height: 297mm; padding: 12mm;
    background:
      radial-gradient(circle at 0 0, rgba(31,93,63,.08), transparent 40%),
      radial-gradient(circle at 100% 100%, rgba(183,142,66,.10), transparent 40%),
      #fdfbf5;
  }}
  .frame {{
    border: 2px solid #b78e42; border-radius: 10mm; min-height: 273mm;
    padding: 12mm; position: relative;
    box-shadow: inset 0 0 0 3mm #ffffff, inset 0 0 0 3.6mm #e6d8b8;
    background: #fffdf8;
  }}
  .ornament {{ text-align: center; color: #b78e42; font-size: 18pt; letter-spacing: 6px; }}
  .header {{ text-align: center; margin: 4mm 0 2mm; }}
  .project {{ font-size: 13pt; color: #1f5d3f; font-weight: 700; }}
  .badge {{
    display: inline-block; margin: 4mm auto 0; padding: 1.5mm 8mm; border-radius: 20mm;
    background: #1f5d3f; color: #fdfbf5; font-size: 13pt; font-weight: 700;
  }}
  .meta {{ text-align: center; color: #7a6a45; font-size: 10.5pt; margin-top: 2mm; }}
  .divider {{ height: 1px; background: linear-gradient(to left, transparent, #b78e42, transparent); margin: 6mm 0; }}
  .title {{ text-align: center; font-size: 17pt; font-weight: 700; color: #1f5d3f; margin: 2mm 0 4mm; }}
  .content {{
    font-size: 15pt; line-height: 2.05; text-align: justify; padding: 6mm 7mm;
    background: #f6f2e6; border-right: 3mm solid #b78e42; border-radius: 4mm; color: #2a332d;
  }}
  .source-box {{ margin-top: 6mm; padding: 4mm 6mm; background: #eef4ee; border: 1px solid #cfe0d2; border-radius: 4mm; font-size: 11pt; line-height: 1.9; }}
  .source-box b {{ color: #1f5d3f; }}
  .grade {{ display: inline-block; padding: .5mm 4mm; border-radius: 6mm; background: #b78e42; color: #fff; font-size: 10pt; }}
  .footer {{ position: absolute; bottom: 8mm; right: 0; left: 0; text-align: center; color: #7a6a45; font-size: 10pt; line-height: 1.8; }}
  .footer .heart {{ color: #1f5d3f; }}
</style>
</head>
<body>
  <div class="page"><div class="frame">
    <div class="ornament">﴾ ❁ ﴿</div>
    <div class="header">
      <div class="project">الرفيق الإسلامي اليومي</div>
      <div class="badge">{cat_ar}</div>
      <div class="meta">{today} هـ/م &nbsp;·&nbsp; تذكير يومي مجاني (نيّة خالصة)</div>
    </div>
    <div class="divider"></div>
    <div class="title">{title}</div>
    <div class="content">{text}</div>
    <div class="source-box">
      <div><b>المصدر:</b> {source}</div>
      <div><b>المرجع:</b> {reference}</div>
      {f'<div><b>درجة الحديث:</b> <span class="grade">{grade}</span></div>' if grade else ''}
    </div>
    <div class="footer">
      <div class="ornament">❁ ❁ ❁</div>
      <div>تذكير بسيط من <span class="heart">الرفيق الإسلامي اليومي</span> · خدمة مجانية خالصة</div>
      <div>هذه الرسالة خاصة بالمشترك فقط · يمكنك إلغاء الاشتراك في أي وقت</div>
    </div>
  </div></div>
</body>
</html>
"""

open(HTML_FILE, "w", encoding="utf-8").write(html)
print("HTML written:", HTML_FILE, len(html), "chars")

os.makedirs(os.path.dirname(OUT_PDF), exist_ok=True)
cmd = [
    "curl", "-s", "-S", "-o", OUT_PDF, "-w", "%{http_code}",
    "-X", "POST", "http://localhost:3000/forms/chromium/convert/html",
    "-F", f"files=@{HTML_FILE};filename=index.html",
    "-F", f"files=@{os.path.join(BASE,'assets','Amiri-Regular.ttf')};filename=Amiri-Regular.ttf",
    "-F", f"files=@{os.path.join(BASE,'assets','Amiri-Bold.ttf')};filename=Amiri-Bold.ttf",
]
r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
print("Gotenberg HTTP:", r.stdout.strip(), r.stderr.strip()[:200])
size = os.path.getsize(OUT_PDF) if os.path.exists(OUT_PDF) else 0
with open(OUT_PDF, "rb") as f:
    head = f.read(5)
print("PDF size:", size, "header:", head)
if size <= 0 or head != b"%PDF-":
    sys.exit("INVALID PDF")
