#!/bin/bash
# ============================================================
#  editor_codemap.sh  —  문서 편집기 코드맵
#  위치: /home/netforce/trading_terminal/word_editor/code_map/editor_codemap.sh
# ============================================================

cat << 'CODEMAP'

╔══════════════════════════════════════════════════════════════════╗
║           문서 편집기 (editor.py) 코드맵  ·  최신 반영판         ║
╚══════════════════════════════════════════════════════════════════╝

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 전역 상수 / 경로
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  BASE_DIR     /home/netforce/trading_terminal/word_editor
  SAVE_DIR     BASE_DIR/data          ← html 저장 / 불러오기
  BACKUP_DIR   BASE_DIR/backup        ← 1분 자동 백업
  SNIPPET_FILE BASE_DIR/_snippets.json
  DAYS         ["일","월","화","수","목","금","토"]
  HL_COLORS    7색 하이라이트 (빨·주·노·초·파·남·보)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 클래스 구조
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  ┌─ EditorWidget(QTextEdit)
  │   keyPressEvent()
  │     ├─ Enter          → win._handle_enter()
  │     ├─ Ctrl+Down/Up   → win._jump_date(±1)
  │     ├─ Ctrl+F         → win._focus_search()
  │     └─ Ctrl+←/→       → win._tab_move(±1)
  │   mousePressEvent()   ★신규
  │     └─ 좌클릭 + <파일명> 패턴 감지 → win._open_file_tag(filename)
  │
  ├─ SnippetDialog(QDialog)
  │   _refresh_list()
  │   _add() / _delete()
  │   get_snippets()
  │
  ├─ DateHighlighter(QSyntaxHighlighter)
  │   highlightBlock()
  │     ├─ /MM.DD 요일/   → 파란 굵게
  │     ├─ /===/          → 회색 이탤릭
  │     └─ <파일명>        → 파란 밑줄  ★신규
  │
  ├─ CompoundSearchDialog(QDialog)
  │   _init_ui()
  │   _refresh_date_combos()
  │   _toggle_date_range()
  │   _run_search()        날짜범위 + AND 키워드 복합 검색
  │   _populate_table()
  │   _jump_to_result() / _jump_to_selected()
  │
  └─ Editor(QMainWindow)   ← 메인 윈도우
      │
      ├─ [초기화]
      │   __init__()
      │   _init_ui()
      │   _init_shortcuts()
      │   _init_autosave()   자동저장 타이머(30s) + 백업 타이머(60s) ★신규
      │   _load_snippets() / _save_snippets()
      │
      ├─ [탭 관리]
      │   _cur_editor()            현재 탭 EditorWidget 반환
      │   _new_tab(title, html)    최대 5개  ★3→5 변경
      │   _close_tab(idx)
      │   _on_tab_changed(idx)
      │   _tab_move(direction)     Ctrl+←/→ / Ctrl+Tab  ★신규
      │   _open_file_tag(filename) ★신규
      │     ├─ SAVE_DIR 에서 파일명 검색 (확장자 자동보완, 부분일치)
      │     ├─ 이미 열린 탭이면 포커스만 이동
      │     └─ 아니면 새 탭으로 열기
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
      │     └─ ;트리거  → 스니펫 내용으로 치환
      │   _insert_date()           툴바 📅날짜 버튼
      │   _replace_trigger(c, length, replacement)
      │
      ├─ [저장 / 불러오기]
      │   _next_filename()         001.html, 002.html ... 자동번호
      │   _write_file(path)        실제 저장 + 타이틀·탭 갱신
      │   _save_current()          💾저장 Alt+S  (현재파일 덮어쓰기)
      │   _save_new()              💾새로저장 Ctrl+S  ★이름 입력 다이얼로그
      │     ├─ QInputDialog로 파일명 직접 입력
      │     ├─ .html 자동 추가, 특수문자 치환
      │     ├─ 동명 파일 존재 시 덮어쓰기 확인
      │     └─ 저장 후 탭 제목도 파일명으로 갱신
      │   _load_files()            📂불러오기 Alt+O (목록선택 or 전체병합)
      │   _load_docx()             📄워드열기 (mammoth 변환)
      │
      ├─ [자동 백업]  ★전체 신규
      │   _auto_backup()           60초마다 자동 실행
      │     ├─ 열린 모든 탭을 BACKUP_DIR에 저장
      │     ├─ 파일명: {base}_백업_{YYYYMMDD}_{HHMMSS}.html
      │     └─ 상태바에 "백업 완료: ..." 표시
      │   _restore_backup()        🔄백업복구 툴바 버튼
      │     ├─ 백업 목록 최신순 표시
      │     ├─ 선택 시 하단에 내용 미리보기 (400자)
      │     ├─ 더블클릭 / ✅복구 버튼 → 현재 탭에 덮어쓰기
      │     └─ 🗑선택 삭제로 개별 백업 파일 제거 가능
      │
      ├─ [찾기 / 바꾸기]
      │   _find_replace()          🔄찾아바꾸기 다이얼로그
      │   _focus_search()          Ctrl+F → 우측 검색창 포커스
      │   _do_search()             검색 실행 (위치 기반)
      │   _search_jump(item)       결과 클릭 → 커서이동+단어선택
      │
      ├─ [날짜 트리 / 사이드바]
      │   _parse_dates(text)       /MM.DD 요일/ ~ /===/ 파싱
      │   _update_tree()           좌측 트리 갱신
      │   _sort_tree(order)        오름/내림차순
      │   _tree_clicked(item)      클릭 → 본문 이동
      │   _scroll_to(target)       문자열 검색 후 스크롤
      │   _toggle_side_panel()     ◀▶ 패널 슬라이딩 토글
      │
      ├─ [캘린더]
      │   _update_cal_marks()      날짜 있는 날 파란 굵게
      │   _cal_clicked(qdate)      캘린더 클릭 → 본문 이동
      │
      ├─ [날짜 점프 / 범위추출]
      │   _jump_date(direction)    Ctrl+↑↓ 이전/다음 날짜 섹션
      │   _extract_range()         📤범위추출 → 새창 + 파일저장
      │   _scroll_to_pos(char_pos) 절대 문자 위치로 커서 이동
      │
      ├─ [복합 검색]
      │   _compound_search()       🔍복합검색 Ctrl+Alt+F → 다이얼로그 호출
      │
      └─ [스니펫]
          _open_snippets()         ✂️스니펫 다이얼로그
                                   트리거+내용 추가/삭제
                                   _snippets.json 자동저장

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 단축키 전체 목록
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Ctrl+B/I/U           굵게 / 기울임 / 밑줄
  Ctrl+1~7             줄 하이라이트 (빨·주·노·초·파·남·보) / 재클릭 해제
  Ctrl+Alt+1           커서줄 폰트 +2px + 굵게
  Ctrl+Alt+2           커서줄 폰트 -2px
  Ctrl+↑/↓             이전/다음 날짜 섹션으로 점프
  Ctrl+←/→             탭 이동 (기존)
  Ctrl+Tab             다음 탭으로 이동  ★신규
  Ctrl+Shift+Tab       이전 탭으로 이동  ★신규
  Ctrl+F               검색창 포커스
  Ctrl+S               새로 저장 (이름 입력 다이얼로그)  ★변경
  Ctrl+Alt+F           복합 검색 다이얼로그
  Alt+S                현재 파일 덮어쓰기 저장
  Alt+O                파일 불러오기
  Alt+1~9              커서줄 폰트 크기 (기준값-0 ~ 기준값-8)
                       기준값 기본 24 (툴바 스핀박스 조절)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 입력 스니펫 (Enter 트리거)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  MMDD       + Enter   /MM.DD 요일/ + 5줄 + /===/
  0+MMDD     + Enter   위와 동일, Alt기준 폰트+굵게
  0+YYMMDD   + Enter   연도 지정 버전 (예: 0+250324)
  00+HHMM    + Enter   HH:MM 시간 형식
  ;트리거    + Enter   스니펫 삽입

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 파일 링크 태그  ★신규
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  <파일이름>  입력 시 파란 밑줄로 강조 표시
  좌클릭      → SAVE_DIR(data/) 에서 파일 검색 후 새 탭으로 열기
              · 확장자 생략 가능 (.html 자동 시도)
              · 부분 일치 검색 지원
              · 이미 열린 탭이면 해당 탭으로 포커스 이동

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 자동 백업  ★신규
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  주기        60초마다 (앱 실행 중 항상 동작, 체크박스 무관)
  대상        열린 모든 탭
  파일명      {원본명}_백업_{YYYYMMDD}_{HHMMSS}.html
  저장 위치   BASE_DIR/backup/
  복구        툴바 🔄백업복구 버튼 → 목록 선택 → 미리보기 → 복구/삭제

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 디렉토리 구조
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  /home/netforce/trading_terminal/word_editor/
  ├─ editor.py              메인 실행 파일
  ├─ _snippets.json         스니펫 저장
  ├─ data/                  저장 파일들 (html, 워드 변환본)
  │   ├─ 001.html
  │   └─ 파일이름.html
  ├─ backup/                자동 백업 파일들
  │   └─ 파일이름_백업_20250608_143000.html
  └─ code_map/              코드맵 문서
      └─ editor_codemap.sh  이 파일

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 실행
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  python3 /home/netforce/trading_terminal/word_editor/editor.py

CODEMAP
