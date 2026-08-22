# 오답노트 메이커

문제집 PDF를 업로드하면 문제를 자동으로 인식해서 저장하고,
오답 번호만 입력하면 A4 사이즈 오답노트 PDF를 만들어주는 웹앱입니다.

## 로컬에서 실행하기

```bash
# 1. 필요한 패키지 설치
pip install -r requirements.txt

# 2. 서버 실행
python3 app.py
```

실행 후 브라우저에서 http://localhost:5000 접속

## 폴더 구조

- `app.py` — Flask 웹 서버 (업로드, 문제 조회, PDF 생성 라우트)
- `extractor.py` — PDF에서 문제 단위를 인식해 DB(SQLite)에 저장
- `build_pdf.py` — 지정한 번호만 골라 A4 오답노트 PDF 생성
- `templates/` — 업로드 페이지, 문제 목록/생성 페이지
- `uploads/` — 업로드된 원본 PDF 저장
- `question_images/` — 문제별로 잘린 이미지 저장
- `outputs/` — 생성된 오답노트 PDF 저장
- `questions.db` — 인식된 문제 정보 (SQLite)

## 문제 인식 방식 (참고)

`extractor.py`는 "본문 글자보다 확연히 큰 폰트의 숫자"를 문제 번호로 인식합니다.
다른 문제집(폰트/레이아웃이 다른 경우)에 적용할 때는
`extractor.py`의 `SIZE_RATIO_THRESHOLD` 값을 조정해야 할 수 있습니다.

## 외부에 배포하기 (Render 무료 플랜 기준)

**1. GitHub에 코드 올리기**
1. github.com에서 새 저장소(Repository) 생성 (Public/Private 상관없음)
2. 이 폴더(webapp) 안의 내용을 그 저장소에 push
   ```bash
   cd webapp
   git init
   git add .
   git commit -m "오답노트 메이커"
   git branch -M main
   git remote add origin <본인 저장소 URL>
   git push -u origin main
   ```

**2. Render에서 배포**
1. render.com 가입 (GitHub 계정으로 로그인 가능)
2. 대시보드에서 **New +** → **Web Service** 선택
3. 방금 push한 GitHub 저장소 선택
4. 설정값 입력:
   - **Runtime**: Python 3
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn app:app`
   - **Instance Type**: Free
5. **Create Web Service** 클릭 → 몇 분 뒤 `https://프로젝트이름.onrender.com` 같은 주소가 생김

**3. 주의할 점 (무료 플랜의 한계)**
- 무료 플랜은 **파일 시스템이 휘발성**이야. 서버가 재시작되거나 일정 시간 요청이 없으면 잠자기 상태로 들어갔다가 깨어나는데, 이 과정에서 `questions.db`, 업로드한 PDF, 잘라둔 문제 이미지가 전부 초기화될 수 있어.
- 즉, "한 번 올린 문제집은 나중에 다시 안 올려도 된다" 같은 영구 저장은 무료 플랜에서는 보장이 안 돼. 매번 세션마다 업로드 → 오답 PDF 생성까지 한 번에 끝내는 용도로는 문제없어.
- 영구 저장이 꼭 필요하면 Render의 유료 "Persistent Disk"를 추가하거나, DB를 외부 서비스(예: Render의 PostgreSQL 애드온)로 옮겨야 해.
- 여러 명이 같이 쓰는 게 아니라 혼자 쓰는 개인 도구라면 무료 플랜으로 충분해.

