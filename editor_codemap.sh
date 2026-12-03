#!/bin/bash
# ============================================================
#  editor_codemap.sh  —  문서 편집기 코드맵
#  위치: ~/Downloads/word_editor/editor_codemap.sh
# ============================================================

cat << 'CODEMAP'

╔══════════════════════════════════════════════════════════════╗
║              문서 편집기 (editor.py) 코드맵                  ║
╚══════════════════════════════════════════════════════════════╝

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 전역 상수
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  SAVE_DIR      ~/Documents/워딩문서  (저장/불러오기 기본 폴더)
  SNIPPET_FILE  SAVE_DIR/_snippets.json
  DAYS          ["일","월","화","수","목","금","토"]
  HL_COLORS     7색 하이라이트 (빨주노초파남보)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 클래스 구조
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  ┌─ EditorWidget(QTextEdit)
  │   keyPressEvent()
  │     ├─ Enter          → win._handle_enter()
  │     ├─ Ctrl+Down/Up   → win._jump_date(±1)
  │     ├─ Ctrl+F         → win._focus_search()
  │     └─ Ctrl+←/→       → win._tab_move(±1)
  │
  ├─ SnippetDialog(QDialog)
  │   _refresh_list()
  │   _add() / _delete()
  │   get_snippets()
  │
  ├─ DateHighlighter(QSyntaxHighlighter)
  │   highlightBlock()    → /MM.DD 요일/ 파란굵게
  │                       → /===/ 회색이탤릭
  │
  └─ Editor(QMainWindow)   ← 메인 윈도우
      │
      ├─ [초기화]
      │   __init__()
      │   _init_ui()
      │   _init_shortcuts()
      │   _init_autosave()
      │   _load_snippets() / _save_snippets()
      │
      ├─ [탭 관리]
      │   _new_tab(title, html)    최대 3개
      │   _close_tab(idx)
      │   _on_tab_changed(idx)
      │   _tab_move(direction)     Ctrl+←/→
      │   _cur_editor()            현재 탭 EditorWidget 반환
      │
      ├─ [단축키 / 서식]
      │   _fmt(cmd)                Bold/Italic/Underline/Strike/Align
      │   _change_font(name)
      │   _change_size(val)
      │   _insert_list(ordered)
      │   _indent(increase)
      │   _apply_highlight(idx)    Ctrl+1~7
      │   _apply_line_size(n)      Alt+1~9  (기준값: spin_alt)
      │   _emphasize(delta)        Ctrl+Alt+1↑ / Ctrl+Alt+2↓
      │   _apply_heading(level)    H1(24) / H2(20) / H3(16)
      │   _on_cursor()             폰트크기 콤보 동기화
      │
      ├─ [날짜 입력 - Enter 트리거]
      │   _handle_enter()
      │     ├─ 00+HHMM  → HH:MM
      │     ├─ 0+YYMMDD → /MM.DD 요일/ 큰폰트+굵게 + 5줄 + /===/
      │     ├─ 0+MMDD   → 위와 동일 (올해 연도)
      │     ├─ MMDD     → /MM.DD 요일/ 기본폰트 + 5줄 + /===/
      │     └─ 스니펫트리거 → 스니펫 내용으로 치환
      │   _insert_date()           툴바 📅날짜 버튼
      │   _replace_trigger(c, length, replacement)
      │
      ├─ [저장 / 불러오기]
      │   _next_filename()         001.html, 002.html ... 자동번호
      │   _write_file(path)        실제 저장 + 타이틀 갱신
      │   _save_current()          💾저장  (현재파일 덮어쓰기)
      │   _save_new()              💾새로저장 (이름입력 → 새파일)
      │   _load_files()            📂불러오기 (목록선택 or 전체병합)
      │   _load_docx()             📄워드열기 (mammoth 변환)
      │   _auto_save()             30초 자동저장
      │
      ├─ [찾기 / 바꾸기]
      │   _find_replace()          🔄찾아바꾸기 다이얼로그
      │                            QTextDocument.find() 전체순회
      │   _focus_search()          Ctrl+F → 우측검색창 포커스
      │   _do_search()             검색실행 (위치기반)
      │   _search_jump(item)       결과클릭 → 커서이동+단어선택
      │
      ├─ [날짜 트리 / 사이드바]
      │   _parse_dates(text)       /MM.DD 요일/ ~ /===/ 파싱
      │   _update_tree()           좌측 트리 갱신
      │   _sort_tree(order)        오름/내림차순
      │   _tree_clicked(item)      클릭 → 본문 이동
      │   _scroll_to(target)       문자열 검색 후 스크롤
      │
      ├─ [캘린더]
      │   _update_cal_marks()      날짜 있는 날 파란굵게
      │   _cal_clicked(qdate)      캘린더 클릭 → 본문 이동
      │
      ├─ [날짜 점프 / 범위추출]
      │   _jump_date(direction)    Ctrl+↑↓ 이전/다음 날짜섹션
      │   _extract_range()         📤범위추출 → 새창 + 파일저장
      │
      └─ [스니펫]
          _open_snippets()         ✂️스니펫 다이얼로그
                                   트리거+내용 추가/삭제
                                   _snippets.json 자동저장

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 단축키 전체 목록
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Ctrl+B/I/U       굵게/기울임/밑줄
  Ctrl+1~7         줄 하이라이트 (빨주노초파남보) / 재클릭 해제
  Ctrl+Alt+1       커서줄 폰트 +2px + 굵게
  Ctrl+Alt+2       커서줄 폰트 -2px
  Ctrl+↑/↓         이전/다음 날짜 섹션으로 점프
  Ctrl+←/→         탭 이동
  Ctrl+F           검색창 포커스
  Alt+1~9          커서줄 폰트 크기 (기준값-0 ~ 기준값-8)
                   기준값 기본 24 (툴바 스핀박스 조절)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 입력 스니펫
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  MMDD     + Enter   /MM.DD 요일/ + 5줄 + /===/
  0+MMDD   + Enter   위와 동일, Alt기준 폰트+굵게
  0+YYMMDD + Enter   연도 지정 버전 (예: 0+250324)
  00+HHMM  + Enter   HH:MM 시간 형식
  ;트리거  + Enter   스니펫 삽입

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 파일 구조
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  ~/Downloads/word_editor/
  ├─ editor.py          메인 실행 파일
  └─ editor_codemap.sh  이 파일

  ~/Documents/워딩문서/
  ├─ 001.html           저장 파일들
  ├─ 파일이름.html
  └─ _snippets.json     스니펫 저장

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 실행
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  python3 ~/Downloads/word_editor/editor.py

CODEMAP
