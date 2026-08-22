"""
문제집 PDF에서 문제 단위를 인식해서 DB(SQLite)에 저장하는 모듈.

핵심 아이디어 (실제 파일 분석 결과 반영):
- 이 문제집은 문제 번호가 "1." 같은 텍스트 패턴이 아니라,
  본문 글자보다 훨씬 큰 폰트 크기의 숫자로만 되어 있다.
  (예: "0" + "11" 처럼 두 조각으로 나뉘어 렌더링되기도 함 -> 합쳐서 "011" -> 11)
- 따라서 "숫자로만 이루어진 글자 중 본문 대비 확연히 큰 폰트"를 문제 번호로 인식한다.
- 2단 편집(좌/우 컬럼)이 많으므로, 문제 번호 후보를 페이지 중앙 기준으로
  좌/우 컬럼으로 나눈 뒤, 각 컬럼 안에서 위->아래 순서로 읽는다.
- 문제 영역 이미지는 "문제 번호 시작 y좌표 ~ 같은 컬럼의 다음 문제 시작 y좌표"로 자른다.

주의: 문제집마다 폰트/디자인이 달라서 SIZE_RATIO_THRESHOLD 값 등은
다른 문제집에 적용할 때 조정이 필요할 수 있다.
"""

import statistics
import sqlite3
import fitz  # PyMuPDF
from pathlib import Path

# 문제 번호 폰트가 본문 폰트 대비 몇 배 이상 커야 "문제 번호"로 인정할지
SIZE_RATIO_THRESHOLD = 1.6

# 같은 문제 번호로 합칠 두 span 사이 최대 허용 간격(픽셀) - 예: '0' + '11'
MERGE_X_GAP = 5
MERGE_Y_GAP = 3

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "questions.db")
IMAGE_DIR = os.path.join(BASE_DIR, "question_images")


def init_db(db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_pdf TEXT NOT NULL,
            question_number INTEGER NOT NULL,
            page_number INTEGER NOT NULL,
            bbox TEXT NOT NULL,
            text TEXT,
            image_path TEXT NOT NULL,
            UNIQUE(source_pdf, question_number)
        )
    """)
    conn.commit()
    return conn


def _body_font_size(spans):
    sizes = [round(s["size"], 1) for s in spans if s["text"].strip()]
    if not sizes:
        return 10.0
    return statistics.median(sizes)


def _find_number_spans(page):
    """숫자로만 이루어진, 본문보다 확연히 큰 폰트의 span들을 반환."""
    d = page.get_text("dict")
    all_spans = []
    for b in d["blocks"]:
        if b["type"] != 0:
            continue
        for l in b["lines"]:
            for s in l["spans"]:
                all_spans.append(s)

    body_size = _body_font_size(all_spans)
    threshold = body_size * SIZE_RATIO_THRESHOLD

    candidates = []
    for s in all_spans:
        t = s["text"].strip()
        if t and t.isdigit() and s["size"] >= threshold:
            candidates.append({
                "text": t,
                "size": s["size"],
                "bbox": s["bbox"],  # x0, y0, x1, y1
            })
    return candidates


def _merge_number_fragments(candidates):
    """'0' + '11' 처럼 인접한 숫자 조각들을 하나의 문제 번호로 합친다."""
    candidates = sorted(candidates, key=lambda c: (c["bbox"][1], c["bbox"][0]))
    merged = []
    used = [False] * len(candidates)

    for i, c in enumerate(candidates):
        if used[i]:
            continue
        group = [c]
        used[i] = True
        changed = True
        while changed:
            changed = False
            for j, c2 in enumerate(candidates):
                if used[j]:
                    continue
                gx0, gy0, gx1, gy1 = group[-1]["bbox"]
                cx0, cy0, cx1, cy1 = c2["bbox"]
                same_line = abs(cy0 - gy0) <= MERGE_Y_GAP
                adjacent = (0 <= (cx0 - gx1) <= MERGE_X_GAP) or (0 <= (gx0 - cx1) <= MERGE_X_GAP)
                if same_line and adjacent:
                    group.append(c2)
                    used[j] = True
                    changed = True
        group.sort(key=lambda g: g["bbox"][0])
        number_str = "".join(g["text"] for g in group)
        gx0 = min(g["bbox"][0] for g in group)
        gy0 = min(g["bbox"][1] for g in group)
        gx1 = max(g["bbox"][2] for g in group)
        gy1 = max(g["bbox"][3] for g in group)
        try:
            number = int(number_str)
        except ValueError:
            continue
        merged.append({"number": number, "bbox": (gx0, gy0, gx1, gy1)})

    return merged


def _filter_footer_noise(markers, page_height, footer_zone=50):
    """페이지 하단의 쪽번호(예: '18 미적분Ⅰ')가 큰 폰트로 찍혀 있어
    문제 번호로 오인식되는 것을 제거한다."""
    return [m for m in markers if m["bbox"][1] < page_height - footer_zone]


def _assign_columns(markers, page_width):
    mid = page_width / 2
    left = [m for m in markers if m["bbox"][0] < mid]
    right = [m for m in markers if m["bbox"][0] >= mid]
    left.sort(key=lambda m: m["bbox"][1])
    right.sort(key=lambda m: m["bbox"][1])
    return left, right


def extract_pdf(pdf_path, source_name=None, db_path=DB_PATH, image_dir=IMAGE_DIR, zoom=2.0, footer_margin=25):
    pdf_path = Path(pdf_path)
    source_name = source_name or pdf_path.stem
    Path(image_dir).mkdir(exist_ok=True)

    doc = fitz.open(pdf_path)
    conn = init_db(db_path)
    saved = []

    for page_index in range(len(doc)):
        page = doc[page_index]
        page_width = page.rect.width
        page_height = page.rect.height

        candidates = _find_number_spans(page)
        if not candidates:
            continue
        markers = _merge_number_fragments(candidates)
        markers = _filter_footer_noise(markers, page_height)
        left, right = _assign_columns(markers, page_width)

        for column, x_start, x_end in [(left, 0, page_width / 2), (right, page_width / 2, page_width)]:
            for i, m in enumerate(column):
                qnum = m["number"]
                y_start = max(m["bbox"][1] - 3, 0)
                if i + 1 < len(column):
                    y_end = column[i + 1]["bbox"][1] - 3
                else:
                    y_end = page_height - footer_margin

                bbox = fitz.Rect(x_start, y_start, x_end, y_end)
                mat = fitz.Matrix(zoom, zoom)
                pix = page.get_pixmap(matrix=mat, clip=bbox)

                img_filename = f"{source_name}_q{qnum}_p{page_index+1}.png"
                img_path = str(Path(image_dir) / img_filename)
                pix.save(img_path)

                text = page.get_text("text", clip=bbox).strip()
                # 해설(▶로 시작하는 줄)은 문제 인식 오류 방지를 위해 텍스트 저장에서만 제외
                text_lines = [ln for ln in text.split("\n") if not ln.strip().startswith("▶")]
                text = "\n".join(text_lines)

                conn.execute(
                    """INSERT OR REPLACE INTO questions
                       (source_pdf, question_number, page_number, bbox, text, image_path)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (source_name, qnum, page_index + 1, str(tuple(bbox)), text, img_path),
                )
                saved.append(qnum)

    conn.commit()
    conn.close()
    doc.close()
    return sorted(set(saved))


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("사용법: python extractor.py <pdf경로>")
        sys.exit(1)
    result = extract_pdf(sys.argv[1])
    print(f"인식된 문제 번호: {result}")
