import os
import sqlite3
import uuid

from flask import Flask, render_template, request, redirect, url_for, send_file, flash
import re


def safe_filename(filename):
    """werkzeug의 secure_filename은 한글을 모두 제거해버리므로,
    경로 관련 위험 문자만 제거하고 한글은 그대로 남기는 버전."""
    filename = os.path.basename(filename)
    filename = filename.replace("\x00", "")
    # 경로 이동에 쓰일 수 있는 문자만 제거
    filename = re.sub(r'[\\/:*?"<>|]', "", filename)
    filename = filename.strip(". ")
    return filename or "uploaded.pdf"

from extractor import extract_pdf, DB_PATH
from build_pdf import build_wrong_answer_pdf

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
OUTPUT_DIR = os.path.join(BASE_DIR, "outputs")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

app = Flask(__name__)
app.secret_key = "dev-secret-key"  # 로컬/개인용이라 간단히 고정값 사용
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 업로드 50MB 제한


def get_question_numbers(source_pdf):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    rows = cur.execute(
        "SELECT question_number FROM questions WHERE source_pdf=? ORDER BY question_number",
        (source_pdf,),
    ).fetchall()
    conn.close()
    return [r[0] for r in rows]


def list_sources():
    """지금까지 업로드/인식된 문제집 목록(중복 제거)."""
    if not os.path.exists(DB_PATH):
        return []
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    rows = cur.execute(
        "SELECT DISTINCT source_pdf FROM questions ORDER BY source_pdf"
    ).fetchall()
    conn.close()
    return [r[0] for r in rows]


@app.route("/")
def index():
    return render_template("index.html", sources=list_sources())


@app.route("/upload", methods=["POST"])
def upload():
    file = request.files.get("pdf_file")
    if not file or file.filename == "":
        flash("PDF 파일을 선택해주세요.")
        return redirect(url_for("index"))

    filename = safe_filename(file.filename)
    if not filename.lower().endswith(".pdf"):
        flash("PDF 파일만 업로드할 수 있어요.")
        return redirect(url_for("index"))

    # 같은 이름 파일이 이미 있어도 안전하게 저장
    save_path = os.path.join(UPLOAD_DIR, filename)
    file.save(save_path)

    source_name = os.path.splitext(filename)[0]

    try:
        recognized = extract_pdf(save_path, source_name=source_name)
    except Exception as e:
        flash(f"문제 인식 중 오류가 발생했어요: {e}")
        return redirect(url_for("index"))

    if not recognized:
        flash("문제 번호를 인식하지 못했어요. 다른 문제집이면 인식 규칙 조정이 필요할 수 있어요.")
        return redirect(url_for("index"))

    return redirect(url_for("questions", source_name=source_name))


@app.route("/questions/<source_name>")
def questions(source_name):
    numbers = get_question_numbers(source_name)
    if not numbers:
        flash("해당 문제집에서 인식된 문제가 없어요.")
        return redirect(url_for("index"))
    return render_template(
        "questions.html",
        source_name=source_name,
        numbers=numbers,
        count=len(numbers),
    )


@app.route("/build", methods=["POST"])
def build():
    source_name = request.form.get("source_name", "").strip()
    raw_numbers = request.form.get("numbers", "").strip()
    per_page = request.form.get("per_page", "2").strip()

    if not source_name or not raw_numbers:
        flash("오답 번호를 입력해주세요.")
        return redirect(url_for("questions", source_name=source_name))

    try:
        per_page = max(1, int(per_page))
    except ValueError:
        per_page = 2

    # "1,3,5" / "1 3 5" / "1, 3,5" 등 여러 구분자를 허용
    parts = raw_numbers.replace(",", " ").split()
    try:
        numbers = [int(p) for p in parts]
    except ValueError:
        flash("번호는 숫자만, 쉼표나 공백으로 구분해서 입력해주세요. (예: 3,7,15)")
        return redirect(url_for("questions", source_name=source_name))

    output_filename = f"{source_name}_오답노트_{uuid.uuid4().hex[:8]}.pdf"
    output_path = os.path.join(OUTPUT_DIR, output_filename)

    try:
        _, missing = build_wrong_answer_pdf(
            source_name, numbers, output_path=output_path, questions_per_page=per_page
        )
    except ValueError as e:
        flash(str(e))
        return redirect(url_for("questions", source_name=source_name))

    if missing:
        flash(f"DB에서 찾지 못한 번호: {missing} (나머지 문제로 PDF를 만들었어요)")

    return send_file(output_path, as_attachment=True, download_name=output_filename)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host="0.0.0.0", port=port, debug=debug)
