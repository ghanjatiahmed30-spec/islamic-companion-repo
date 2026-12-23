"""Admin content import with strict verification.
Usage:
  python import_content.py content.csv            # validate + generate SQL
  python import_content.py content.csv --apply    # also executes on local Postgres

CSV columns: id,category,type,title,arabic_text,source,reference,grading,review_status,active,sort_order

Rules:
- Reject any row without source OR reference.
- Force review_status='approved' ONLY if the row already says approved AND has source+reference;
  otherwise it is imported as 'needs_review' and stays inactive.
- Never invents text: the Arabic text is taken verbatim from the CSV.
"""
import csv, sys, json, subprocess, os

VALID_CATEGORIES = {"morning_adhkar","midday_hadith","evening_adhkar","night_adhkar","quran","seerah",
                    "prophets_story","companions_story","lesson","dua","calendar_note"}

def esc(v): return str(v or "").replace("'", "''")

def main(path, apply=False):
    rows, ok, rejected, review = [], 0, 0, 0
    with open(path, encoding="utf-8-sig") as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            rid = (r.get("id") or "").strip()
            src = (r.get("source") or "").strip()
            ref = (r.get("reference") or "").strip()
            cat = (r.get("category") or "").strip()
            text = (r.get("arabic_text") or "").strip()
            problems = []
            if not rid: problems.append("missing id")
            if not text: problems.append("missing arabic_text")
            if not src: problems.append("missing source")
            if not ref: problems.append("missing reference")
            if cat not in VALID_CATEGORIES: problems.append(f"invalid category '{cat}'")
            if problems:
                rejected += 1
                print(f"REJECTED line {i} ({rid or '?'}): {', '.join(problems)}")
                continue
            status = (r.get("review_status") or "").strip().lower()
            if status == "approved":
                ok += 1
                final_status, active = "approved", str(r.get("active", "true")).lower() == "true"
            else:
                review += 1
                final_status, active = "needs_review", False
            rows.append(f"INSERT INTO content_library (id,category,type,language,title,arabic_text,source,reference,grading,review_status,active,sort_order) "
                        f"VALUES ('{esc(rid)}','{esc(cat)}','{esc(r.get('type','reminder'))}','ar','{esc(r.get('title'))}','{esc(text)}',"
                        f"'{esc(src)}','{esc(ref)}','{esc(r.get('grading'))}','{final_status}',{str(active).lower()},{int(r.get('sort_order') or 1)}) "
                        f"ON CONFLICT (id) DO UPDATE SET arabic_text=EXCLUDED.arabic_text, source=EXCLUDED.source, reference=EXCLUDED.reference, "
                        f"grading=EXCLUDED.grading, review_status=EXCLUDED.review_status, active=EXCLUDED.active, sort_order=EXCLUDED.sort_order;")
    sql = "\n".join(rows)
    out = os.path.join(os.path.dirname(path) or ".", "content_import.sql")
    open(out, "w", encoding="utf-8").write(sql + "\n")
    print(f"SUMMARY approved={ok} needs_review={review} rejected={rejected} sql={out}")
    if apply and sql:
        r = subprocess.run(["docker", "exec", "-i", "companion-postgres", "psql", "-U", "islamic_companion",
                            "-d", "islamic_companion", "-v", "ON_ERROR_STOP=1", "-f", "-"],
                           input=sql, capture_output=True, text=True)
        print("APPLY:", "ok" if r.returncode == 0 else (r.stderr or "")[:200])
    return 0 if rejected == 0 else 1

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    sys.exit(main(args[0], "--apply" in sys.argv))
