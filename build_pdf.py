"""
DB에 저장된 문제 이미지들 중, 사용자가 지정한 오답 번호만 골라
A4 사이즈 새 PDF(오답노트)로 합쳐주는 모듈.

레이아웃: 각 페이지는 A4 크기로 고정되고, 가운데 세로 구분선을 기준으로
왼쪽/오른쪽(questions_per_page가 늘어나면 그만큼 컬럼이 늘어남) 각 영역의
"상단"에 문제를 배치한다. 이미지가 배치 가능한 영역보다 크면 비율을 유지한 채
축소한다(확대는 하지 않음).
"""

import sqlite3
from pathlib import Path
from PIL import Image, ImageDraw

from extractor import DB_PATH

# A4, 150dpi 기준 픽셀 크기 (8.27in x 11.69in)
PAGE_W = 1240
PAGE_H = 1754

MARGIN = 50           # 페이지 바깥 여백
DIVIDER_GAP = 20       # 구분선 좌우로 두는 여백
DIVIDER_COLOR = (170, 170, 170)


def _fetch_images(source_pdf, question_numbers, db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    images = []
    missing = []
    for qnum in question_numbers:
        row = cur.execute(
            "SELECT image_path FROM questions WHERE source_pdf=? AND question_number=?",
            (source_pdf, qnum),
        ).fetchone()
        if row:
            images.append((qnum, Image.open(row[0]).convert("RGB")))
        else:
            missing.append(qnum)

    conn.close()
    return images, missing


def _fit_within(img, max_w, max_h):
    """비율을 유지하면서 (max_w, max_h) 안에 들어가도록 축소한다. 확대는 하지 않는다."""
    scale = min(max_w / img.width, max_h / img.height, 1.0)
    if scale < 1.0:
        new_size = (max(1, int(img.width * scale)), max(1, int(img.height * scale)))
        return img.resize(new_size, Image.LANCZOS)
    return img


def _compose_page(images_group, columns):
    """A4 크기 페이지 하나를 만들어, 컬럼마다 구분선을 긋고 각 컬럼 상단에
    문제 이미지를 배치한다."""
    page = Image.new("RGB", (PAGE_W, PAGE_H), "white")
    draw = ImageDraw.Draw(page)

    col_width = (PAGE_W - MARGIN * 2) / columns
    max_img_w = col_width - DIVIDER_GAP
    max_img_h = PAGE_H - MARGIN * 2

    for i, (qnum, img) in enumerate(images_group):
        fitted = _fit_within(img, max_img_w, max_img_h)
        col_left = MARGIN + col_width * i
        # 컬럼 안에서 가로 중앙 정렬
        x = int(col_left + (col_width - fitted.width) / 2)
        y = MARGIN
        page.paste(fitted, (x, y))

    # 컬럼 사이 구분선 (컬럼이 2개 이상일 때만 의미 있음)
    for i in range(1, columns):
        divider_x = MARGIN + int(col_width * i)
        draw.line(
            [(divider_x, MARGIN), (divider_x, PAGE_H - MARGIN)],
            fill=DIVIDER_COLOR,
            width=2,
        )

    return page


def build_wrong_answer_pdf(
    source_pdf,
    question_numbers,
    output_path="wrong_answers.pdf",
    db_path=DB_PATH,
    questions_per_page=2,
):
    """
    source_pdf: extract_pdf 할 때 쓴 source_name
    question_numbers: [3, 7, 15] 같은 오답 번호 리스트
    questions_per_page: 한 페이지에 넣을 문제 개수 (기본 2개, 가운데 구분선 기준 좌/우 배치)
    """
    images, missing = _fetch_images(source_pdf, question_numbers, db_path)

    if not images:
        raise ValueError(f"해당 번호의 문제를 찾을 수 없습니다: {question_numbers}")

    pages = []
    for i in range(0, len(images), questions_per_page):
        group = images[i : i + questions_per_page]
        pages.append(_compose_page(group, questions_per_page))

    pages[0].save(output_path, save_all=True, append_images=pages[1:])

    if missing:
        print(f"주의: DB에서 찾지 못한 번호 - {missing}")

    return output_path, missing


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print("사용법: python build_pdf.py <source_pdf_이름> <번호1,번호2,...> [페이지당문제수]")
        sys.exit(1)
    source = sys.argv[1]
    nums = [int(n) for n in sys.argv[2].split(",")]
    per_page = int(sys.argv[3]) if len(sys.argv) > 3 else 2
    path, missing = build_wrong_answer_pdf(source, nums, questions_per_page=per_page)
    print(f"생성됨: {path}")
