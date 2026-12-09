#!/usr/bin/env python3
"""
Word Editor v2 — 좌(주요내용) | 우(날짜별 세부기록) 분리 구조
저장:
  SAVE_DIR/xxx_main.html         ← 좌측 전체
  SAVE_DIR/xxx_detail/MM.DD_요일.html  ← 우측 날짜별
"""
import sys, os, re, json
from datetime import datetime, date
from PyQt5.QtWidgets import *
from PyQt5.QtCore import *
from PyQt5.QtGui import *

BASE_DIR     = "/home/netforce/trading_terminal/word_editor"
SAVE_DIR     = os.path.join(BASE_DIR, "data")
BACKUP_DIR   = os.path.join(BASE_DIR, "backup")
SNIPPET_FILE = os.path.join(BASE_DIR, "_snippets.json")
LAST_FILE    = os.path.join(BASE_DIR, "_last_file.json")   # 마지막 작업 파일 (시작 시 자동 열기)
SEARCH_FILES = os.path.join(BASE_DIR, "_search_files.json") # 복합 검색 추가 파일 목록 (경로 + 체크)
FILE_TREE    = os.path.join(BASE_DIR, "_file_tree.json")    # 왼쪽 📁 파일 트리 (주제/소주제/세부 제목 + 파일 경로)
MAX_EXTRA_FILES = 4
SESSION_FILE = os.path.join(BASE_DIR, ".session.json")     # 열려 있던 탭 목록 + 활성 탭 (시작 시 복원)
os.makedirs(SAVE_DIR,   exist_ok=True)
os.makedirs(BACKUP_DIR, exist_ok=True)

DAYS = ["일","월","화","수","목","금","토"]
HL_COLORS = ["#fecaca","#fed7aa","#fef08a","#bbf7d0","#bfdbfe","#c7d2fe","#e9d5ff"]

STYLE = """
QMainWindow{background:#f0f0f0}
QTextEdit{background:#fff;border:1px solid #ddd;border-radius:8px;
    padding:20px 28px;font-family:'Malgun Gothic';font-size:14px;color:#222;
    selection-background-color:#bfdbfe}
QToolBar{background:#fff;border-bottom:1px solid #e0e0e0;padding:4px 8px;spacing:3px}
QToolButton{border:1px solid #ddd;border-radius:5px;padding:3px 7px;
    background:transparent;color:#333;font-size:12px}
QToolButton:hover{background:#f5f5f5}
QComboBox{border:1px solid #ddd;border-radius:5px;padding:2px 6px;
    background:#fff;font-size:12px;min-width:65px}
QTreeWidget{border:none;background:#fafafa;font-size:12px}
QTreeWidget::item{padding:4px 6px}
QTreeWidget::item:hover{background:#e8f0fe}
QTreeWidget::item:selected{background:#1a73e8;color:#fff}
QCalendarWidget QToolButton{border:none;background:transparent;font-size:12px}
QCalendarWidget QAbstractItemView{font-size:11px;selection-background-color:#1a73e8}
QLineEdit{border:1px solid #ddd;border-radius:5px;padding:4px 8px;font-size:12px}
QLineEdit:focus{border-color:#1a73e8}
QPushButton{border:1px solid #1a73e8;border-radius:5px;padding:4px 12px;
    background:transparent;color:#1a73e8;font-size:12px}
QPushButton:hover{background:#e8f0fe}
QPushButton#danger{border-color:#e53935;color:#e53935}
QPushButton#danger:hover{background:#ffebee}
QListWidget{border:none;font-size:12px;background:#fafafa}
QListWidget::item{padding:5px 8px;border-bottom:1px solid #f0f0f0}
QListWidget::item:hover{background:#f0f4ff}
QListWidget::item:selected{background:#e8f0fe;color:#1a73e8}
QSpinBox{border:1px solid #ddd;border-radius:5px;padding:2px 4px;font-size:12px;width:52px}
QCheckBox{font-size:12px;color:#555}
QLabel#hint{font-size:10px;color:#aaa;padding:2px 4px}
QScrollBar:vertical{width:8px;background:#f0f0f0}
QScrollBar::handle:vertical{background:#ccc;border-radius:4px;min-height:20px}
QScrollBar::handle:vertical:hover{background:#aaa}
/* 패널 레이블 */
QLabel#panel_label{font-size:11px;font-weight:600;color:#fff;
    background:#1a73e8;padding:4px 10px;border-radius:0;}
QLabel#panel_label_right{font-size:11px;font-weight:600;color:#fff;
    background:#0f9d58;padding:4px 10px;border-radius:0;}
"""

# ────────────────────────────────────────────────────────────────
#  날짜 키 파싱 유틸
# ────────────────────────────────────────────────────────────────
DATE_PATTERN = re.compile(r'/(\d{2})\.(\d{2})\s+([가-힣]+요일)/')

def parse_date_key(line: str):
    """줄에서 'MM.DD 요일' 반환, 없으면 None"""
    m = DATE_PATTERN.search(line)
    if m:
        return f"{m.group(1)}.{m.group(2)} {m.group(3)}"
    return None

# 날짜 구분이 없는 문서용: '1.월간 만기 전략', '2) 슈퍼 메가 로우' 같은 번호 소제목 줄
HEADING_PATTERN = re.compile(r'^\s*(\d{1,2})\s*[.)]\s*(?=[^\d\s])(.{1,60})$')
NO_HEADING_KEY  = "문서 메모"   # 날짜 없는 문서에서 첫 소제목 위쪽(또는 소제목이 없는 문서)
_BAD_FN_CHARS   = re.compile(r'[\\/:*?"<>|\t]')

def parse_heading_key(line: str):
    """번호 소제목 줄이면 '1.월간 만기 전략' 반환, 아니면 None"""
    m = HEADING_PATTERN.match(line)
    if m:
        return f"{m.group(1)}.{m.group(2).strip()}"
    return None

def date_key_to_filename(key: str) -> str:
    """'12.02 월요일' → '12.02_월요일.html' (소제목 키의 / : 등 파일명에 못 쓰는 글자는 _ 로)"""
    return _BAD_FN_CHARS.sub('_', key).replace(' ', '_') + '.html'

def filename_to_date_key(fn: str) -> str:
    """'12.02_월요일.html' → '12.02 월요일'"""
    return fn.replace('_', ' ').replace('.html', '')

_IMG_TAG = re.compile(r'<img\b[^>]*>', re.IGNORECASE)

def html_to_text(raw: str) -> str:
    """
    HTML → 글자만. 검색/미리보기용이라 이미지는 필요 없음:
    <img src="data:...base64"> 를 먼저 지워서 QTextDocument가 이미지를 디코딩(가로×세로×4바이트)하지 않게 함.
    """
    tmp = QTextDocument()
    tmp.setHtml(_IMG_TAG.sub('', raw))
    return tmp.toPlainText()

# ────────────────────────────────────────────────────────────────
#  Syntax Highlighter
# ────────────────────────────────────────────────────────────────
class DateHighlighter(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        self.date_fmt = QTextCharFormat()
        self.date_fmt.setForeground(QColor("#1a73e8"))
        self.date_fmt.setFontWeight(QFont.Bold)
        self.sep_fmt = QTextCharFormat()
        self.sep_fmt.setForeground(QColor("#bbb"))
        self.sep_fmt.setFontItalic(True)
        self.link_fmt = QTextCharFormat()
        self.link_fmt.setForeground(QColor("#1a73e8"))
        self.link_fmt.setFontUnderline(True)

    def highlightBlock(self, text):
        for m in re.finditer(r'/\d{2}\.\d{2}\s+[가-힣]+요일/', text):
            self.setFormat(m.start(), m.end()-m.start(), self.date_fmt)
        for m in re.finditer(r'/===/', text):
            self.setFormat(m.start(), m.end()-m.start(), self.sep_fmt)
        for m in re.finditer(r'<[^<>\n]+>', text):
            self.setFormat(m.start(), m.end()-m.start(), self.link_fmt)

# ────────────────────────────────────────────────────────────────
#  EditorWidget  (왼쪽·오른쪽 공통)
# ────────────────────────────────────────────────────────────────
class MarkCalendar(QCalendarWidget):
    """계산 폼이 저장된 날짜에 주황색 점 표시"""
    def __init__(self):
        super().__init__()
        self.form_dates = set()

    def paintCell(self, painter, rect, qdate):
        super().paintCell(painter, rect, qdate)
        if qdate in self.form_dates:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen); painter.setBrush(QColor("#f57c00"))
            r = 3
            painter.drawEllipse(QPoint(rect.right()-r-2, rect.top()+r+2), r, r)
            painter.restore()


class FoldGutter(QWidget):
    """왼쪽 본문 옆 좁은 띠: 날짜 헤더마다 ▼(펼침) / ▶(접힘) 표시, 클릭하면 접기/펴기"""
    W = 18

    def __init__(self, ed):
        super().__init__(ed)
        self.ed = ed
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("날짜 섹션 접기 / 펴기")

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(QColor("#1a73e8"))
        f = p.font(); f.setPointSize(8); p.setFont(f)
        for b, top, h in self.ed._header_rows():
            p.drawText(QRectF(0, top, self.width(), h), Qt.AlignCenter,
                       "▶" if self.ed.is_folded(b) else "▼")

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton: return
        for b, top, h in self.ed._header_rows():
            if top <= e.y() < top + h:
                self.ed.toggle_fold(b)
                return


class EditorWidget(QTextEdit):
    def __init__(self, parent_win, role='left'):
        super().__init__()
        self.win  = parent_win
        self.role = role   # 'left' | 'right'
        if role == 'left':
            self._init_folding()

    # ── 날짜 섹션 접기 / 펴기 (왼쪽 본문) ─────────────────────────
    #  접힘 상태는 QTextBlock.setVisible 로만 표현 (따로 저장하는 자료 없음,
    #  파일에도 저장되지 않음 → 다시 열면 모두 펼쳐진 상태)
    def _init_folding(self):
        self._gutter = FoldGutter(self)
        self.setViewportMargins(FoldGutter.W, 0, 0, 0)
        self.verticalScrollBar().valueChanged.connect(self._gutter.update)
        self.textChanged.connect(self._gutter.update)
        self.cursorPositionChanged.connect(self._reveal_cursor)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.role == 'left':
            vp = self.viewport().geometry()
            self._gutter.setGeometry(vp.left() - FoldGutter.W, vp.top(),
                                     FoldGutter.W, vp.height())

    @staticmethod
    def _is_header(block):
        return parse_date_key(block.text()) is not None

    @staticmethod
    def _is_section_end(block):
        return EditorWidget._is_header(block) or block.text().strip() == '/===/'

    def _section_body(self, header):
        """헤더 다음 줄부터 다음 날짜 헤더 또는 /===/ 직전까지"""
        b = header.next()
        while b.isValid() and not self._is_section_end(b):
            yield b
            b = b.next()

    def header_for(self, block):
        """block이 속한 날짜 헤더 (위쪽으로 가장 가까운 헤더, /===/ 넘으면 없음)"""
        b = block
        while b.isValid():
            if self._is_header(b): return b
            if b.text().strip() == '/===/' and b != block: return None
            b = b.previous()
        return None

    def is_folded(self, header):
        n = header.next()
        return n.isValid() and not self._is_section_end(n) and not n.isVisible()

    def set_folded(self, header, fold):
        body = list(self._section_body(header))
        if not body: return False
        for b in body:
            b.setVisible(not fold)
        start = body[0].position()
        end   = body[-1].position() + body[-1].length()
        doc = self.document()
        doc.markContentsDirty(start, min(end, doc.characterCount()) - start)
        if fold and start <= self.textCursor().position() < end:
            c = QTextCursor(header); c.movePosition(QTextCursor.EndOfBlock)
            self.setTextCursor(c)
        self.viewport().update(); self._gutter.update()
        return True

    def toggle_fold(self, header):
        fold = not self.is_folded(header)
        if self.set_folded(header, fold):
            self.win.statusBar().showMessage(
                f"{parse_date_key(header.text())} {'접음' if fold else '펼침'}", 1500)

    def fold_all(self, fold):
        b = self.document().begin(); n = 0
        while b.isValid():
            if self._is_header(b) and self.set_folded(b, fold): n += 1
            b = b.next()
        self.win.statusBar().showMessage(
            f"날짜 섹션 {n}개 {'모두 접음' if fold else '모두 펼침'}", 2000)

    def _reveal_cursor(self):
        """검색·이동 등으로 커서가 접힌 곳에 들어가면 그 섹션을 펼침"""
        b = self.textCursor().block()
        if b.isVisible(): return
        h = self.header_for(b)
        if h is not None and self.set_folded(h, False): return
        # 헤더가 지워져 짝을 잃은 숨은 줄 → 그 줄들만 다시 보이기
        lo = b
        while lo.previous().isValid() and not lo.previous().isVisible(): lo = lo.previous()
        hi = b
        while hi.next().isValid() and not hi.next().isVisible(): hi = hi.next()
        x = lo
        while True:
            x.setVisible(True)
            if x == hi: break
            x = x.next()
        self.document().markContentsDirty(lo.position(), hi.position() + hi.length() - lo.position() - 1)
        self.viewport().update(); self._gutter.update()

    def _header_rows(self):
        """화면에 보이는 날짜 헤더: (block, 첫 줄 y, 줄 높이) — 뷰포트 좌표"""
        off = self.verticalScrollBar().value()
        h   = self.viewport().height()
        b = self.cursorForPosition(QPoint(0, 0)).block()
        while b.isValid():
            if b.isVisible():
                lay = b.layout()
                y0 = lay.position().y() - off
                if y0 > h: break
                if lay.lineCount() and self._is_header(b):
                    line = lay.lineAt(0)
                    yield b, y0 + line.y(), line.height()
            b = b.next()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.role != 'left': return
        # 접힌 헤더 끝에 "⋯ N줄" 표시
        p = None
        hoff = self.horizontalScrollBar().value()
        voff = self.verticalScrollBar().value()
        for b, _, _ in self._header_rows():
            if not self.is_folded(b): continue
            if p is None:
                p = QPainter(self.viewport()); p.setPen(QColor("#999"))
                f = p.font(); f.setPointSize(10); f.setItalic(True); p.setFont(f)
            n = sum(1 for _ in self._section_body(b))
            lay = b.layout(); line = lay.lineAt(lay.lineCount() - 1)
            x = lay.position().x() + line.x() + line.naturalTextWidth() + 10 - hoff
            y = lay.position().y() + line.y() - voff
            p.drawText(QRectF(x, y, 200, line.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       f"⋯ {n}줄 접힘")

    def keyPressEvent(self, e):
        # 왼쪽 에디터에서만 날짜 단축키 처리
        if self.role == 'left':
            blk = self.textCursor().block()
            if self._is_header(blk) and self.is_folded(blk) and (
                    (e.text() and e.text().isprintable())
                    or e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Backspace,
                                   Qt.Key_Delete, Qt.Key_Tab)
                    or e.matches(QKeySequence.Paste) or e.matches(QKeySequence.Cut)):
                self.set_folded(blk, False)    # 접힌 채로 편집하면 숨은 줄이 섞이므로 먼저 펼침
            if e.key() == Qt.Key_Return and not e.modifiers():
                if self.win._handle_enter(self): return
            if e.modifiers() == Qt.ControlModifier:
                if e.key() == Qt.Key_Down:  self.win._jump_date(1);  return
                if e.key() == Qt.Key_Up:    self.win._jump_date(-1); return
                if e.key() == Qt.Key_F:     self.win._focus_search(); return
                if e.key() == Qt.Key_I:     self._insert_slash_pair(); return
                if e.key() == Qt.Key_D:     self._insert_today_header(); return
        super().keyPressEvent(e)

    def _insert_slash_pair(self):
        """Ctrl+I: /  / 삽입 후 커서를 슬래시 사이에 위치"""
        cursor = self.textCursor()
        cursor.insertText("/  /")
        # 커서를 뒤에서 2칸 앞으로 (슬래시 사이)
        pos = cursor.position()
        cursor.setPosition(pos - 2)
        self.setTextCursor(cursor)

    def _insert_today_header(self):
        """Ctrl+D: /MM.DD 요일/ 오늘 날짜 헤더 삽입"""
        from datetime import date
        DAYS = ['월요일','화요일','수요일','목요일','금요일','토요일','일요일']
        today = date.today()
        day_str = DAYS[today.weekday()]
        header = f"/{today.month:02d}.{today.day:02d} {day_str}/"
        cursor = self.textCursor()
        cursor.insertText(header)
        self.setTextCursor(cursor)

    PASTE_MAX_W = 500   # 붙여넣는 이미지의 최대 가로(px). 패널이 더 좁으면 패널 너비

    def insertFromMimeData(self, source):
        if source.hasImage():
            img = source.imageData()
            if isinstance(img, QImage) and not img.isNull():
                # 너무 크면 비율 유지하며 축소 (픽셀 자체를 줄여 파일·메모리도 절약)
                max_w = min(self.PASTE_MAX_W,
                            max(100, self.viewport().width() - 40))
                if img.width() > max_w:
                    img = img.scaledToWidth(max_w, Qt.SmoothTransformation)
                buf = QByteArray()
                buf_io = QBuffer(buf)
                buf_io.open(QIODevice.WriteOnly)
                img.save(buf_io, "PNG")
                buf_io.close()
                b64 = bytes(buf.toBase64()).decode('ascii')
                cursor = self.textCursor()
                cursor.insertHtml(
                    f'<img src="data:image/png;base64,{b64}" '
                    f'width="{img.width()}" height="{img.height()}" /><br/>'
                )
                return
        super().insertFromMimeData(source)

    def _image_cursor_at(self, pos):
        """pos 위치의 이미지 문자를 선택한 커서 (이미지가 아니면 None)"""
        c = self.cursorForPosition(pos)
        p = c.position()
        for start in (p, p - 1):          # 커서 오른쪽/왼쪽 글자 확인
            if start < 0 or start + 1 >= self.document().characterCount(): continue
            sel = QTextCursor(self.document())
            sel.setPosition(start)
            sel.setPosition(start + 1, QTextCursor.KeepAnchor)
            if sel.charFormat().isImageFormat() and sel.selectedText() == '\ufffc':
                return sel
        return None

    def _resize_image(self, sel):
        """우클릭 → 이미지 크기 조정: 너비(px) 입력, 높이는 비율 유지"""
        fmt = sel.charFormat().toImageFormat()
        res = self.document().resource(QTextDocument.ImageResource, QUrl(fmt.name()))
        nat = res if isinstance(res, QImage) else (res.toImage() if isinstance(res, QPixmap) else QImage())
        nat_w, nat_h = (nat.width(), nat.height()) if not nat.isNull() else (0, 0)
        cur_w = fmt.width() or nat_w or 300
        cur_h = fmt.height() or nat_h or cur_w
        ratio = (nat_h / nat_w) if nat_w else (cur_h / cur_w)
        hint = f" (원본 {nat_w}×{nat_h})" if nat_w else ""
        w, ok = QInputDialog.getInt(self, "이미지 크기 조정",
                                    f"너비(px){hint}:", int(round(cur_w)), 20, 5000, 10)
        if not ok: return
        fmt.setWidth(w)
        fmt.setHeight(max(1, round(w * ratio)))
        sel.setCharFormat(fmt)

    def mousePressEvent(self, e):
        super().mousePressEvent(e)
        if e.button() != Qt.LeftButton: return
        cursor = self.cursorForPosition(e.pos())
        block_text = cursor.block().text()
        pos_in_block = cursor.positionInBlock()
        # <파일명> 클릭 → 파일 열기
        for m in re.finditer(r'<([^<>\n]+)>', block_text):
            if m.start() <= pos_in_block <= m.end():
                self.win._open_file_tag(m.group(1).strip())
                return
        # Ctrl+클릭 → 단어 전체 검색
        if e.modifiers() == Qt.ControlModifier:
            word = self._word_at(cursor)
            if word:
                self.win._search_word_in_dates(word)

    def mouseDoubleClickEvent(self, e):
        super().mouseDoubleClickEvent(e)
        if e.button() != Qt.LeftButton: return
        cursor = self.cursorForPosition(e.pos())
        block_text = cursor.block().text()
        pos_in_block = cursor.positionInBlock()

        # 1) 형식 완성된 날짜 헤더 더블클릭 → 우측 패널 토글
        for m in re.finditer(r'/\d{2}\.\d{2}\s+[가-힣]+요일/', block_text):
            if m.start() <= pos_in_block <= m.end():
                self.win._toggle_detail_panel()
                return

        # 2) 형식 없는 날짜 패턴 더블클릭 → /MM.DD 요일/ 형식 변환 후 패널 오픈
        raw = re.search(r'(\d{1,2})\.(\d{2})(?:\s+([가-힣]+요일))?', block_text)
        if raw and raw.start() <= pos_in_block <= raw.end():
            self.win._format_date_line(cursor.block())
            # 변환 완료 후 패널도 바로 열기
            QTimer.singleShot(100, self.win._open_detail_panel)

    def contextMenuEvent(self, e):
        menu = self.createStandardContextMenu()
        img_sel = self._image_cursor_at(e.pos())
        if img_sel is not None:
            menu.addSeparator()
            menu.addAction("이미지 크기 조정...", lambda: self._resize_image(img_sel))
        key = None
        if self.role == 'right':
            key = self.win.detail_panel.current_key()
        else:
            # 우클릭한 줄이 속한 날짜(위쪽으로 가장 가까운 날짜 헤더)의 계산표
            block = self.cursorForPosition(e.pos()).block()
            while block.isValid():
                m = re.search(r'/\s*(\d{2}\.\d{2}\s+[가-힣]+요일)\s*/', block.text())
                if m: key = re.sub(r'\s+', ' ', m.group(1)); break
                if block.text().strip() == '/===/' and block != self.cursorForPosition(e.pos()).block():
                    break                           # 다른 날짜 섹션 밖
                block = block.previous()
        if key or self.role == 'right':
            menu.addSeparator()
            self.win._add_form_actions(menu, key)
        if self.role == 'left':
            menu.addSeparator()
            hdr = self.header_for(self.cursorForPosition(e.pos()).block())
            if hdr is not None and any(True for _ in self._section_body(hdr)):
                folded = self.is_folded(hdr)
                menu.addAction(("▼ 이 날짜 펼치기" if folded else "▶ 이 날짜 접기"),
                               lambda h=hdr: self.toggle_fold(h))
            menu.addAction("▶ 모든 날짜 접기", lambda: self.fold_all(True))
            menu.addAction("▼ 모든 날짜 펼치기", lambda: self.fold_all(False))
        menu.exec_(e.globalPos())
        # createStandardContextMenu()의 메뉴는 에디터가 부모라 GC로 안 사라짐 → 우클릭마다 쌓이던 것 정리
        menu.deleteLater()

    def _word_at(self, cursor):
        """커서 위치의 단어 반환 (한글/영문/숫자)"""
        c = QTextCursor(cursor)
        c.select(QTextCursor.WordUnderCursor)
        word = c.selectedText().strip()
        # 의미없는 단일 기호 제외
        return word if len(word) > 1 else None

# ────────────────────────────────────────────────────────────────
#  Detail Panel (오른쪽 — 날짜별 세부기록)
# ────────────────────────────────────────────────────────────────
class DetailPanel(QWidget):
    """
    오른쪽 패널: 현재 날짜 키에 대응하는 세부 에디터 + 헤더 표시
    날짜 전환 시 기존 내용 자동 저장 후 새 파일 로드
    """
    def __init__(self, parent_win):
        super().__init__()
        self.win         = parent_win
        self._cur_key    = None   # 현재 로드된 날짜 키
        self._cur_path   = None   # 현재 파일 경로
        self._dirty      = False
        self._loading    = False
        # 자동저장 타이머 (입력 후 2초)
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(2000)
        self._autosave_timer.timeout.connect(self._autosave)
        self._init_ui()

    def _init_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ── 헤더 바 ──
        hdr = QWidget()
        hdr.setStyleSheet("background:#0f9d58;")
        hdr.setFixedHeight(32)
        hdr_lay = QHBoxLayout(hdr)
        hdr_lay.setContentsMargins(10, 0, 10, 0)

        self.lbl_date = QLabel("세부 기록")
        self.lbl_date.setStyleSheet("color:#fff;font-weight:700;font-size:12px;")
        self.lbl_saved = QLabel("")
        self.lbl_saved.setStyleSheet("color:#a8f0c6;font-size:11px;")

        btn_save = QPushButton("💾 저장")
        btn_save.setFixedHeight(22)
        btn_save.setStyleSheet(
            "QPushButton{border:1px solid #fff;border-radius:4px;"
            "color:#fff;background:transparent;font-size:11px;padding:0 8px;}"
            "QPushButton:hover{background:rgba(255,255,255,0.15);}")
        btn_save.clicked.connect(self.save_current)

        btn_clear = QPushButton("✕ 비우기")
        btn_clear.setFixedHeight(22)
        btn_clear.setStyleSheet(btn_save.styleSheet())
        btn_clear.clicked.connect(self._clear_editor)

        hdr_lay.addWidget(self.lbl_date)
        hdr_lay.addStretch()
        hdr_lay.addWidget(self.lbl_saved)
        hdr_lay.addSpacing(8)
        hdr_lay.addWidget(btn_save)
        hdr_lay.addWidget(btn_clear)
        lay.addWidget(hdr)

        # ── 에디터 ──
        self.editor = EditorWidget(self.win, role='right')
        self.editor.setAcceptRichText(True)
        self.editor.document().setDefaultFont(QFont("맑은 고딕", 12))
        self.editor.setPlaceholderText(
            "← 왼쪽에서 날짜 섹션으로 이동하면\n"
            "   해당 날짜의 세부 기록이 여기에 로드됩니다.\n\n"
            "   날짜 구분이 없는 문서는 1. 2. 3. 같은 번호 소제목별로,\n"
            "   소제목이 없으면 문서 하나에 메모 하나로 기록됩니다.\n\n"
            "   날짜가 선택되지 않은 상태에서도\n"
            "   자유롭게 메모할 수 있습니다.")
        self.editor.textChanged.connect(self._on_text_changed)
        # 메모(위) + 계산표(아래, 필요할 때만 생성)
        self.v_split = QSplitter(Qt.Vertical)
        self.v_split.addWidget(self.editor)
        self.sheet_widget = None
        lay.addWidget(self.v_split)

    # ── 날짜별 계산표 (메모 아래 엑셀 표) ─────────────────────
    def _sheet_path(self):
        return os.path.splitext(self._cur_path)[0] + '.sheet.json' if self._cur_path else None

    def show_sheet(self, option_strategy=None):
        """계산표를 메모 아래에 표시. 처음 쓸 때만 mini_sheet 모듈을 불러옴."""
        if self.sheet_widget is None:
            from mini_sheet import MiniSheetWidget
            self.sheet_widget = MiniSheetWidget(on_saved=self.win._on_form_saved,
                                                on_close=self._release_sheet)
            self.v_split.addWidget(self.sheet_widget)
            self.v_split.setStretchFactor(0, 1); self.v_split.setStretchFactor(1, 1)
        self.sheet_widget.load(self._sheet_path(), self._cur_key or "날짜 없음")
        self.sheet_widget.show()
        h = max(self.v_split.height(), 400)
        self.v_split.setSizes([h * 2 // 5, h * 3 // 5])
        if option_strategy:
            self.sheet_widget.insert_option_form(option_strategy)
        else:
            self.sheet_widget.table.setFocus()

    def _sync_sheet(self):
        """날짜가 바뀌면 그 날짜의 계산표로 전환 (없으면 표 위젯 자체를 해제)"""
        path = self._sheet_path()
        if path and os.path.exists(path):
            self.show_sheet()
        else:
            self._release_sheet()

    def _release_sheet(self):
        """
        계산표를 닫거나 계산표 없는 날짜로 가면 위젯(표 칸 800개 × 보이는 칸 수 + 셀 캐시)을 해제.
        숨겨만 두면 한 번 연 뒤로는 프로그램 끝날 때까지 메모리에 남음. 다시 열 때 새로 만듦.
        """
        sw, self.sheet_widget = self.sheet_widget, None
        if sw is not None:
            sw.hide()
            sw.deleteLater()   # ✕ 버튼 클릭 처리 중일 수 있어 즉시 삭제하지 않고 다음 이벤트 루프에서

    # ── 외부 호출 ─────────────────────────────────────────────
    def switch_to(self, date_key: str, detail_dir: str):
        """
        날짜 키가 바뀔 때 호출.
        1) 현재 내용 자동 저장
        2) 새 날짜 파일 로드
        """
        if date_key == self._cur_key:
            return
        # 현재 저장 (바뀐 게 있을 때만 — 안 바뀌었으면 toHtml 문자열을 만들 필요 없음)
        self.save_if_dirty()
        # 새 파일 로드
        self._cur_key = date_key
        fn = date_key_to_filename(date_key)
        self._cur_path = os.path.join(detail_dir, fn) if detail_dir else None
        self._load_file()
        self.lbl_date.setText(f"📝  {date_key}  세부 기록")
        self._sync_sheet()
        self.lbl_saved.setText("")

    def save_current(self, silent=False):
        if self._cur_path is None or self._loading:
            return
        try:
            os.makedirs(os.path.dirname(self._cur_path), exist_ok=True)
            with open(self._cur_path, 'w', encoding='utf-8') as f:
                f.write(self.editor.toHtml())
            self._dirty = False
            if not silent:
                self.lbl_saved.setText("저장됨 ✓")
                QTimer.singleShot(2500, self.lbl_saved.clear)
        except Exception as ex:
            if not silent:
                QMessageBox.critical(self.win, "저장 오류", str(ex))

    def save_if_dirty(self):
        if self._dirty:
            self._autosave_timer.stop()
            self.save_current(silent=True)

    def reset(self):
        """왼쪽 문서(탭)가 바뀔 때: 지금 메모를 저장하고 빈 상태로 (계산표도 해제)"""
        self.save_if_dirty()
        self._cur_key  = None
        self._cur_path = None
        self._load_file()
        self.lbl_date.setText("세부 기록")
        self.lbl_saved.setText("")
        self._sync_sheet()

    def get_editor(self):
        return self.editor

    def current_key(self):
        return self._cur_key

    def show_search_results(self, word: str, results: list):
        """
        단어 검색 결과를 우측 패널에 표시.
        results: [(date_key, source, [line, ...]), ...]
          source: '본문' | '메모'
        """
        self.save_if_dirty()
        self._cur_key  = None
        self._cur_path = None
        self.lbl_date.setText(f"🔍  '{word}'  검색 결과")
        total = sum(len(v) for _, _, v in results)
        self.lbl_saved.setText(f"{total}건")

        if not results:
            self.editor.setHtml(
                "<p style='color:#888;margin:16px;'>검색 결과가 없습니다.</p>")
            return

        def hl(text, w):
            return re.sub(
                f'({re.escape(w)})',
                r'<mark style="background:#fff176;">\1</mark>',
                text, flags=re.IGNORECASE)

        SOURCE_COLOR = {'본문': '#1a73e8', '메모': '#0f9d58'}
        html_parts = ["<html><body style='font-family:맑은 고딕;font-size:12px;'>"]
        for date_key, source, lines in results:
            color = SOURCE_COLOR.get(source, '#555')
            html_parts.append(
                f"<p style='margin:12px 8px 4px;font-weight:700;"
                f"color:{color};border-bottom:1px solid #e0e0e0;"
                f"padding-bottom:4px;'>📅 {date_key} "
                f"<span style='font-size:10px;font-weight:400;"
                f"background:{color};color:#fff;padding:1px 6px;"
                f"border-radius:8px;'>{source}</span></p>")
            for line in lines:
                html_parts.append(
                    f"<p style='margin:2px 16px;color:#333;'>{hl(line.strip(), word)}</p>")
        html_parts.append("</body></html>")

        self._loading = True
        self.editor.setHtml("".join(html_parts))
        self._loading = False
        self._dirty   = False

    # ── 내부 ──────────────────────────────────────────────────
    def _load_file(self):
        self._loading = True
        if self._cur_path and os.path.exists(self._cur_path):
            try:
                with open(self._cur_path, 'r', encoding='utf-8') as f:
                    self.editor.setHtml(f.read())
            except:
                self.editor.clear()
        else:
            self.editor.clear()
        self._dirty   = False
        self._loading = False

    def _on_text_changed(self):
        if not self._loading:
            self._dirty = True
            self._autosave_timer.start()  # 입력 후 2초 뒤 자동저장

    def _autosave(self):
        """2초 무입력 후 자동저장"""
        if self._dirty:
            self.save_current(silent=True)
            self.lbl_saved.setText("자동저장 ✓")
            QTimer.singleShot(2000, self.lbl_saved.clear)

    def _clear_editor(self):
        ans = QMessageBox.question(
            self.win, "비우기 확인",
            "현재 세부 기록을 비우시겠습니까?\n(저장된 파일에는 아직 반영되지 않습니다)",
            QMessageBox.Yes | QMessageBox.No)
        if ans == QMessageBox.Yes:
            self.editor.clear()

# ────────────────────────────────────────────────────────────────
#  Snippet Dialog
# ────────────────────────────────────────────────────────────────
class SnippetDialog(QDialog):
    def __init__(self, parent, snippets):
        super().__init__(parent)
        self.setWindowTitle("스니펫 관리")
        self.setMinimumSize(480, 400)
        self.snippets = list(snippets)
        self._init_ui()

    def _init_ui(self):
        lay = QVBoxLayout(self)
        self.lst = QListWidget()
        self._refresh_list()
        lay.addWidget(self.lst)
        form_box = QGroupBox("새 스니펫 추가")
        fl = QFormLayout(form_box)
        self.inp_trigger = QLineEdit(); self.inp_trigger.setPlaceholderText("트리거 (예: ;hi)")
        self.inp_desc    = QLineEdit(); self.inp_desc.setPlaceholderText("설명")
        self.inp_text    = QTextEdit(); self.inp_text.setMaximumHeight(80)
        self.inp_text.setPlaceholderText("삽입될 텍스트")
        fl.addRow("트리거:", self.inp_trigger)
        fl.addRow("설명:", self.inp_desc)
        fl.addRow("내용:", self.inp_text)
        lay.addWidget(form_box)
        btn_row = QHBoxLayout()
        add_btn = QPushButton("추가"); add_btn.clicked.connect(self._add)
        del_btn = QPushButton("선택 삭제"); del_btn.setObjectName("danger"); del_btn.clicked.connect(self._delete)
        ok_btn  = QPushButton("확인"); ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(add_btn); btn_row.addWidget(del_btn); btn_row.addStretch(); btn_row.addWidget(ok_btn)
        lay.addLayout(btn_row)

    def _refresh_list(self):
        self.lst.clear()
        for s in self.snippets:
            self.lst.addItem(f"[{s['trigger']}]  {s['desc']}  →  {s['text'][:30]}")

    def _add(self):
        t = self.inp_trigger.text().strip()
        d = self.inp_desc.text().strip()
        tx = self.inp_text.toPlainText()
        if not t or not tx:
            QMessageBox.warning(self, "오류", "트리거와 내용은 필수입니다."); return
        self.snippets.append({"trigger": t, "desc": d, "text": tx})
        self._refresh_list()
        self.inp_trigger.clear(); self.inp_desc.clear(); self.inp_text.clear()

    def _delete(self):
        row = self.lst.currentRow()
        if row >= 0:
            self.snippets.pop(row); self._refresh_list()

    def get_snippets(self):
        return self.snippets

# ────────────────────────────────────────────────────────────────
#  Compound Search Dialog
# ────────────────────────────────────────────────────────────────
class CompoundSearchDialog(QDialog):
    def __init__(self, parent, get_text_fn, parse_dates_fn, scroll_to_fn,
                 get_doc_fn, activate_doc_fn, open_path_fn):
        super().__init__(parent)
        self.get_text    = get_text_fn
        self.get_doc     = get_doc_fn        # 지금 편집기에 보이는 QTextDocument
        self.activate_doc= activate_doc_fn   # 그 문서 탭으로 전환 (닫혔으면 False)
        self.open_path   = open_path_fn      # 추가 파일을 탭으로 열기 (실패하면 False)
        self._main_doc   = None
        self.parse_dates = parse_dates_fn
        self.scroll_to   = scroll_to_fn
        self.setWindowTitle("🔍 복합 검색")
        self.setMinimumSize(720, 500)
        self.resize(800, 560)
        self._all_keys = []
        self._results  = []
        self._init_ui()
        self._refresh_date_combos()

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)
        cond_box = QGroupBox("검색 조건")
        cond_box.setStyleSheet("QGroupBox{font-weight:600;font-size:12px;}")
        fl = QFormLayout(cond_box)
        fl.setSpacing(8)
        date_row = QHBoxLayout()
        self.cmb_from = QComboBox(); self.cmb_from.setMinimumWidth(160)
        self.cmb_to   = QComboBox(); self.cmb_to.setMinimumWidth(160)
        self.chk_all_dates = QCheckBox("전체 날짜")
        self.chk_all_dates.stateChanged.connect(self._toggle_date_range)
        date_row.addWidget(self.cmb_from); date_row.addWidget(QLabel("~"))
        date_row.addWidget(self.cmb_to); date_row.addSpacing(12)
        date_row.addWidget(self.chk_all_dates)
        # 날짜 헤더(/MM.DD 요일/) 밖의 줄까지 전부 검색: 날짜 없는 줄은 "Line N" 으로 표시
        self.chk_no_date = QCheckBox("날짜 구분 없이 검색")
        self.chk_no_date.setToolTip("날짜 범위와 상관없이 문서 전체 줄을 검색합니다.\n"
                                    "날짜 섹션 밖의 줄은 날짜 대신 줄 번호(Line N)로 표시됩니다.")
        self.chk_no_date.stateChanged.connect(self._toggle_date_range)
        date_row.addSpacing(8); date_row.addWidget(self.chk_no_date)
        date_row.addStretch()
        date_w = QWidget(); date_w.setLayout(date_row)
        fl.addRow("날짜 범위:", date_w)
        kw_row = QHBoxLayout()
        self.inp_keyword = QLineEdit()
        self.inp_keyword.setPlaceholderText("검색어 (쉼표로 AND 검색)")
        self.inp_keyword.returnPressed.connect(self._keyword_enter)
        self.inp_keyword.installEventFilter(self)   # ↑/↓ 로 결과 이동
        self._last_query = None
        self.chk_case = QCheckBox("대소문자 구분")
        kw_row.addWidget(self.inp_keyword); kw_row.addSpacing(8)
        kw_row.addWidget(self.chk_case); kw_row.addStretch()
        kw_w = QWidget(); kw_w.setLayout(kw_row)
        fl.addRow("검색어:", kw_w)
        # 함께 검색할 다른 파일 (최대 4개). 목록은 저장해 두고 다음에 자동으로 다시 보여줌.
        # 파일 내용은 검색할 때만 한 개씩 읽고 바로 버림 → 열어 두는 메모리 없음
        self._extra = self._load_extra_list()          # [{'path':..., 'on':bool}, ...]
        self._extra_row = QHBoxLayout(); self._extra_row.setContentsMargins(0, 0, 0, 0)
        extra_w = QWidget(); extra_w.setLayout(self._extra_row)
        fl.addRow("추가 파일:", extra_w)
        self._rebuild_extra_row()
        root.addWidget(cond_box)
        btn_row = QHBoxLayout()
        btn_search = QPushButton("🔍 검색")
        btn_search.setFixedHeight(32)
        btn_search.setStyleSheet(
            "QPushButton{background:#1a73e8;color:#fff;border:none;border-radius:6px;"
            "font-size:13px;padding:0 20px;}QPushButton:hover{background:#1558b0;}")
        btn_search.clicked.connect(self._search_and_select_first)
        btn_search.setAutoDefault(False)   # Enter 가 버튼까지 눌러 검색이 두 번 돌던 것 방지
        self.lbl_count = QLabel("")
        self.lbl_count.setStyleSheet("font-size:12px;color:#555;")
        btn_row.addWidget(btn_search); btn_row.addSpacing(12)
        btn_row.addWidget(self.lbl_count); btn_row.addStretch()
        root.addLayout(btn_row)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["날짜","줄번호","내용 미리보기","매칭 키워드","파일"])
        hh = self.table.horizontalHeader()
        for c, mode in enumerate((QHeaderView.ResizeToContents, QHeaderView.ResizeToContents,
                                  QHeaderView.Stretch, QHeaderView.ResizeToContents,
                                  QHeaderView.Interactive)):
            hh.setSectionResizeMode(c, mode)
        self.table.setColumnWidth(4, 140)   # 긴 파일명은 … 로 줄임 (마우스를 올리면 전체 경로)
        self.table.setColumnHidden(4, True)   # 추가 파일을 함께 검색했을 때만 보임
        self.table.verticalHeader().setDefaultSectionSize(34)   # 글씨를 키운 만큼 행 높이도
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setStyleSheet(
            "QTableWidget{border:1px solid #ddd;border-radius:6px;font-size:14px;}"
            "QTableWidget::item{padding:6px 8px;}"
            "QTableWidget::item:selected{background:#e8f0fe;color:#1a73e8;}"
            "QHeaderView::section{background:#f5f5f5;border:none;border-bottom:1px solid #ddd;"
            "padding:6px 8px;font-weight:600;font-size:14px;}")
        self.table.itemDoubleClicked.connect(self._jump_to_result)
        # ↑/↓/PgUp/PgDn/Home/End 로 행이 바뀌면 본문 이동 + 노란 줄 강조 (Ctrl+F 목록과 같음)
        self.table.currentCellChanged.connect(
            lambda r, c, pr, pc: r >= 0 and r != pr and self._jump_row(r))
        self.table.installEventFilter(self)          # 표에서 Enter: 다음 결과
        root.addWidget(self.table)
        bottom_row = QHBoxLayout()
        btn_jump = QPushButton("→ 본문으로 이동"); btn_jump.clicked.connect(self._jump_to_selected)
        btn_close = QPushButton("닫기"); btn_close.clicked.connect(self.close)
        btn_jump.setAutoDefault(False); btn_close.setAutoDefault(False)
        hint = QLabel("Enter: 다음 결과 · ↑/↓: 이전/다음 · 더블클릭: 해당 위치로 이동")
        hint.setStyleSheet("font-size:10px;color:#aaa;")
        bottom_row.addWidget(hint); bottom_row.addStretch()
        bottom_row.addWidget(btn_jump); bottom_row.addWidget(btn_close)
        root.addLayout(bottom_row)

    def _refresh_date_combos(self):
        dates = self.parse_dates(self.get_text())
        self._all_keys = sorted(dates.keys(), key=lambda d: (
            int(d.split(' ')[0].split('.')[0])*100 + int(d.split(' ')[0].split('.')[1])
        ))
        self.cmb_from.clear(); self.cmb_to.clear()
        self.cmb_from.addItems(self._all_keys)
        self.cmb_to.addItems(self._all_keys)
        if self._all_keys:
            self.cmb_from.setCurrentIndex(0)
            self.cmb_to.setCurrentIndex(len(self._all_keys)-1)

    def _toggle_date_range(self, _state=None):
        enabled = not (self.chk_all_dates.isChecked() or self.chk_no_date.isChecked())
        self.cmb_from.setEnabled(enabled); self.cmb_to.setEnabled(enabled)

    # ── 추가 파일 (함께 검색) ─────────────────────────────────────
    @staticmethod
    def _load_extra_list():
        try:
            with open(SEARCH_FILES, encoding='utf-8') as f:
                items = json.load(f)
            return [{'path': str(d['path']), 'on': bool(d.get('on', True))}
                    for d in items if isinstance(d, dict) and d.get('path')][:MAX_EXTRA_FILES]
        except Exception:
            return []

    def _save_extra_list(self):
        try:
            with open(SEARCH_FILES, 'w', encoding='utf-8') as f:
                json.dump(self._extra, f, ensure_ascii=False)
        except Exception: pass

    def _rebuild_extra_row(self):
        lay = self._extra_row
        while lay.count():
            it = lay.takeAt(0)
            if it.widget(): it.widget().deleteLater()
        for i, d in enumerate(self._extra):
            exists = os.path.exists(d['path'])
            name = os.path.basename(d['path'])
            if len(name) > 22: name = name[:20] + "…"
            chk = QCheckBox(name + ("" if exists else " (없음)"))
            chk.setChecked(d['on'] and exists); chk.setEnabled(exists)
            chk.setToolTip(d['path'] + "\n체크: 함께 검색 · 해제: 현재 파일만")
            chk.toggled.connect(lambda on, i=i: self._set_extra_on(i, on))
            rm = QToolButton(); rm.setText("✕"); rm.setAutoRaise(True)
            rm.setToolTip("목록에서 빼기"); rm.clicked.connect(lambda _=False, i=i: self._remove_extra(i))
            lay.addWidget(chk); lay.addWidget(rm); lay.addSpacing(6)
        btn = QPushButton(f"📂 파일 추가 ({len(self._extra)}/{MAX_EXTRA_FILES})")
        btn.setAutoDefault(False)
        btn.setEnabled(len(self._extra) < MAX_EXTRA_FILES)
        btn.clicked.connect(self._add_extra_files)
        lay.addWidget(btn); lay.addStretch()

    def _set_extra_on(self, i, on):
        if 0 <= i < len(self._extra):
            self._extra[i]['on'] = on; self._save_extra_list()

    def _remove_extra(self, i):
        if 0 <= i < len(self._extra):
            del self._extra[i]; self._save_extra_list(); self._rebuild_extra_row()

    def _add_extra_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "함께 검색할 파일 (최대 %d개)" % MAX_EXTRA_FILES, SAVE_DIR,
            "문서 파일 (*.html *.htm *.txt);;모든 파일 (*)")
        have = {os.path.abspath(d['path']) for d in self._extra}
        skipped = 0
        for p in paths:
            ap = os.path.abspath(p)
            if ap in have: continue
            if len(self._extra) >= MAX_EXTRA_FILES: skipped += 1; continue
            self._extra.append({'path': ap, 'on': True}); have.add(ap)
        if skipped:
            QMessageBox.information(self, "파일 추가", f"최대 {MAX_EXTRA_FILES}개까지만 추가됩니다. ({skipped}개 제외)")
        self._save_extra_list(); self._rebuild_extra_row()

    def _active_extra(self):
        return [d['path'] for d in self._extra if d['on'] and os.path.exists(d['path'])]

    @staticmethod
    def _read_text(path):
        """검색용으로 파일 글자만 읽기 (HTML 이면 태그·이미지 제거). 호출한 쪽이 다 쓰면 버림."""
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            raw = f.read()
        if path.lower().endswith(('.html', '.htm')) or raw.lstrip()[:15].lower().startswith(('<!doctype', '<html')):
            return html_to_text(raw)
        return raw

    @staticmethod
    def _md(key):
        """'MM.DD 요일' → MMDD 정수 (날짜 정렬·범위 비교용)"""
        mmdd = key.split(' ')[0].split('.')
        return int(mmdd[0]) * 100 + int(mmdd[1])

    @classmethod
    def _collect_targets(cls, lines, no_date, key_ok):
        """검색 대상 줄 [(날짜키 또는 None, 줄번호, 줄내용)].
        날짜 구분 없이(또는 날짜 헤더가 없는 파일): 문서 순서대로 모든 줄 /
        기본: key_ok 를 통과한 날짜 섹션의 줄만, 날짜 순서로"""
        targets, section_lines, cur_key = [], {}, None
        for ln, line in enumerate(lines, start=1):
            m = re.match(r'^/(\d{2}\.\d{2}\s+[가-힣]+요일)/', line)
            if m: cur_key = m.group(1).strip()
            elif line.strip() == '/===/': cur_key = None
            elif not line.strip(): continue
            elif no_date:
                targets.append((cur_key, ln, line))
            elif cur_key and key_ok(cur_key):
                section_lines.setdefault(cur_key, []).append((cur_key, ln, line))
            if no_date and m:   # 날짜 헤더 줄 자체도 검색 대상 (그 날짜로 표시)
                targets.append((cur_key, ln, line))
        if not no_date:
            for dk in sorted(section_lines, key=cls._md):
                targets.extend(section_lines[dk])
        return targets

    @staticmethod
    def _match(targets, kws, case, keywords, starts, src, out):
        """targets 중 모든 검색어가 들어 있는 줄을 out 에 추가.
        현재 파일(src=None): pos = 문서 전체 위치 / 추가 파일: pos = 줄 안 위치 (열 때 다시 계산)"""
        kw_text = ', '.join(keywords)
        for dk, ln, line_text in targets:
            check = line_text if case else line_text.lower()
            if all(k in check for k in kws):
                off = max(check.find(kws[0]), 0)   # 첫 검색어 자리 (못 찾으면 줄 처음)
                pos = starts[ln-1] + off if starts is not None else off
                label = dk if dk else f"Line {ln}"   # 날짜 없는 줄은 줄 번호로 표시
                out.append((label, ln, line_text.strip()[:80], kw_text, pos, len(keywords[0]), src))

    def _run_search(self):
        keyword = self.inp_keyword.text().strip()
        if not keyword:
            QMessageBox.warning(self, "검색어 없음", "검색어를 입력해 주세요."); return
        text  = self.get_text()
        case  = self.chk_case.isChecked()
        if self.chk_all_dates.isChecked() or not self._all_keys:
            key_ok = lambda k: True
        else:
            lo, hi = self._md(self.cmb_from.currentText() or self._all_keys[0]), \
                     self._md(self.cmb_to.currentText() or self._all_keys[-1])
            if lo > hi: lo, hi = hi, lo
            key_ok = lambda k, lo=lo, hi=hi: lo <= self._md(k) <= hi
        keywords = [k.strip() for k in keyword.split(',') if k.strip()]
        kws = keywords if case else [k.lower() for k in keywords]
        no_date = self.chk_no_date.isChecked()
        self._results = []
        # ① 현재 파일
        lines = text.split('\n'); del text
        # 줄 시작 위치를 한 번만 계산 (예전엔 결과마다 lines[:ln-1] 리스트를 새로 만들어 합산)
        starts, acc = [], 0
        for l in lines:
            starts.append(acc); acc += len(l) + 1
        self._main_doc = self.get_doc()
        # 날짜 헤더가 하나도 없는 문서는 자동으로 "날짜 구분 없이"처럼 (추가 파일과 같은 규칙)
        main_nd = no_date or not any(DATE_PATTERN.match(l) for l in lines)
        self._match(self._collect_targets(lines, main_nd, key_ok), kws, case, keywords,
                    starts, None, self._results)
        del lines, starts
        # ② 추가 파일: 한 개씩 읽어 검색하고 바로 버림 (메모리에 동시에 올려 두지 않음)
        # 지금 보고 있는 파일이 추가 목록에도 있으면 두 번 나오지 않게 뺌
        cur = getattr(self.parent(), 'current_file', None)
        cur = os.path.abspath(cur) if cur else None
        extra = [p for p in self._active_extra() if os.path.abspath(p) != cur]
        errors = []
        for path in extra:
            try:
                ftext = self._read_text(path)
            except Exception as e:
                errors.append(f"{os.path.basename(path)}: {e}"); continue
            flines = ftext.split('\n'); del ftext
            has_dates = any(DATE_PATTERN.match(l) for l in flines)
            # 날짜 헤더가 없는 파일은 "날짜 구분 없이"처럼 모든 줄을 Line N 으로
            self._match(self._collect_targets(flines, no_date or not has_dates, key_ok),
                        kws, case, keywords, None, path, self._results)
            del flines
        self.table.setColumnHidden(4, not extra)
        if errors:
            QMessageBox.warning(self, "추가 파일 읽기 실패", "\n".join(errors))
        self._last_query = self._cur_query()
        self._populate_table()

    def _populate_table(self):
        self.table.setRowCount(0)
        count = len(self._results)
        self.lbl_count.setText(f"총 <b>{count}</b>건" if count else "결과 없음")
        self.table.blockSignals(True)   # 채우는 동안 currentCellChanged 로 본문이 움직이지 않게
        main_name = "현재 파일"
        for i, (dk, ln, preview, matched_kw, char_pos, _n, src) in enumerate(self._results):
            self.table.insertRow(i)
            di = QTableWidgetItem(dk)
            di.setForeground(QColor("#1a73e8" if not dk.startswith("Line ") else "#6a1b9a"))
            f = di.font(); f.setBold(True); di.setFont(f)
            li = QTableWidgetItem(str(ln)); li.setTextAlignment(Qt.AlignCenter)
            pi = QTableWidgetItem(preview); pi.setData(Qt.UserRole, char_pos)
            ki = QTableWidgetItem(matched_kw); ki.setForeground(QColor("#e53935"))
            fi = QTableWidgetItem(os.path.basename(src) if src else main_name)
            fi.setForeground(QColor("#00796b" if src else "#888"))
            fi.setToolTip(src or "검색할 때 보고 있던 문서")
            di.setData(Qt.UserRole, char_pos)
            self.table.setItem(i,0,di); self.table.setItem(i,1,li)
            self.table.setItem(i,2,pi); self.table.setItem(i,3,ki); self.table.setItem(i,4,fi)
        self.table.setCurrentCell(-1, -1)
        self.table.blockSignals(False)

    # ── 키보드 탐색 (Ctrl+F 검색과 같은 방식) ──────────────────────
    def _cur_query(self):
        return (self.inp_keyword.text().strip(), self.chk_case.isChecked(),
                self.chk_all_dates.isChecked(), self.chk_no_date.isChecked(),
                self.cmb_from.currentText(), self.cmb_to.currentText(),
                tuple(self._active_extra()))

    def _keyword_enter(self):
        """검색어 칸 Enter: 조건이 바뀌었으면 새로 검색 후 첫 결과, 같으면 다음 결과"""
        if self._results and self._cur_query() == self._last_query:
            self._step(1)
        else:
            self._search_and_select_first()

    def _search_and_select_first(self):
        self._run_search()
        if self._results: self.table.setCurrentCell(0, 0)   # currentCellChanged → _jump_row

    def _step(self, d):
        """다음(+1) / 이전(-1) 결과로 (끝에서 처음으로 순환)"""
        n = self.table.rowCount()
        if not n: return
        cur = self.table.currentRow()
        row = (cur + d) % n if cur >= 0 else 0
        if row == cur: self._jump_row(row)   # 결과 1건: 다시 강조
        else: self.table.setCurrentCell(row, 0)   # currentCellChanged → _jump_row

    def eventFilter(self, obj, e):
        if e.type() == QEvent.KeyPress and not (e.modifiers() & ~Qt.KeypadModifier):
            k = e.key()
            # 검색어 칸 ↑/↓: 이전/다음 결과 (포커스는 검색어 칸에 그대로)
            if obj is self.inp_keyword and k in (Qt.Key_Up, Qt.Key_Down) and self._results:
                self._step(1 if k == Qt.Key_Down else -1); return True
            # 결과 표 Enter: 다음 결과
            if obj is self.table and k in (Qt.Key_Return, Qt.Key_Enter):
                self._step(1); return True
        return super().eventFilter(obj, e)

    def _jump_row(self, row):
        if not (0 <= row < len(self._results)): return
        _dk, ln, _p, _kw, pos, n, src = self._results[row]
        self.table.scrollToItem(self.table.item(row, 0))
        if src:
            # 추가 파일: 탭으로 열고(이미 열려 있으면 그 탭으로) 줄 번호로 위치를 다시 계산
            if not self.open_path(src): return
            lines = self.get_text().split('\n')
            if ln - 1 < len(lines):
                line = lines[ln - 1]
                kw = _kw.split(', ')[0]
                off = (line if self.chk_case.isChecked() else line.lower()).find(
                    kw if self.chk_case.isChecked() else kw.lower())
                pos = sum(len(l) + 1 for l in lines[:ln - 1]) + max(off, 0)
            else:
                pos = 0
            del lines
        else:
            # 현재 파일 결과: 다른 탭으로 옮겨 갔으면 검색했던 문서 탭으로 돌아감
            if not self.activate_doc(self._main_doc): return
        self.scroll_to(pos, n)
        self.lbl_count.setText(f"<b>{row + 1}</b> / {len(self._results)}건")

    def _jump_to_result(self, item):
        self._jump_row(item.row())

    def _jump_to_selected(self):
        row = self.table.currentRow()
        if row >= 0: self._jump_row(row)
        else: QMessageBox.information(self, "선택 없음", "행을 선택해 주세요.")

# ────────────────────────────────────────────────────────────────
#  Main Window
# ────────────────────────────────────────────────────────────────
class Editor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.alt_base    = 24
        self.auto_save   = False
        self._sort_order = 'asc'
        self._building   = False
        self.snippets    = self._load_snippets()
        self.current_file = None          # 왼쪽 메인 파일 경로
        self._detail_dir  = None          # 세부 파일 폴더
        self._cur_date_key = None         # 현재 감지된 날짜 키
        self._backup_needed = False       # 마지막 백업 뒤 왼쪽 본문이 바뀌었는지
        self._cursor_track_timer = QTimer(self)
        self._cursor_track_timer.setSingleShot(True)
        self._cursor_track_timer.setInterval(300)
        self._cursor_track_timer.timeout.connect(self._detect_active_date)
        self.setWindowTitle("문서 편집기 v2 — 좌우 분리")
        self.resize(1500, 860)
        self._init_ui()
        self._init_shortcuts()
        self._init_autosave()
        self._restoring  = True           # 세션 복원이 끝날 때까지 세션 파일을 덮어쓰지 않음 (첫 빈 탭 포함)
        self._add_doc_tab(self._make_doc(), None)   # 처음엔 빈 문서 탭 하나
        QTimer.singleShot(0, self._restore_session)

    # ── 왼쪽 패널 📁 파일 트리 탭 ────────────────────────────────
    def _on_side_tab(self, i):
        if i != 1 or self._file_tree is not None: return
        from file_tree import FileTreePanel   # 처음 열 때만 불러옴
        self._file_tree = FileTreePanel(FILE_TREE, self._open_path_safe,
                                        lambda: self.current_file, SAVE_DIR)
        self.side_tabs.blockSignals(True)
        old = self.side_tabs.widget(1)
        self.side_tabs.removeTab(1)
        self.side_tabs.insertTab(1, self._file_tree, "📁 파일 트리")
        self.side_tabs.setTabToolTip(1, "주제 / 소주제 / 세부 제목으로 파일 정리. 누르면 그 파일이 탭으로 열림")
        self.side_tabs.setCurrentIndex(1)
        self.side_tabs.blockSignals(False)
        old.deleteLater()

    # ── 마지막 작업 파일 ─────────────────────────────────────────
    def _remember_file(self):
        if not self.current_file: return
        try:
            with open(LAST_FILE, 'w', encoding='utf-8') as f:
                json.dump({'path': self.current_file}, f, ensure_ascii=False)
        except Exception: pass

    # ── 탭 세션 (.session.json) ─────────────────────────────────
    def _save_session(self):
        """열린 탭(파일 경로가 있는 탭만, 탭 순서대로)과 활성 탭을 저장"""
        if self._restoring: return
        paths, active = [], None
        cur = self._active_tab
        for i in range(self.doc_tabs.count()):
            t = self._tab_at(i)
            if not t or not t['path']: continue
            if t is cur: active = len(paths)
            paths.append(os.path.abspath(t['path']))
        try:
            with open(SESSION_FILE, 'w', encoding='utf-8') as f:
                json.dump({'tabs': paths, 'active': active}, f, ensure_ascii=False)
        except Exception: pass

    def _restore_session(self):
        """시작 시 지난번 열려 있던 탭들을 다시 열고 활성 탭으로 이동.
        세션 기록이 없거나 열 수 있는 파일이 하나도 없으면 예전처럼 마지막 파일 하나만 연다."""
        try:
            with open(SESSION_FILE, encoding='utf-8') as f:
                data = json.load(f)
            paths = [p for p in data.get('tabs', []) if isinstance(p, str)]
            active = data.get('active')
        except Exception:
            paths, active = [], None
        want = paths[active] if isinstance(active, int) and 0 <= active < len(paths) else None
        opened = []
        try:
            for p in paths:
                if not os.path.exists(p): continue
                try:
                    self._open_path(p); opened.append(p)
                except Exception: pass
            if not opened:
                self._restore_last_file()
        finally:
            self._restoring = False
        if not opened:
            self._save_session(); return
        target = want if want in opened else opened[-1]
        for i in range(self.doc_tabs.count()):
            t = self._tab_at(i)
            if t['path'] and os.path.abspath(t['path']) == target:
                self.doc_tabs.setCurrentIndex(i); break
        self._save_session()
        self.statusBar().showMessage(f"지난 세션 복원: 탭 {len(opened)}개", 3000)

    def _restore_last_file(self):
        """프로그램 시작 시 마지막으로 작업하던 파일 자동 열기"""
        if self.current_file: return
        path = None
        try:
            with open(LAST_FILE, encoding='utf-8') as f:
                path = json.load(f).get('path')
        except Exception:
            pass
        if not path or not os.path.exists(path):
            # 기록이 없으면(첫 실행 등) 가장 최근에 수정된 _main.html 파일
            try:
                mains = [os.path.join(SAVE_DIR, f) for f in os.listdir(SAVE_DIR)
                         if f.endswith('_main.html') and not f.startswith('_')]
                path = max(mains, key=os.path.getmtime) if mains else None
            except Exception:
                path = None
        if not path: return
        self._open_path(path)
        self.statusBar().showMessage(f"마지막 작업 파일 열림: {os.path.basename(path)}", 3000)

    # ────────────────────────────────────────────────────────────
    #  UI 초기화
    # ────────────────────────────────────────────────────────────
    def _init_ui(self):
        self.setStyleSheet(STYLE)

        # ── 툴바 ────────────────────────────────────────────────
        tb = QToolBar(); tb.setMovable(False); self.addToolBar(tb)

        def tbtn(text, slot, tip=""):
            b = QToolButton(); b.setText(text); b.setToolTip(tip)
            b.clicked.connect(slot); tb.addWidget(b); return b

        # 패널 토글
        self.btn_toggle_side = QToolButton()
        self.btn_toggle_side.setText("◀ 사이드")
        self.btn_toggle_side.clicked.connect(self._toggle_side_panel)
        tb.addWidget(self.btn_toggle_side)
        tb.addSeparator()

        tbtn("B",  lambda: self._fmt("Bold"),      "굵게").setFont(QFont("",11,QFont.Bold))
        tbtn("I",  lambda: self._fmt("Italic"),    "기울임").setFont(QFont("",11,-1,True))
        tbtn("U",  lambda: self._fmt("Underline"), "밑줄")
        tbtn("S",  lambda: self._fmt("Strike"),    "취소선")
        tb.addSeparator()
        tbtn("≡L", lambda: self._fmt("AlignLeft"))
        tbtn("≡C", lambda: self._fmt("AlignCenter"))
        tbtn("≡R", lambda: self._fmt("AlignRight"))
        tb.addSeparator()
        tbtn("•",  lambda: self._insert_list(False), "글머리")
        tbtn("1.", lambda: self._insert_list(True),  "번호목록")
        tbtn("→",  lambda: self._indent(True),  "들여쓰기")
        tbtn("←",  lambda: self._indent(False), "내어쓰기")
        tb.addSeparator()

        self.font_combo = QComboBox()
        self.font_combo.addItems(["맑은 고딕","나눔고딕","굴림","돋움","Arial","Courier New"])
        self.font_combo.currentTextChanged.connect(self._change_font)
        tb.addWidget(self.font_combo)

        self.size_combo = QComboBox()
        self.size_combo.addItems([str(s) for s in [8,9,10,11,12,13,14,16,18,20,22,24,28,32,36,48]])
        self.size_combo.setCurrentText("12")
        self.size_combo.currentTextChanged.connect(self._change_size)
        tb.addWidget(self.size_combo)
        tb.addSeparator()

        tbtn("↩", lambda: self._cur_editor().undo())
        tbtn("↪", lambda: self._cur_editor().redo())
        tb.addSeparator()
        tbtn("📅날짜",             self._insert_date)
        tbtn("📄새파일\nCtrl+N",   self._new_file, "새 파일 만들기 (열린 파일은 그대로 두고 새 탭으로 열림)")
        tbtn("💾저장\nAlt+S",      self._save_current)
        tbtn("💾저장\nCtrl+S", self._save_current)
        tbtn("📂불러오기\nAlt+O",  self._load_files)
        tbtn("🔄백업복구",          self._restore_backup)
        tbtn("📄워드열기",          self._load_docx)
        tbtn("✂️스니펫",           self._open_snippets)
        tbtn("🔄찾아바꾸기",       self._find_replace)
        tb.addSeparator()
        tbtn("H1", lambda: self._apply_heading(1))
        tbtn("H2", lambda: self._apply_heading(2))
        tbtn("H3", lambda: self._apply_heading(3))
        tbtn("📤범위추출",             self._extract_range)
        tbtn("🔍복합검색\nCtrl+Shift+F", self._compound_search)
        tb.addSeparator()

        self.chk_auto = QCheckBox("자동저장")
        self.chk_auto.stateChanged.connect(lambda s: setattr(self,'auto_save',bool(s)))
        tb.addWidget(self.chk_auto)
        tb.addSeparator()
        tb.addWidget(QLabel("Alt기준:"))
        self.spin_alt = QSpinBox(); self.spin_alt.setRange(10,60); self.spin_alt.setValue(24)
        self.spin_alt.valueChanged.connect(lambda v: setattr(self,'alt_base',v))
        tb.addWidget(self.spin_alt)

        btn_fix_fmt = QToolButton()
        btn_fix_fmt.setText("📋 형식 정리")
        btn_fix_fmt.setToolTip("날짜 섹션 사이에 /===/ 구분자 자동 삽입")
        btn_fix_fmt.clicked.connect(self._auto_insert_separators)
        tb.addWidget(btn_fix_fmt)
        tb.addSeparator()

        hint = QLabel("  좌=주요내용  우=세부기록(날짜 자동연동) | Alt+1/2:줄 크게/작게 | Ctrl+1~7:하이라이트 | 0+MMDD↵ 날짜헤더 | F1:도움말")
        hint.setObjectName("hint"); tb.addWidget(hint)

        # ── 왼쪽 사이드바 ────────────────────────────────────────
        self.side_panel = QWidget()
        self.side_panel.setFixedWidth(240)
        self.side_panel.setStyleSheet("background:#fafafa;border-right:1px solid #e0e0e0;")
        sp_lay = QVBoxLayout(self.side_panel)
        sp_lay.setContentsMargins(6,6,6,6); sp_lay.setSpacing(8)

        cal_lbl = QLabel("📅 캘린더"); cal_lbl.setStyleSheet("font-weight:600;font-size:12px;color:#444;")
        btn_help = QPushButton("❓ 도움말"); btn_help.setFixedHeight(22)
        btn_help.setToolTip("단축키 / 사용법 모두 보기 (F1)")
        btn_help.clicked.connect(self._show_help)
        cal_row = QHBoxLayout(); cal_row.addWidget(cal_lbl); cal_row.addStretch(); cal_row.addWidget(btn_help)
        sp_lay.addLayout(cal_row)
        self.calendar = MarkCalendar()
        self.calendar.setGridVisible(False)
        self.calendar.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self.calendar.clicked.connect(self._cal_clicked)
        self.calendar.setMaximumHeight(190)
        self.calendar.setToolTip("우클릭: 그 날짜의 계산표 / 옵션 매수 양식  (주황 점 = 저장된 계산 있음)")
        self._cal_view = self.calendar.findChild(QTableView)
        if self._cal_view is not None:
            self._cal_view.viewport().installEventFilter(self)
        sp_lay.addWidget(self.calendar)

        sep1 = QFrame(); sep1.setFrameShape(QFrame.HLine); sep1.setStyleSheet("color:#e0e0e0;")
        sp_lay.addWidget(sep1)

        srch_lbl = QLabel("🔍 검색"); srch_lbl.setStyleSheet("font-weight:600;font-size:12px;color:#444;")
        sp_lay.addWidget(srch_lbl)
        srch_row = QHBoxLayout()
        self.search_inp = QLineEdit(); self.search_inp.setPlaceholderText("검색어...")
        self.search_inp.returnPressed.connect(self._search_enter)
        self.search_inp.installEventFilter(self)   # ↑/↓ 로 결과 이동
        srch_btn = QPushButton("검색"); srch_btn.clicked.connect(self._do_search); srch_btn.setFixedWidth(46)
        srch_row.addWidget(self.search_inp); srch_row.addWidget(srch_btn)
        srch_w = QWidget(); srch_w.setLayout(srch_row)
        sp_lay.addWidget(srch_w)
        self.search_count = QLabel(""); self.search_count.setObjectName("hint")
        sp_lay.addWidget(self.search_count)
        self.search_list = QListWidget(); self.search_list.itemClicked.connect(self._search_jump)
        # 목록에서 ↑/↓(또는 PgUp/PgDn/Home/End)로 선택이 바뀌어도 본문 이동 + 노란 강조
        self.search_list.currentItemChanged.connect(
            lambda cur, prev: cur is not None and self._search_jump(cur))
        self.search_list.setMaximumHeight(120)
        sp_lay.addWidget(self.search_list)

        sep2 = QFrame(); sep2.setFrameShape(QFrame.HLine); sep2.setStyleSheet("color:#e0e0e0;")
        sp_lay.addWidget(sep2)

        # 아래쪽: 📋 날짜 목록 | 📁 파일 트리 (탭). 파일 트리는 처음 누를 때 만들어짐 (file_tree 지연 import)
        self.side_tabs = QTabWidget(); self.side_tabs.setDocumentMode(True)
        self.side_tabs.setStyleSheet(
            "QTabBar::tab{padding:3px 8px;font-size:12px;font-weight:600;color:#666;}"
            "QTabBar::tab:selected{color:#1a73e8;}")
        date_page = QWidget(); dp_lay = QVBoxLayout(date_page)
        dp_lay.setContentsMargins(0,4,0,0); dp_lay.setSpacing(4)
        sort_asc  = QPushButton("오름차순"); sort_asc.setFixedHeight(24); sort_asc.clicked.connect(lambda: self._sort_tree('asc'))
        sort_desc = QPushButton("내림차순"); sort_desc.setFixedHeight(24); sort_desc.clicked.connect(lambda: self._sort_tree('desc'))
        sr = QHBoxLayout(); sr.addWidget(sort_asc); sr.addWidget(sort_desc); sr.setContentsMargins(0,0,0,0)
        srw = QWidget(); srw.setLayout(sr); dp_lay.addWidget(srw)
        self.tree = QTreeWidget(); self.tree.setHeaderHidden(True); self.tree.setAlternatingRowColors(True)
        self.tree.itemClicked.connect(self._tree_clicked)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        dp_lay.addWidget(self.tree)
        self.side_tabs.addTab(date_page, "📋 날짜 목록")
        self._file_tree = None
        self.side_tabs.addTab(QWidget(), "📁 파일 트리")
        self.side_tabs.setTabToolTip(1, "주제 / 소주제 / 세부 제목으로 파일 정리. 누르면 그 파일이 탭으로 열림")
        self.side_tabs.currentChanged.connect(self._on_side_tab)
        sp_lay.addWidget(self.side_tabs)

        # 사이드바 애니메이션
        self._side_visible = True
        self._side_anim = QPropertyAnimation(self.side_panel, b"maximumWidth")
        self._side_anim.setDuration(220)
        self._side_anim.setEasingCurve(QEasingCurve.InOutQuad)

        # ── 왼쪽 에디터 (주요내용) ────────────────────────────────
        left_container = QWidget()
        left_lay = QVBoxLayout(left_container)
        left_lay.setContentsMargins(0,0,0,0); left_lay.setSpacing(0)

        left_hdr = QWidget(); left_hdr.setStyleSheet("background:#1a73e8;")
        left_hdr.setFixedHeight(32)
        left_hdr_lay = QHBoxLayout(left_hdr)
        left_hdr_lay.setContentsMargins(10,0,10,0)
        left_title = QLabel("📋  주요 내용")
        left_title.setStyleSheet("color:#fff;font-weight:700;font-size:12px;")
        self.lbl_left_date = QLabel("")
        self.lbl_left_date.setStyleSheet("color:#a8d4f5;font-size:11px;")
        left_hdr_lay.addWidget(left_title)
        left_hdr_lay.addStretch()
        left_hdr_lay.addWidget(self.lbl_left_date)
        left_lay.addWidget(left_hdr)

        # 열린 파일 탭 (파일마다 QTextDocument 하나, 에디터 위젯은 하나를 같이 씀)
        self.doc_tabs = QTabBar()
        self.doc_tabs.setDocumentMode(True)
        self.doc_tabs.setExpanding(False)
        self.doc_tabs.setTabsClosable(True)
        self.doc_tabs.setMovable(True)
        self.doc_tabs.setElideMode(Qt.ElideRight)
        self.doc_tabs.setStyleSheet(
            "QTabBar{background:#e8eef9;}"
            "QTabBar::tab{padding:4px 10px;font-size:11px;color:#555;"
            "border:none;border-right:1px solid #d0d7e2;background:#e8eef9;}"
            "QTabBar::tab:selected{background:#fff;color:#1a73e8;font-weight:600;}")
        self.doc_tabs.currentChanged.connect(self._on_doc_tab_changed)
        self.doc_tabs.tabCloseRequested.connect(self._close_doc_tab)
        left_lay.addWidget(self.doc_tabs)
        self._active_tab = None
        self._tabs, self._tab_seq = {}, 0

        self.editor = EditorWidget(self, role='left')
        self.editor.setAcceptRichText(True)
        self.editor.cursorPositionChanged.connect(self._on_left_cursor_changed)
        self.editor.textChanged.connect(self._on_text_changed)
        left_lay.addWidget(self.editor)

        # ── 오른쪽 패널 (세부기록) ───────────────────────────────
        self.detail_panel = DetailPanel(self)

        # ── 중앙 에디터 스플리터 (좌|우) ────────────────────────
        self._editor_splitter = QSplitter(Qt.Horizontal)
        self._editor_splitter.addWidget(left_container)
        self._editor_splitter.addWidget(self.detail_panel)
        self._editor_splitter.setStretchFactor(0, 1)
        self._editor_splitter.setStretchFactor(1, 1)
        self._editor_splitter.setSizes([700, 700])
        self._editor_splitter.setHandleWidth(5)
        self._editor_splitter.setStyleSheet(
            "QSplitter::handle{background:#e0e0e0;}"
            "QSplitter::handle:hover{background:#1a73e8;}")

        # ── 최상위 레이아웃: 사이드바 | 에디터 스플리터 ──────────
        self._main_splitter = QSplitter(Qt.Horizontal)
        self._main_splitter.addWidget(self.side_panel)
        self._main_splitter.addWidget(self._editor_splitter)
        self._main_splitter.setStretchFactor(0, 0)
        self._main_splitter.setStretchFactor(1, 1)
        self._main_splitter.setHandleWidth(1)
        self._main_splitter.setStyleSheet("QSplitter::handle{background:#e0e0e0;}")
        self.setCentralWidget(self._main_splitter)

        self.statusBar().showMessage("준비됨", 2000)

    # ────────────────────────────────────────────────────────────
    #  사이드바 토글
    # ────────────────────────────────────────────────────────────
    # ────────────────────────────────────────────────────────────
    #  형식 정리 — /===/ 자동 삽입
    # ────────────────────────────────────────────────────────────
    def _auto_insert_separators(self):
        """
        날짜 헤더(/MM.DD 요일/) 직전 줄에 /===/ 가 없으면 자동 삽입.
        첫 번째 날짜 헤더 앞에는 삽입하지 않음.
        """
        text  = self.editor.toPlainText()
        lines = text.split('\n')
        new_lines = []
        first_date_seen = False

        for i, line in enumerate(lines):
            is_date = bool(parse_date_key(line))
            if is_date and first_date_seen:
                # 직전 비어있지 않은 줄이 /===/ 가 아니면 삽입
                prev_nonempty = next(
                    (l for l in reversed(new_lines) if l.strip()), "")
                if prev_nonempty.strip() != '/===/':
                    new_lines.append('/===/')
                    new_lines.append('')
            if is_date:
                first_date_seen = True
            new_lines.append(line)

        # 맨 끝에 /===/ 없으면 추가
        last_nonempty = next((l for l in reversed(new_lines) if l.strip()), "")
        if first_date_seen and last_nonempty.strip() != '/===/':
            new_lines.append('')
            new_lines.append('/===/')

        new_text = '\n'.join(new_lines)
        if new_text == text:
            self.statusBar().showMessage("이미 형식이 올바릅니다.", 2000)
            return

        # 현재 커서 위치 기억 후 텍스트 교체
        cur_pos = self.editor.textCursor().position()
        self.editor.setPlainText(new_text)
        # 커서 복원 (삽입된 만큼 오프셋이 달라질 수 있어 근사 복원)
        c = self.editor.textCursor()
        c.setPosition(min(cur_pos, len(new_text)))
        self.editor.setTextCursor(c)
        self.statusBar().showMessage("/===/ 구분자 삽입 완료 — 저장해 주세요.", 3000)

    # ────────────────────────────────────────────────────────────
    #  날짜 줄 형식 자동 변환 (더블클릭)
    # ────────────────────────────────────────────────────────────
    def _format_date_line(self, block):
        """
        형식 없는 날짜 줄을 /MM.DD 요일/ 형식으로 자동 변환.
        요일이 없으면 날짜로 계산해서 추가.
        예) '05.20 수요일 (전일 워딩)' → '/05.20 수요일/'
        """
        from datetime import date
        DAYS = ['월요일','화요일','수요일','목요일','금요일','토요일','일요일']
        line = block.text()

        m = re.search(r'(\d{1,2})\.(\d{2})(?:\s+([가-힣]+요일))?', line)
        if not m:
            return

        month = int(m.group(1))
        day   = int(m.group(2))
        # 요일: 줄에 있으면 그대로, 없으면 올해 기준 계산
        if m.group(3):
            weekday = m.group(3)
        else:
            try:
                from datetime import date as dt
                year = dt.today().year
                weekday = DAYS[dt(year, month, day).weekday()]
            except:
                weekday = None

        if weekday:
            new_header = f"/{month:02d}.{day:02d} {weekday}/"
        else:
            new_header = f"/{month:02d}.{day:02d}/"

        # 블록 전체를 새 헤더로 교체
        cursor = self.editor.textCursor()
        cursor.setPosition(block.position())
        cursor.movePosition(cursor.EndOfBlock, cursor.KeepAnchor)
        cursor.insertText(new_header)
        self.editor.setTextCursor(cursor)
        self.statusBar().showMessage(f"날짜 형식 변환: {new_header}", 2000)
        # 변환 후 날짜 감지 즉시 갱신 (더블클릭 후 바로 패널 열리도록)
        self._cur_date_key = None  # 강제 리셋
        self._detect_active_date()

    # ────────────────────────────────────────────────────────────
    #  단어 전체 검색 (Ctrl+클릭)
    # ────────────────────────────────────────────────────────────
    def _search_word_in_dates(self, word: str):
        """
        본문 + 우측 메모 파일 전체에서 word 검색,
        날짜별로 수집해 우측 패널에 결과 표시.
        results 항목: (date_key, source, [matched_lines])
          source: '본문' | '메모'
        """
        # ── 1) 본문 검색 ──────────────────────────────────────
        text  = self.editor.toPlainText()
        lines = text.split('\n')
        main_hits = {}   # {date_key: [lines]}
        cur_key   = None
        for line in lines:
            dk = parse_date_key(line)
            if dk:
                cur_key = dk
            elif line.strip() == '/===/':
                cur_key = None
            elif cur_key and word.lower() in line.lower():
                main_hits.setdefault(cur_key, []).append(line)

        # ── 2) 메모 파일 검색 ─────────────────────────────────
        memo_hits = {}   # {date_key: [lines]}
        if self._detail_dir and os.path.isdir(self._detail_dir):
            for fn in os.listdir(self._detail_dir):
                if not fn.endswith('.html'): continue
                dk = filename_to_date_key(fn)
                fp = os.path.join(self._detail_dir, fn)
                try:
                    with open(fp, 'r', encoding='utf-8') as f:
                        plain = html_to_text(f.read())   # 이미지는 디코딩하지 않음
                    matched = [l for l in plain.split('\n')
                               if word.lower() in l.lower() and l.strip()]
                    if matched:
                        memo_hits[dk] = matched
                except:
                    pass

        # ── 3) 날짜 순 정렬 후 결과 합치기 ───────────────────
        all_keys = sorted(set(list(main_hits.keys()) + list(memo_hits.keys())))
        results = []   # [(date_key, source, [lines])]
        for dk in all_keys:
            if dk in main_hits:
                results.append((dk, '본문', main_hits[dk]))
            if dk in memo_hits:
                results.append((dk, '메모', memo_hits[dk]))

        # 우측 패널 열고 결과 표시
        if not self.detail_panel.isVisible():
            self.detail_panel.show()
        self.detail_panel.show_search_results(word, results)
        total = len(all_keys)
        self.statusBar().showMessage(
            f"'{word}' 검색: {total}개 날짜 / 본문 {len(main_hits)}건 + 메모 {len(memo_hits)}건", 4000)

    def _open_detail_panel(self):
        """패널을 무조건 열고 현재 날짜 로드 (형식 변환 후 호출)"""
        if self._detail_dir and self._cur_date_key:
            self.detail_panel._cur_key = None  # 강제 리셋
            self.detail_panel.switch_to(self._cur_date_key, self._detail_dir)
        if not self.detail_panel.isVisible():
            self.detail_panel.show()
        self.statusBar().showMessage(f"{self._cur_date_key} 세부 기록 열림", 2000)

    def _toggle_detail_panel(self):
        """날짜 헤더 클릭 시 우측 패널 보이기/감추기"""
        if self.detail_panel.isVisible():
            # 검색 결과 표시 중이면 → 토글 대신 현재 날짜로 복귀
            if self.detail_panel.current_key() is None and self._cur_date_key:
                if self._detail_dir:
                    self.detail_panel._cur_key = None  # 강제 리셋 후 로드
                    self.detail_panel.switch_to(self._cur_date_key, self._detail_dir)
                self.statusBar().showMessage(f"{self._cur_date_key} 세부 기록으로 복귀", 2000)
                return
            self.detail_panel.hide()
            self.statusBar().showMessage("세부 기록 패널 숨김 (날짜 헤더 클릭으로 다시 열기)", 2000)
        else:
            self.detail_panel.show()
            # 열릴 때 현재 날짜 내용 즉시 로드
            if self._detail_dir and self._cur_date_key:
                self.detail_panel._cur_key = None  # 강제 리셋
                self.detail_panel.switch_to(self._cur_date_key, self._detail_dir)
            self.statusBar().showMessage("세부 기록 패널 열림", 2000)

    def _toggle_side_panel(self):
        self._side_anim.stop()
        try: self._side_anim.finished.disconnect()
        except: pass
        if self._side_visible:
            self._side_anim.setStartValue(self.side_panel.width())
            self._side_anim.setEndValue(0)
            self._side_anim.finished.connect(lambda: self.side_panel.hide())
            self.btn_toggle_side.setText("▶ 사이드")
        else:
            self.side_panel.show()
            self.side_panel.setMaximumWidth(0)
            self._side_anim.setStartValue(0)
            self._side_anim.setEndValue(240)
            self.btn_toggle_side.setText("◀ 사이드")
        self._side_visible = not self._side_visible
        self._side_anim.start()

    # ────────────────────────────────────────────────────────────
    #  날짜 자동 감지 → 오른쪽 패널 연동
    # ────────────────────────────────────────────────────────────
    def _on_left_cursor_changed(self):
        """왼쪽 에디터 커서 이동 시 → 디바운스 후 날짜 감지"""
        fmt = self.editor.textCursor().charFormat()
        sz = fmt.fontPointSize()
        if sz > 0:
            self.size_combo.blockSignals(True)
            self.size_combo.setCurrentText(str(int(sz)))
            self.size_combo.blockSignals(False)
        self._cursor_track_timer.start()

    def _detect_active_date(self):
        """커서 위치 기준으로 현재 활성 날짜 섹션 감지"""
        # 커서 줄에서 위로 올라가며 가장 가까운 날짜 헤더 / 구분자를 찾음.
        # (예전엔 커서가 움직일 때마다 toPlainText()로 문서 전체를 복사 + split 했음)
        cursor = self.editor.textCursor()
        block  = cursor.block()
        # 한 블록 안의 줄바꿈(Shift+Enter, U+2028)도 줄로 취급 — 커서 줄까지만
        lines  = block.text().split('\u2028')
        upto, n = cursor.positionInBlock(), 0
        for i, line in enumerate(lines):
            if n > upto:
                lines = lines[:i]; break
            n += len(line) + 1
        active_key = None
        while True:
            for line in reversed(lines):
                m = parse_date_key(line)
                if m:
                    active_key = m; break
                if line.strip() == '/===/':
                    break
            else:
                block = block.previous()
                if block.isValid():
                    lines = block.text().split('\u2028'); continue
            break

        if not active_key and not self._doc_has_dates():
            # 날짜 구분이 없는 문서: 번호 소제목(1. 2. 3.)을 섹션으로, 소제목 위쪽은 '문서 메모'
            active_key = self._heading_key_at_cursor()

        if active_key and active_key != self._cur_date_key:
            self._cur_date_key = active_key
            self.lbl_left_date.setText(f"현재: {active_key}")
            # 패널이 열려있을 때만 해당 날짜 내용으로 자동 갱신
            if self._detail_dir and self.detail_panel.isVisible():
                self.detail_panel.switch_to(active_key, self._detail_dir)
        elif not active_key:
            self.lbl_left_date.setText("")

    def _doc_has_dates(self):
        """왼쪽 문서에 /MM.DD 요일/ 헤더가 하나라도 있는지 (문서가 안 바뀌었으면 이전 결과 재사용)"""
        doc = self.editor.document()
        sig = (id(doc), doc.revision())
        if getattr(self, '_has_dates_sig', None) != sig:
            self._has_dates_sig = sig
            self._has_dates = not doc.find(QRegularExpression(DATE_PATTERN.pattern)).isNull()
        return self._has_dates

    def _heading_key_at_cursor(self):
        """커서 줄에서 위로 올라가며 가장 가까운 번호 소제목 → 키. 없으면 NO_HEADING_KEY"""
        cursor = self.editor.textCursor()
        block  = cursor.block()
        lines  = block.text().split('\u2028')
        upto, n = cursor.positionInBlock(), 0
        for i, line in enumerate(lines):
            if n > upto:
                lines = lines[:i]; break
            n += len(line) + 1
        while True:
            for line in reversed(lines):
                k = parse_heading_key(line)
                if k:
                    return k
            block = block.previous()
            if not block.isValid():
                return NO_HEADING_KEY
            lines = block.text().split('\u2028')

    # ────────────────────────────────────────────────────────────
    #  현재 에디터 반환 (포커스 기준)
    # ────────────────────────────────────────────────────────────
    def _cur_editor(self):
        """포커스된 에디터 반환 (왼쪽 or 오른쪽)"""
        if self.detail_panel.editor.hasFocus():
            return self.detail_panel.editor
        return self.editor

    # ────────────────────────────────────────────────────────────
    #  Snippets
    # ────────────────────────────────────────────────────────────
    def _load_snippets(self):
        if os.path.exists(SNIPPET_FILE):
            try:
                with open(SNIPPET_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except: pass
        return []

    def _save_snippets(self):
        with open(SNIPPET_FILE, 'w', encoding='utf-8') as f:
            json.dump(self.snippets, f, ensure_ascii=False, indent=2)

    # ────────────────────────────────────────────────────────────
    #  Enter handler
    # ────────────────────────────────────────────────────────────
    def _handle_enter(self, ed: EditorWidget):
        c = ed.textCursor()
        before = c.block().text()[:c.positionInBlock()]

        # 00+HHMM → HH:MM
        m = re.search(r'00\+(\d{2})(\d{2})$', before)
        if m:
            self._replace_trigger(ed, c, 7, m.group(1)+':'+m.group(2)); return True

        # 0+MMDD → 날짜 헤더 블록
        m = re.search(r'0\+(\d{2})(\d{2})$', before)
        if m:
            mo, dy = m.group(1), m.group(2)
            try:
                d = date(date.today().year, int(mo), int(dy))
                dow = d.isoweekday() % 7
                header = f'/{mo}.{dy} {DAYS[dow]}요일/'
                start = c.position()-6
                c.setPosition(start, QTextCursor.MoveAnchor)
                c.setPosition(start+6, QTextCursor.KeepAnchor)
                hfmt = QTextCharFormat(); hfmt.setFontPointSize(self.alt_base); hfmt.setFontWeight(QFont.Bold)
                nfmt = QTextCharFormat(); nfmt.setFontPointSize(12); nfmt.setFontWeight(QFont.Normal)
                c.insertText(header, hfmt)
                c.insertText('\n\n\n', nfmt)
                body_pos = c.position()
                c.insertText('\n\n/===/', nfmt)
                c.insertText('\n', nfmt)
                c.setPosition(body_pos)
                ed.setTextCursor(c); return True
            except: pass

        # MMDD → 날짜 헤더 (간단)
        m = re.search(r'(\d{4})$', before)
        if m:
            raw = m.group(1); mo2, dy2 = raw[:2], raw[2:]
            try:
                d2 = date(date.today().year, int(mo2), int(dy2))
                dow2 = d2.isoweekday() % 7
                header2 = f'/{mo2}.{dy2} {DAYS[dow2]}요일/'
                nfmt = QTextCharFormat(); nfmt.setFontPointSize(12)
                start2 = c.position()-4
                c.setPosition(start2, QTextCursor.MoveAnchor)
                c.setPosition(start2+4, QTextCursor.KeepAnchor)
                c.insertText(header2+'\n\n\n\n\n/===/', nfmt)
                c.insertText('\n', nfmt)
                ed.setTextCursor(c); return True
            except: pass

        # Snippet
        for s in self.snippets:
            trig = s['trigger']
            if before.endswith(trig):
                start = c.position()-len(trig)
                c.setPosition(start, QTextCursor.MoveAnchor)
                c.setPosition(start+len(trig), QTextCursor.KeepAnchor)
                c.insertText(s['text'])
                ed.setTextCursor(c); return True

        return False

    def _replace_trigger(self, ed, c, length, replacement):
        start = c.position()-length
        c.setPosition(start, QTextCursor.MoveAnchor)
        c.setPosition(start+length, QTextCursor.KeepAnchor)
        c.insertText(replacement)
        ed.setTextCursor(c)

    # ────────────────────────────────────────────────────────────
    #  서식
    # ────────────────────────────────────────────────────────────
    def _fmt(self, cmd):
        c = self._cur_editor().textCursor()
        fmt = c.charFormat()
        if cmd == "Bold":
            fmt.setFontWeight(QFont.Normal if fmt.fontWeight()==QFont.Bold else QFont.Bold)
        elif cmd == "Italic":    fmt.setFontItalic(not fmt.fontItalic())
        elif cmd == "Underline": fmt.setFontUnderline(not fmt.fontUnderline())
        elif cmd == "Strike":    fmt.setFontStrikeOut(not fmt.fontStrikeOut())
        elif cmd in ("AlignLeft","AlignCenter","AlignRight"):
            align = {"AlignLeft":Qt.AlignLeft,"AlignCenter":Qt.AlignCenter,"AlignRight":Qt.AlignRight}[cmd]
            bf = c.blockFormat(); bf.setAlignment(align); c.setBlockFormat(bf)
            self._cur_editor().setTextCursor(c); return
        c.mergeCharFormat(fmt); self._cur_editor().setTextCursor(c)

    def _change_font(self, name):
        c = self._cur_editor().textCursor(); fmt = c.charFormat()
        fmt.setFontFamily(name); c.mergeCharFormat(fmt)

    def _change_size(self, val):
        try:
            c = self._cur_editor().textCursor(); fmt = c.charFormat()
            fmt.setFontPointSize(float(val)); c.mergeCharFormat(fmt)
        except: pass

    def _insert_list(self, ordered):
        c = self._cur_editor().textCursor()
        lf = QTextListFormat()
        lf.setStyle(QTextListFormat.ListDecimal if ordered else QTextListFormat.ListDisc)
        c.insertList(lf)

    def _indent(self, increase):
        c = self._cur_editor().textCursor()
        bf = c.blockFormat()
        margin = bf.leftMargin()+(20 if increase else -20)
        bf.setLeftMargin(max(0, margin)); c.setBlockFormat(bf)

    def _apply_highlight(self, idx):
        color = QColor(HL_COLORS[idx])
        c = self._cur_editor().textCursor()
        c.select(QTextCursor.BlockUnderCursor)
        bf = QTextBlockFormat()
        cur_bg = c.blockFormat().background().color()
        bf.setBackground(QColor(Qt.transparent) if cur_bg == color else color)
        c.setBlockFormat(bf)

    def _apply_heading(self, level):
        sizes = {1:24, 2:20, 3:16}
        ed = self._cur_editor(); doc = ed.document()
        b = doc.findBlock(ed.textCursor().position())
        c = QTextCursor(doc); c.setPosition(b.position())
        c.setPosition(b.position() + b.length() - 1, QTextCursor.KeepAnchor)
        c.beginEditBlock()
        it = b.begin()
        while not it.atEnd():                 # 상대 크기(xx-large)가 있으면 pt가 무시되므로 지움
            frag = it.fragment()
            f = QTextCharFormat(frag.charFormat()); f.clearProperty(QTextFormat.FontSizeAdjustment)
            fc = QTextCursor(doc); fc.setPosition(frag.position())
            fc.setPosition(frag.position() + frag.length(), QTextCursor.KeepAnchor); fc.setCharFormat(f)
            it += 1
        fmt = QTextCharFormat()
        fmt.setFontPointSize(float(sizes[level])); fmt.setFontWeight(QFont.Bold)
        c.mergeCharFormat(fmt)
        c.endEditBlock()

    def _emphasize(self, delta):
        """Ctrl+Alt+1 / Ctrl+Alt+2: 줄 전체 2pt 키우기(+굵게) / 줄이기"""
        if not isinstance(QApplication.focusWidget(), QTextEdit): return
        self._resize_selection(delta, True)
        if delta > 0:
            ed = self._cur_editor(); doc = ed.document(); c0 = ed.textCursor()
            b1, b2 = doc.findBlock(c0.selectionStart()), doc.findBlock(c0.selectionEnd())
            c = QTextCursor(doc); c.setPosition(b1.position())
            c.setPosition(b2.position() + b2.length() - 1, QTextCursor.KeepAnchor)
            fmt = QTextCharFormat(); fmt.setFontWeight(QFont.Bold); c.mergeCharFormat(fmt)

    @staticmethod
    def _actual_pt(fmt, default):
        """
        글자의 실제 크기(pt). 저장된 HTML에는 크기가 세 가지 방식으로 들어 있음:
        pt 값 / px 값(font-size:14px) / 상대 크기(font-size:xx-large = 제목).
        fontPointSize()만 보면 px·상대 크기는 0으로 나와서 크기 조절이 안 먹었음.
        """
        if fmt.fontPointSize() > 0:
            return fmt.fontPointSize()
        f = fmt.font()
        if f.pointSizeF() > 0:
            return f.pointSizeF()
        if f.pixelSize() > 0:
            return f.pixelSize() * 0.75          # px → pt (96dpi 기준)
        return default

    def _resize_selection(self, delta, whole_line=False):
        """
        Ctrl+] / Ctrl+[ : 선택한 글자만 1pt 키우기/줄이기
        Alt+1 / Alt+2   : 커서가 있는 줄 전체(여러 줄 선택 시 그 줄들) 1pt 키우기/줄이기
        글자마다 크기가 달라도 비율을 유지하며 같이 커지고 작아짐
        """
        if not isinstance(QApplication.focusWidget(), QTextEdit): return
        ed = self._cur_editor()
        c = ed.textCursor()
        df = ed.document().defaultFont()
        default = df.pointSizeF() if df.pointSizeF() > 0 else (df.pixelSize() * 0.75 if df.pixelSize() > 0 else 12.0)
        if whole_line:
            doc = ed.document()
            b1, b2 = doc.findBlock(c.selectionStart()), doc.findBlock(c.selectionEnd())
            c = QTextCursor(doc)
            c.setPosition(b1.position())
            c.setPosition(b2.position() + b2.length() - 1, QTextCursor.KeepAnchor)
            if not c.hasSelection():
                # 빈 줄: 앞으로 입력할 글자 크기만 변경
                cur = self._actual_pt(ed.currentCharFormat(), default)
                fmt = QTextCharFormat(ed.currentCharFormat())
                fmt.clearProperty(QTextFormat.FontSizeAdjustment)
                fmt.setFontPointSize(max(6.0, cur+delta))
                ed.setCurrentCharFormat(fmt)
                return
        if not c.hasSelection():
            # 선택이 없으면 앞으로 입력할 글자 크기만 변경
            cur = self._actual_pt(ed.currentCharFormat(), default)
            fmt = QTextCharFormat(ed.currentCharFormat())
            fmt.clearProperty(QTextFormat.FontSizeAdjustment)
            fmt.setFontPointSize(max(6.0, cur+delta))
            ed.setCurrentCharFormat(fmt)
            return
        start, end = c.selectionStart(), c.selectionEnd()
        c.beginEditBlock()
        block = ed.document().findBlock(start)
        while block.isValid() and block.position() < end:
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                fs = max(frag.position(), start)
                fe = min(frag.position()+frag.length(), end)
                if fs < fe:
                    cur = self._actual_pt(frag.charFormat(), default)
                    fc = QTextCursor(ed.document())
                    fc.setPosition(fs); fc.setPosition(fe, QTextCursor.KeepAnchor)
                    # 기존 서식을 복사해서 크기만 바꿈. 제목의 상대 크기(xx-large)는
                    # 지워야 pt 크기가 적용됨 (남아 있으면 pt를 무시함)
                    fmt = QTextCharFormat(frag.charFormat())
                    fmt.clearProperty(QTextFormat.FontSizeAdjustment)
                    fmt.setFontPointSize(max(6.0, cur+delta))
                    fc.setCharFormat(fmt)
                it += 1
            block = block.next()
        c.endEditBlock()

    # ────────────────────────────────────────────────────────────
    #  도움말 (캘린더 위 ❓ 버튼 / F1)
    # ────────────────────────────────────────────────────────────
    HELP_ITEMS = [
        ("글자 크기", [
            ("Alt+1", "커서가 있는 줄 전체 1pt 키우기 (누를 때마다, 여러 줄 선택 시 그 줄들)"),
            ("Alt+2", "커서가 있는 줄 전체 1pt 줄이기"),
            ("Ctrl+]", "선택한 글자만 1pt 키우기"),
            ("Ctrl+[", "선택한 글자만 1pt 줄이기"),
            ("Ctrl+Alt+1", "줄 전체 2pt 키우기 + 굵게 (강조)"),
            ("Ctrl+Alt+2", "줄 전체 2pt 줄이기"),
        ]),
        ("서식", [
            ("Ctrl+1 ~ Ctrl+7", "하이라이트 색 적용 (1~7번 색)"),
            ("툴바 B / I / U / S", "굵게 / 기울임 / 밑줄 / 취소선"),
            ("툴바 H1 / H2 / H3", "제목 크기 (24 / 20 / 16pt, 굵게)"),
        ]),
        ("편집 기본", [
            ("Ctrl+Z / Ctrl+Y", "실행 취소 / 다시 실행 (툴바 ↩ ↪)"),
            ("Ctrl+X / Ctrl+C / Ctrl+V", "잘라내기 / 복사 / 붙여넣기 (이미지 붙여넣기 가능)"),
            ("Ctrl+A", "전체 선택"),
            ("트리거 입력 후 ↵", "스니펫 펼치기 (툴바 ✂️스니펫에서 등록)"),
        ]),
        ("날짜 / 시간 입력 (왼쪽 본문)", [
            ("0+MMDD ↵", "날짜 헤더 블록 생성 (예: 0+1203 ↵)"),
            ("MMDD ↵", "간단 날짜 헤더 생성 (예: 1203 ↵)"),
            ("00+HHMM ↵", "시간 입력 (예: 00+0930 ↵ → 09:30)"),
            ("Ctrl+D", "오늘 날짜 헤더 /MM.DD 요일/ 삽입"),
            ("Ctrl+I", "/  / 삽입 후 커서를 가운데로"),
            ("날짜 숫자 더블클릭", "12.03 같은 날짜를 /12.03 요일/ 형식으로 바꾸고 메모 열기"),
        ]),
        ("이동 / 검색", [
            ("Ctrl+↑ / Ctrl+↓", "이전 / 다음 날짜로 이동"),
            ("Ctrl+F", "검색창으로 이동 (왼쪽 본문)"),
            ("검색창 ↵", "검색 후 첫 결과로 이동, 한 번 더 ↵ → 다음 결과"),
            ("Alt+↓ / Alt+↑", "검색 결과 다음 / 이전으로 이동"),
            ("Ctrl+Shift+F", "복합 검색 (예전 키 Ctrl+Alt+F도 계속 동작)"),
            ("Ctrl+클릭", "클릭한 단어를 모든 날짜(본문 + 메모)에서 검색"),
            ("캘린더 날짜 클릭", "본문의 해당 날짜로 이동"),
            ("<파일명> 클릭", "해당 파일 열기"),
        ]),
        ("날짜 섹션 접기 (왼쪽 본문)", [
            ("▼ / ▶ 클릭", "날짜 헤더 왼쪽 화살표: 그 날짜 내용 접기 / 펴기"),
            ("본문 우클릭", "이 날짜 접기·펼치기 / 모든 날짜 접기 / 모두 펼치기"),
            ("자동 펼침", "검색·이동으로 접힌 곳에 가면 자동으로 펼쳐짐 (파일에는 저장 안 됨)"),
        ]),
        ("메모 패널 (오른쪽)", [
            ("날짜 헤더 더블클릭", "오른쪽 날짜별 메모 열기 / 닫기"),
        ]),
        ("날짜별 계산표 (우클릭)", [
            ("날짜 우클릭", "캘린더 / 날짜 목록 / 본문 날짜 섹션 어디서나 / 오른쪽 메모에서"),
            ("📊 계산표", "오른쪽 메모 아래에 엑셀 표 표시 (입력할 때마다 자동 저장)"),
            ("📈 옵션 매수 양식", "콜·풋 매수, 콜·풋 스프레드 양식. 노란 칸 입력 → 목표 매도 / 예상 손익 / 수수료 자동"),
            ("✕ 계산표 닫기", "열려 있는 날짜에서 다시 우클릭 (표 위 ✕ 닫기 버튼도 가능)"),
            ("🌐 English / 한글", "계산표 위 버튼: 양식 라벨을 영어 ↔ 한글로 전환"),
            ("📉 차트 추가", "가격 차트 / 그릭스 메뉴 (준비 중)"),
            ("주황 점 / 📊", "계산표가 저장된 날짜 (캘린더 / 날짜 목록)"),
        ]),
        ("계산표 안에서", [
            ("=로 시작", "수식 (예: =A1+B1*2, ^ 거듭제곱, 5% 퍼센트)"),
            ("↵", "입력 후 아래 칸으로 이동 (엑셀처럼)"),
            ("Delete / Ctrl+C", "선택 셀 지우기 / 값 복사 (엑셀·구글 시트에 붙여넣기 가능)"),
            ("Ctrl+X / Ctrl+V", "잘라내기 / 붙여넣기 (수식은 엑셀처럼 참조가 옮겨짐, 한 칸 → 여러 칸 채우기)"),
            ("우클릭", "복사 · 잘라내기 · 붙여넣기 · 지우기 메뉴"),
            ("=SUM(A1:A10)", "합계 · AVERAGE · MIN · MAX · COUNT · ROUND · ABS"),
            ("=PMT(5%/12,36,-10000)", "재무: PV · FV · PMT · NPER · NPV · IRR"),
            ("=OPTFEE(B2,B3,B5,B8)", "옵션 수수료 (브로커, 상품, 프리미엄, 수량)"),
            ("경고 줄 (자동)", "🔴 수수료 비중 10% 초과 · 🟠 최소 $1.00 / SPY 조기 배정 · 🟡 프리미엄 $0.05 미만"),
        ]),
        ("📁 파일 트리 (왼쪽 패널 아래 탭)", [
            ("➕ 주제 추가", "맨 위 단계에 주제 추가"),
            ("항목 우클릭", "하위 항목 추가 · 이름 변경 · 파일 연결 · 지금 보고 있는 파일 연결 · 위/아래 · 삭제"),
            ("파일 있는 항목 클릭", "그 파일을 새 탭으로 열기 (이미 열려 있으면 그 탭으로). 원래 파일은 위 탭을 눌러 돌아감"),
            ("파일 없는 항목 클릭", "펼치기 / 접기 (프로그램 시작 시에는 모두 접힘)"),
            ("끌어서 놓기", "항목 순서 · 위치 바꾸기 (다른 항목 위에 놓으면 그 하위로)"),
            ("빨간 글씨", "연결된 파일이 없어짐 → 우클릭 → 파일 연결로 다시 지정"),
        ]),
        ("파일", [
            ("Ctrl+S / Alt+S", "저장"),
            ("Ctrl+N / Alt+N", "새 파일 만들기 (data/이름_main.html, 열린 파일은 닫지 않고 새 탭으로)"),
            ("Alt+O", "파일 열기 (새 탭으로, 이미 열려 있으면 그 탭으로 이동)"),
            ("탭 ✕", "파일 탭 닫기 (바뀐 내용이 있으면 저장할지 물어봄)"),
            ("프로그램 시작", "마지막으로 작업하던 파일이 자동으로 열림"),
            ("F1 / ❓ 도움말", "이 도움말"),
        ]),
    ]

    def _show_help(self):
        rows = []
        for sec, items in self.HELP_ITEMS:
            rows.append(f'<tr><td colspan="2" style="padding:10px 0 4px 0;font-weight:700;'
                        f'color:#1a73e8;font-size:13px;">{sec}</td></tr>')
            for k, d in items:
                k = k.replace('<','&lt;').replace('>','&gt;')
                d = d.replace('<','&lt;').replace('>','&gt;')
                rows.append(f'<tr><td style="padding:2px 16px 2px 8px;font-family:Consolas,monospace;'
                            f'white-space:nowrap;"><b>{k}</b></td><td style="padding:2px 0;">{d}</td></tr>')
        dlg = QDialog(self); dlg.setWindowTitle("❓ 단축키 / 사용법"); dlg.resize(620, 640)
        lay = QVBoxLayout(dlg)
        view = QTextBrowser(); view.setHtml(f'<table cellspacing="0">{"".join(rows)}</table>')
        btn = QPushButton("닫기"); btn.clicked.connect(dlg.accept)
        lay.addWidget(view); lay.addWidget(btn)
        dlg.exec_()
        dlg.deleteLater()   # 부모(self)가 있어 닫아도 남아 있음 → F1 누를 때마다 쌓이던 것 정리

    # ────────────────────────────────────────────────────────────
    #  날짜 삽입
    # ────────────────────────────────────────────────────────────
    def _insert_date(self):
        now = datetime.now()
        dow = now.isoweekday() % 7
        header = f'/{now.strftime("%m")}.{now.strftime("%d")} {DAYS[dow]}요일/'
        c = self.editor.textCursor()
        hfmt = QTextCharFormat(); hfmt.setFontPointSize(self.alt_base); hfmt.setFontWeight(QFont.Bold)
        nfmt = QTextCharFormat(); nfmt.setFontPointSize(12); nfmt.setFontWeight(QFont.Normal)
        c.insertText('\n', nfmt)
        c.insertText(header, hfmt)
        c.insertText('\n', nfmt)
        body_pos = c.position()
        c.insertText('\n\n\n\n/===/', nfmt)
        c.insertText('\n', nfmt)
        c.setPosition(body_pos)
        self.editor.setTextCursor(c)

    # ────────────────────────────────────────────────────────────
    #  저장 / 불러오기
    # ────────────────────────────────────────────────────────────
    def _make_detail_dir(self, main_path: str) -> str:
        """main_path 기반으로 _detail 디렉토리 경로 반환 (생성 포함)"""
        base = os.path.splitext(os.path.basename(main_path))[0]
        d = os.path.join(SAVE_DIR, f"{base}_detail")
        os.makedirs(d, exist_ok=True)
        return d

    def _next_filename(self):
        files = [f for f in os.listdir(SAVE_DIR) if re.match(r'^\d+_main\.html$', f)]
        nums  = {int(re.match(r'^(\d+)', f).group(1)) for f in files}
        # 기존 번호 방식도 포함
        files2 = [f for f in os.listdir(SAVE_DIR) if re.match(r'^\d+\.html$', f)]
        nums  |= {int(re.match(r'^(\d+)', f).group(1)) for f in files2}
        n = 1
        while n in nums: n += 1
        return os.path.join(SAVE_DIR, f'{n:03d}_main.html')

    def _write_main(self, path):
        """왼쪽 에디터 → 파일 저장, detail_dir 갱신"""
        with open(path, 'w', encoding='utf-8') as f:
            f.write(self.editor.toHtml())
        self.current_file = path
        self._detail_dir  = self._make_detail_dir(path)
        self.editor.document().setModified(False)
        tab = self._active_tab
        if tab is not None:
            tab['path'] = path; tab['name'] = None
            self._refresh_tab_label(tab)
        self._remember_file()
        self._save_session()
        self.setWindowTitle(f"문서 편집기 v2 — {os.path.basename(path)}")
        self.statusBar().showMessage(f"저장됨: {os.path.basename(path)}", 3000)

    def _save_current(self):
        if self.current_file and os.path.exists(self.current_file):
            self._write_main(self.current_file)
            # 오른쪽 현재 세부도 저장
            self.detail_panel.save_current(silent=True)
        else:
            self._save_new()

    def _save_new(self):
        if self.current_file:
            default_name = os.path.splitext(os.path.basename(self.current_file))[0]
            default_name = default_name.replace('_main','')
        else:
            default_name = os.path.splitext(os.path.basename(self._next_filename()))[0]
            default_name = default_name.replace('_main','')
        name, ok = QInputDialog.getText(self, "새로 저장", "파일 이름 (확장자 제외):", text=default_name)
        if not ok or not name.strip(): return
        name = re.sub(r'[\\/:*?"<>|]', '_', name.strip())
        main_name = name + '_main.html'
        path = os.path.join(SAVE_DIR, main_name)
        if os.path.exists(path):
            ans = QMessageBox.question(self, "덮어쓰기 확인", f"'{main_name}' 이 이미 있습니다.\n덮어쓰시겠습니까?",
                                       QMessageBox.Yes | QMessageBox.No)
            if ans != QMessageBox.Yes: return
        self._write_main(path)
        self.detail_panel.save_current(silent=True)

    def _load_files(self):
        # _main.html 파일 목록
        files = sorted(
            [f for f in os.listdir(SAVE_DIR)
             if (f.endswith('_main.html') or re.match(r'^\d+\.html$', f))
             and not f.startswith('_') and not f.endswith('_detail')],
            key=lambda x: (0, int(re.match(r'^(\d+)', x).group(1))) if re.match(r'^\d+', x) else (1, x))
        if not files:
            QMessageBox.information(self, "불러오기", f"{SAVE_DIR} 에 저장된 파일이 없습니다."); return
        chosen, ok = QInputDialog.getItem(self, "불러오기", "파일 선택:", files, 0, False)
        if not ok: return
        self._open_path(os.path.join(SAVE_DIR, chosen))
        self.statusBar().showMessage(f"불러옴: {chosen}", 3000)

    def _load_docx(self):
        path, _ = QFileDialog.getOpenFileName(self, "워드 파일 열기", os.path.expanduser("~"), "Word 파일 (*.docx)")
        if not path: return
        try:
            import mammoth
            with open(path, 'rb') as f:
                result = mammoth.convert_to_html(f)
            self._open_html_tab(result.value, None, os.path.basename(path))
        except Exception as e:
            QMessageBox.critical(self, "오류", f"워드 변환 실패:\n{e}")

    def _open_file_tag(self, filename):
        candidates = [filename]
        if not filename.lower().endswith('.html'):
            candidates.append(filename+'_main.html')
            candidates.append(filename+'.html')
        found = None
        for name in candidates:
            p = os.path.join(SAVE_DIR, name)
            if os.path.exists(p): found = p; break
        if not found:
            fl = filename.lower()
            for fn in os.listdir(SAVE_DIR):
                if fn.startswith('_'): continue
                if fl in fn.lower(): found = os.path.join(SAVE_DIR, fn); break
        if not found:
            self.statusBar().showMessage(f"파일 없음: {filename}", 3000); return
        self._open_path(found)

    # ────────────────────────────────────────────────────────────
    #  새 파일 / 파일 탭 (기존에 열린 파일은 닫지 않고 탭으로 추가)
    # ────────────────────────────────────────────────────────────
    def _new_file(self):
        default = os.path.basename(self._next_filename())[:-len('_main.html')]
        name, ok = QInputDialog.getText(self, "새 파일", "새 파일 이름 (확장자 제외):", text=default)
        if not ok or not name.strip(): return
        name = re.sub(r'[\\/:*?"<>|]', '_', name.strip())
        if name.endswith('_main'): name = name[:-len('_main')]
        main_name = name + '_main.html'
        path = os.path.join(SAVE_DIR, main_name)
        if os.path.exists(path):
            ans = QMessageBox.question(self, "새 파일", f"'{main_name}' 이 이미 있습니다.\n그 파일을 탭으로 열까요?",
                                       QMessageBox.Yes | QMessageBox.No)
            if ans == QMessageBox.Yes: self._open_path(path)
            return
        try:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(self._make_doc().toHtml())
        except Exception as ex:
            QMessageBox.critical(self, "새 파일", f"파일을 만들 수 없습니다:\n{ex}"); return
        self._open_path(path)
        self.editor.setFocus()
        self.statusBar().showMessage(f"새 파일: {main_name}", 3000)

    def _make_doc(self, html=None):
        doc = QTextDocument(self)
        doc.setDefaultFont(QFont("맑은 고딕", 12))
        DateHighlighter(doc)
        if html is not None: doc.setHtml(html)
        doc.setModified(False)
        return doc

    def _tab_label(self, tab):
        name = tab['name'] or (os.path.basename(tab['path']) if tab['path'] else "새 문서")
        if name.endswith('_main.html'): name = name[:-len('_main.html')]
        return ("● " if tab['doc'].isModified() else "") + name

    def _tab_at(self, i):
        return self._tabs.get(self.doc_tabs.tabData(i)) if i >= 0 else None

    def _tab_index(self, tab):
        for i in range(self.doc_tabs.count()):
            if self._tab_at(i) is tab: return i
        return -1

    def _refresh_tab_label(self, tab):
        i = self._tab_index(tab)
        if i >= 0:
            self.doc_tabs.setTabText(i, self._tab_label(tab))
            self.doc_tabs.setTabToolTip(i, tab['path'] or tab['name'] or "저장 안 된 새 문서")

    def _add_doc_tab(self, doc, path, name=None):
        tab = {'doc': doc, 'path': path, 'name': name, 'pos': 0, 'scroll': 0}
        doc.modificationChanged.connect(lambda _m, t=tab: self._refresh_tab_label(t))
        i = self.doc_tabs.addTab(self._tab_label(tab))
        self._tab_seq += 1
        self._tabs[self._tab_seq] = tab   # tabData 에 dict 를 넣으면 꺼낼 때 사본이 나와서 번호만 넣음
        self.doc_tabs.setTabData(i, self._tab_seq)
        self._refresh_tab_label(tab)
        if self.doc_tabs.currentIndex() == i: self._on_doc_tab_changed(i)   # 첫 탭은 currentChanged 가 먼저 옴
        else: self.doc_tabs.setCurrentIndex(i)
        return tab

    def _open_html_tab(self, html, path, name=None):
        """현재 탭이 손대지 않은 빈 새 문서면 그 탭에, 아니면 새 탭에 연다 (열린 파일은 그대로)"""
        cur = self._active_tab
        if cur is not None and cur['path'] is None and cur['name'] is None \
                and not cur['doc'].isModified() and cur['doc'].isEmpty():
            cur['doc'].setHtml(html); cur['doc'].setModified(False)
            cur['path'], cur['name'] = path, name
            self._refresh_tab_label(cur)
            self._active_tab = None
            self._on_doc_tab_changed(self.doc_tabs.currentIndex())
        else:
            self._add_doc_tab(self._make_doc(html), path, name)

    def _open_path(self, path):
        """파일을 탭으로 열기. 이미 열려 있으면 그 탭으로 이동만."""
        ap = os.path.abspath(path)
        for i in range(self.doc_tabs.count()):
            t = self._tab_at(i)
            if t['path'] and os.path.abspath(t['path']) == ap:
                self.doc_tabs.setCurrentIndex(i); return
        with open(path, 'r', encoding='utf-8') as f:
            raw = f.read()
        self._open_html_tab(raw, path)

    def _on_doc_tab_changed(self, i):
        tab = self._tab_at(i)
        if tab is None or tab is self._active_tab: return
        prev = self._active_tab
        if prev is not None and self.editor.document() is prev['doc']:
            prev['pos'] = self.editor.textCursor().position()
            prev['scroll'] = self.editor.verticalScrollBar().value()
        self._active_tab = tab
        self.detail_panel.reset()
        self.editor.setDocument(tab['doc'])
        c = self.editor.textCursor()
        c.setPosition(min(tab['pos'], max(0, tab['doc'].characterCount() - 1)))
        self.editor.setTextCursor(c)
        self.editor.verticalScrollBar().setValue(tab['scroll'])
        self.current_file  = tab['path']
        self._detail_dir   = self._make_detail_dir(tab['path']) if tab['path'] else None
        self._cur_date_key = None
        self.lbl_left_date.setText("")
        title = os.path.basename(tab['path']) if tab['path'] else (tab['name'] or "새 문서")
        self.setWindowTitle(f"문서 편집기 v2 — {title}")
        self._remember_file()
        self._save_session()
        self._update_tree()

    def _save_tab(self, tab):
        """탭 하나 저장. 저장되면 True"""
        if tab['path']:
            with open(tab['path'], 'w', encoding='utf-8') as f:
                f.write(tab['doc'].toHtml())
            tab['doc'].setModified(False)
            return True
        self.doc_tabs.setCurrentIndex(self._tab_index(tab))   # 이름 없는 문서 → 이름 묻기
        self._save_new()
        return not tab['doc'].isModified()

    def _close_doc_tab(self, i):
        tab = self._tab_at(i)
        if tab['doc'].isModified():
            ans = QMessageBox.question(self, "탭 닫기", f"'{self._tab_label(tab).lstrip('● ')}' 의 바뀐 내용을 저장할까요?",
                                       QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if ans == QMessageBox.Cancel: return
            if ans == QMessageBox.Save and not self._save_tab(tab): return
            i = self._tab_index(tab)
        if self.doc_tabs.count() == 1:
            self._add_doc_tab(self._make_doc(), None)   # 마지막 탭이면 빈 문서를 하나 남김
            i = self._tab_index(tab)
        self.doc_tabs.removeTab(i)   # 현재 탭이었으면 currentChanged → 다른 탭으로 전환
        self._tabs = {k: v for k, v in self._tabs.items() if v is not tab}
        tab['doc'].deleteLater()
        self._save_session()

    # ────────────────────────────────────────────────────────────
    #  백업
    # ────────────────────────────────────────────────────────────
    def _auto_backup(self):
        # 1분마다 실행되지만 내용이 안 바뀌었으면 건너뜀.
        # (예전엔 매번 toHtml()로 이미지 base64까지 포함한 문서 전체 문자열을 만들고 파일을 썼음)
        self.detail_panel.save_if_dirty()
        if not self._backup_needed:
            return
        self._backup_needed = False
        now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        # 왼쪽 메인
        if self.current_file:
            base = os.path.splitext(os.path.basename(self.current_file))[0]
        else:
            base = "untitled"
        bk_path = os.path.join(BACKUP_DIR, f"{base}_백업_{now_str}.html")
        try:
            with open(bk_path, 'w', encoding='utf-8') as f:
                f.write(self.editor.toHtml())
        except: pass
        # 오래된 백업 정리
        try:
            all_f = sorted([f for f in os.listdir(BACKUP_DIR) if f.endswith('.html')], reverse=True)
            seen = {}
            for fn in all_f:
                m = re.match(r'^(.+)_백업_\d{8}_\d{6}\.html$', fn)
                key = m.group(1) if m else fn
                seen.setdefault(key,[]).append(fn)
            for key, lst in seen.items():
                for old in lst[10:]:
                    try: os.remove(os.path.join(BACKUP_DIR, old))
                    except: pass
        except: pass

    def _restore_backup(self):
        try: files = sorted([f for f in os.listdir(BACKUP_DIR) if f.endswith('.html')], reverse=True)
        except: files = []
        if not files:
            QMessageBox.information(self, "복구", "백업 파일이 없습니다."); return
        dlg = QDialog(self); dlg.setWindowTitle("🔄 백업 복구"); dlg.setMinimumSize(560,400)
        lay = QVBoxLayout(dlg)
        lst = QListWidget(); lst.setAlternatingRowColors(True)
        for fn in files:
            m = re.match(r'^(.+)_백업_(\d{8})_(\d{6})\.html$', fn)
            if m: d,t=m.group(2),m.group(3); disp=f"{m.group(1)}  ·  {d[:4]}-{d[4:6]}-{d[6:]}  {t[:2]}:{t[2:4]}:{t[4:]}"
            else: disp=fn
            item=QListWidgetItem(disp); item.setData(Qt.UserRole,fn); lst.addItem(item)
        lay.addWidget(lst)
        preview=QTextEdit(); preview.setReadOnly(True); preview.setMaximumHeight(100)
        lay.addWidget(preview)
        def on_sel():
            item=lst.currentItem()
            if not item: return
            try:
                with open(os.path.join(BACKUP_DIR,item.data(Qt.UserRole)),'r',encoding='utf-8') as f: raw=f.read()
                preview.setPlainText(html_to_text(raw)[:300])   # 이미지 디코딩 없이 미리보기
            except: pass
        lst.currentItemChanged.connect(lambda a,b: on_sel())
        def do_restore():
            item=lst.currentItem()
            if not item: return
            fn=item.data(Qt.UserRole)
            if QMessageBox.question(dlg,"복구 확인",f"'{fn}' 으로 복구?",QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes: return
            try:
                with open(os.path.join(BACKUP_DIR,fn),'r',encoding='utf-8') as f: raw=f.read()
                self.editor.setHtml(raw); self._update_tree()
                self.statusBar().showMessage(f"복구 완료: {fn}",3000); dlg.accept()
            except Exception as e: QMessageBox.critical(dlg,"오류",str(e))
        lst.itemDoubleClicked.connect(lambda i: do_restore())
        btn_row=QHBoxLayout()
        b1=QPushButton("✅ 복구"); b1.clicked.connect(do_restore)
        b2=QPushButton("닫기"); b2.clicked.connect(dlg.reject)
        btn_row.addWidget(b1); btn_row.addStretch(); btn_row.addWidget(b2)
        lay.addLayout(btn_row); dlg.exec_()
        dlg.deleteLater()

    # ────────────────────────────────────────────────────────────
    #  찾아바꾸기
    # ────────────────────────────────────────────────────────────
    def _find_replace(self):
        dlg = QDialog(self); dlg.setWindowTitle("찾아 바꾸기"); dlg.setFixedSize(420,200)
        lay = QFormLayout(dlg)
        find_inp = QLineEdit(); repl_inp = QLineEdit()
        lay.addRow("찾기:", find_inp); lay.addRow("바꾸기:", repl_inp)
        count_lbl = QLabel(""); lay.addRow(count_lbl)
        btn_row = QHBoxLayout()
        btn_all = QPushButton("전체 바꾸기")
        btn_close = QPushButton("닫기"); btn_close.clicked.connect(dlg.close)
        btn_row.addWidget(btn_all); btn_row.addWidget(btn_close)
        btn_w = QWidget(); btn_w.setLayout(btn_row); lay.addRow(btn_w)
        def do_replace():
            q = find_inp.text(); r = repl_inp.text()
            if not q: return
            import html as hm
            ed = self._cur_editor()
            html_str = ed.toHtml()
            q_e = hm.escape(q); r_e = hm.escape(r)
            count = html_str.count(q_e)
            if not count: count_lbl.setText("결과 없음"); return
            sv = ed.verticalScrollBar().value(); cp = ed.textCursor().position()
            ed.setHtml(html_str.replace(q_e, r_e))
            c = ed.textCursor(); c.setPosition(min(cp, ed.document().characterCount()-1))
            ed.setTextCursor(c); ed.verticalScrollBar().setValue(sv)
            count_lbl.setText(f"{count}개 바꿨습니다")
        btn_all.clicked.connect(do_replace)
        find_inp.setText("0/"); repl_inp.setText("/"); dlg.exec_()
        dlg.deleteLater()

    # ────────────────────────────────────────────────────────────
    #  스니펫
    # ────────────────────────────────────────────────────────────
    def _open_snippets(self):
        dlg = SnippetDialog(self, self.snippets)
        if dlg.exec_() == QDialog.Accepted:
            self.snippets = dlg.get_snippets()
            self._save_snippets()
        dlg.deleteLater()

    # ────────────────────────────────────────────────────────────
    #  날짜 트리
    # ────────────────────────────────────────────────────────────
    def _on_text_changed(self):
        self._backup_needed = True
        self._tree_update_timer.start()

    def _parse_dates(self, text):
        lines = text.split('\n'); dates = {}; cur = None
        for line in lines:
            m = re.match(r'^/(\d{2}\.\d{2}\s+[가-힣]+요일)/', line)
            if m:
                cur = m.group(1).strip()
                if cur not in dates: dates[cur] = {'lines':[], 'end':False}
            elif line.strip() == '/===/':
                if cur: dates[cur]['end'] = True; cur = None
            elif cur:
                dates[cur]['lines'].append(line)
        return dates

    def _update_tree(self):
        if self._building or not hasattr(self,'tree'): return
        self._building = True
        text  = self.editor.toPlainText()      # 한 번만 복사해서 캘린더 표시에도 재사용
        dates = self._parse_dates(text)
        keys = sorted(dates, key=lambda d: (
            int(d.split(' ')[0].split('.')[0])*100 + int(d.split(' ')[0].split('.')[1])
        ), reverse=(self._sort_order=='desc'))
        self.tree.clear()
        form_keys = self._form_keys()
        for k in keys:
            # 오른쪽에 세부파일이 있으면 아이콘 표시
            has_detail = False
            if self._detail_dir:
                fp = os.path.join(self._detail_dir, date_key_to_filename(k))
                has_detail = os.path.exists(fp)
            prefix = "📝" if has_detail else "📅"
            badge = "  📊" if k in form_keys else ""
            item = QTreeWidgetItem([f"{prefix} {k}{badge}"])
            item.setData(0, Qt.UserRole, k)
            item.setForeground(0, QColor("#1a73e8"))
            f = item.font(0); f.setBold(True); item.setFont(0, f)
            lines = [l for l in dates[k]['lines'] if l.strip()]
            if lines:
                ch = QTreeWidgetItem([lines[0].strip()[:40]])
                ch.setData(0, Qt.UserRole, k); ch.setForeground(0, QColor("#888"))
                item.addChild(ch)
            self.tree.addTopLevelItem(item); item.setExpanded(True)
        self._building = False
        self._update_cal_marks(text, form_keys)

    def _sort_tree(self, order):
        self._sort_order = order; self._update_tree()

    def _tree_clicked(self, item):
        k = item.data(0, Qt.UserRole)
        if not k: return
        self._scroll_to(f'/{k}/')
        # 오른쪽도 즉시 전환
        if self._detail_dir:
            self.detail_panel.switch_to(k, self._detail_dir)
            self._cur_date_key = k
            self.lbl_left_date.setText(f"현재: {k}")

    def _scroll_to(self, target):
        cursor = self.editor.document().find(target)
        if not cursor.isNull():
            self.editor.setTextCursor(cursor)
            self.editor.ensureCursorVisible()

    def _scroll_to_pos(self, char_pos: int):
        doc = self.editor.document()
        cursor = QTextCursor(doc)
        cursor.setPosition(min(char_pos, doc.characterCount()-1))
        self.editor.setTextCursor(cursor)
        self.editor.ensureCursorVisible()

    # ────────────────────────────────────────────────────────────
    #  캘린더
    # ────────────────────────────────────────────────────────────
    def _update_cal_marks(self, text=None, form_keys=None):
        if text is None: text = self.editor.toPlainText()
        hfmt = QTextCharFormat(); hfmt.setForeground(QColor("#1a73e8")); hfmt.setFontWeight(QFont.Bold)
        self.calendar.setDateTextFormat(QDate(), QTextCharFormat())
        for m in re.finditer(r'/(\d{2})\.(\d{2})\s+[가-힣]+요일/', text):
            try:
                qd = QDate(date.today().year, int(m.group(1)), int(m.group(2)))
                self.calendar.setDateTextFormat(qd, hfmt)
            except: pass
        marks = set()
        for k in (form_keys if form_keys is not None else self._form_keys()):
            qd = self._key_to_qdate(k)
            if qd is not None: marks.add(qd)
        self.calendar.form_dates = marks
        self.calendar.updateCells()

    # ────────────────────────────────────────────────────────────
    #  날짜별 계산 폼 (📊 일반 계산표 / 📈 옵션 매수 폼)
    # ────────────────────────────────────────────────────────────
    def _form_path(self, key):
        if not (key and self._detail_dir): return None
        return os.path.join(self._detail_dir, date_key_to_filename(key)[:-len('.html')] + '.sheet.json')

    def _form_keys(self):
        """계산표 파일이 있는 날짜 키 집합"""
        out = set()
        if self._detail_dir and os.path.isdir(self._detail_dir):
            for fn in os.listdir(self._detail_dir):
                if fn.endswith('.sheet.json'):
                    out.add(fn[:-len('.sheet.json')].replace('_', ' '))
        return out

    @staticmethod
    def _key_to_qdate(key):
        m = re.match(r'(\d{2})\.(\d{2})', key or '')
        if not m: return None
        qd = QDate(date.today().year, int(m.group(1)), int(m.group(2)))
        return qd if qd.isValid() else None

    @staticmethod
    def _qdate_to_key(qd):
        return f"{qd.month():02d}.{qd.day():02d} {DAYS[qd.dayOfWeek() % 7]}요일"

    def _add_form_actions(self, menu, key):
        if not key:
            a = menu.addAction("📊 계산표 (날짜를 먼저 선택하세요)"); a.setEnabled(False)
            return
        p = self._form_path(key)
        saved = bool(p and os.path.exists(p))
        menu.addAction("📊 계산표 열기  ✓ 저장됨" if saved else "📊 계산표 만들기",
                       lambda k=key: self._open_form(k))
        sub = menu.addMenu("📈 옵션 매수 양식 넣기")
        for st in ["콜 매수", "풋 매수", "콜 스프레드", "풋 스프레드"]:
            sub.addAction(st, lambda k=key, s=st: self._open_form(k, s))
        sw = self.detail_panel.sheet_widget
        if sw is not None and sw.isVisible() and self.detail_panel.current_key() == key:
            menu.addAction("✕ 계산표 닫기", sw._hide)
        # 차트 / 그릭스: 메뉴만 먼저 (기능은 추후)
        chart = menu.addMenu("📉 차트 추가")
        for name in ["가격 차트", "그릭스 (Delta · Gamma · Theta · Vega)"]:
            chart.addAction(f"{name}  (준비 중)",
                            lambda n=name: self.statusBar().showMessage(f"{n}: 준비 중인 기능입니다", 3000))

    def _open_form(self, key, strategy=None):
        """그 날짜로 오른쪽 패널을 전환하고 메모 아래에 계산표 표시"""
        p = self.detail_panel
        if p.current_key() != key:
            p.switch_to(key, self._detail_dir)
            self._cur_date_key = key
            self.lbl_left_date.setText(f"현재: {key}")
        if not p.isVisible():
            p.show()
        p.show_sheet(strategy)

    def _on_form_saved(self):
        keys = self._form_keys()
        if keys != getattr(self, '_last_form_keys', None):
            self._last_form_keys = keys
            self._update_tree()

    def _tree_menu(self, pos):
        item = self.tree.itemAt(pos)
        key = item.data(0, Qt.UserRole) if item else None
        if not key: return
        menu = QMenu(self); self._add_form_actions(menu, key)
        menu.exec_(self.tree.viewport().mapToGlobal(pos))
        menu.deleteLater()   # 우클릭할 때마다 메뉴가 self 아래 쌓이던 것 정리

    def eventFilter(self, obj, e):
        # 검색창에서 ↑/↓: 검색 결과 이전 / 다음 (포커스는 검색창에 그대로)
        if obj is getattr(self, 'search_inp', None) and e.type() == QEvent.KeyPress \
                and e.key() in (Qt.Key_Up, Qt.Key_Down) and not e.modifiers():
            if self.search_list.count():
                self._search_step(1 if e.key() == Qt.Key_Down else -1)
                return True
        # 캘린더 날짜 우클릭: 먼저 그 날짜를 선택한 뒤 폼 메뉴 표시
        view = getattr(self, '_cal_view', None)
        if view is not None and obj is view.viewport() \
                and e.type() == QEvent.MouseButtonPress and e.button() == Qt.RightButton:
            for t in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
                QApplication.sendEvent(obj, QMouseEvent(t, e.pos(), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
            key = self._qdate_to_key(self.calendar.selectedDate())
            menu = QMenu(self); self._add_form_actions(menu, key)
            menu.exec_(e.globalPos())
            menu.deleteLater()
            return True
        return super().eventFilter(obj, e)

    def _cal_clicked(self, qdate):
        prefix = f'/{str(qdate.month()).zfill(2)}.{str(qdate.day()).zfill(2)}'
        cursor = self.editor.document().find(prefix)
        if not cursor.isNull():
            self.editor.setTextCursor(cursor)
            self.editor.ensureCursorVisible()

    # ────────────────────────────────────────────────────────────
    #  검색
    # ────────────────────────────────────────────────────────────
    def _focus_search(self):
        self.search_inp.setFocus(); self.search_inp.selectAll()

    def _do_search(self):
        q = self.search_inp.text().strip()
        self.search_list.clear()
        if not q: self.search_count.setText(""); return
        doc = self.editor.document()
        cursor = QTextCursor(doc); found = []
        while True:
            cursor = doc.find(q, cursor)
            if cursor.isNull(): break
            found.append((cursor.blockNumber()+1, cursor.block().text().strip()[:50], cursor.selectionStart()))
        self.search_count.setText(f"총 {len(found)}건")
        for ln, line_text, pos in found:
            it = QListWidgetItem(f"[{ln}] {line_text}"); it.setData(Qt.UserRole, pos)
            self.search_list.addItem(it)

    def _search_enter(self):
        """검색창 Enter: 새 검색어면 검색 후 첫 결과로, 같은 검색어면 다음 결과로"""
        q = self.search_inp.text().strip()
        if q and q == getattr(self, '_last_query', None) and self.search_list.count():
            self._search_step(1); return
        self._last_query = q
        self._do_search()
        if self.search_list.count():
            self.search_list.setCurrentRow(0)   # currentItemChanged → _search_jump

    def _search_step(self, d):
        """Alt+↓ / Alt+↑: 검색 결과 다음 / 이전 (끝에서 처음으로 순환)"""
        n = self.search_list.count()
        if not n: return
        cur = self.search_list.currentRow()
        row = (cur + d) % n if cur >= 0 else 0
        if row == cur: self._search_jump(self.search_list.item(row))   # 결과 1건: 다시 강조
        else: self.search_list.setCurrentRow(row)   # currentItemChanged → _search_jump

    def _search_jump(self, item):
        pos = item.data(Qt.UserRole)
        q   = self.search_inp.text().strip()
        cursor = QTextCursor(self.editor.document())
        cursor.setPosition(pos)
        cursor.setPosition(min(pos+len(q), self.editor.document().characterCount()), QTextCursor.KeepAnchor)
        self.editor.setTextCursor(cursor)   # 접힌 섹션이면 _reveal_cursor 가 펼침
        self._center_cursor()
        self._flash_line(pos)
        row, n = self.search_list.row(item), self.search_list.count()
        if row >= 0: self.search_count.setText(f"{row + 1} / {n}건")

    def _jump_highlight(self, pos, length=0):
        """복합 검색 결과로 이동: 검색어 선택 + 화면 가운데 + 노란 줄 강조 (Ctrl+F 와 같음)"""
        doc = self.editor.document()
        pos = max(0, min(pos, doc.characterCount() - 1))
        cursor = QTextCursor(doc)
        cursor.setPosition(pos)
        cursor.setPosition(min(pos + length, doc.characterCount() - 1), QTextCursor.KeepAnchor)
        self.editor.setTextCursor(cursor)   # 접힌 섹션이면 _reveal_cursor 가 펼침
        self._center_cursor()
        self._flash_line(pos)

    def _center_cursor(self):
        """커서 줄을 화면 세로 가운데쯤으로 스크롤 (위·아래 문맥이 함께 보이게)"""
        ed = self.editor
        ed.ensureCursorVisible()
        sb = ed.verticalScrollBar()
        r = ed.cursorRect()
        sb.setValue(sb.value() + r.center().y() - ed.viewport().height() // 2)

    def _flash_line(self, pos, ms=1500):
        """검색 결과로 이동한 줄 전체를 노란 배경으로 잠깐 표시 (ms 후 자동 해제)"""
        sel = QTextEdit.ExtraSelection()
        sel.format.setBackground(QColor("#fff176"))
        sel.format.setProperty(QTextFormat.FullWidthSelection, True)
        sel.cursor = QTextCursor(self.editor.document())
        sel.cursor.setPosition(pos)
        sel.cursor.clearSelection()
        self.editor.setExtraSelections([sel])
        t = getattr(self, '_flash_timer', None)
        if t is None:
            t = self._flash_timer = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(lambda: self.editor.setExtraSelections([]))
        t.start(ms)   # 연속 클릭 시 타이머 재시작 → 마지막 줄 기준으로 해제

    # ────────────────────────────────────────────────────────────
    #  날짜 점프
    # ────────────────────────────────────────────────────────────
    def _jump_date(self, direction):
        text = self.editor.toPlainText()
        dates = self._parse_dates(text)
        keys = sorted(dates.keys(), key=lambda d: (
            int(d.split(' ')[0].split('.')[0])*100 + int(d.split(' ')[0].split('.')[1])
        ))
        if not keys: return
        cur_pos = self.editor.textCursor().position()
        cur_key = None
        for k in keys:
            c = self.editor.document().find(f'/{k}/')
            if not c.isNull() and c.position() <= cur_pos: cur_key = k
        if cur_key is None: target = keys[0]
        else:
            idx = keys.index(cur_key)+direction
            target = keys[max(0, min(idx, len(keys)-1))]
        self._scroll_to(f'/{target}/')
        self.statusBar().showMessage(f"→ {target}", 2000)

    # ────────────────────────────────────────────────────────────
    #  복합 검색
    # ────────────────────────────────────────────────────────────
    def _compound_search(self):
        dlg = CompoundSearchDialog(
            parent        = self,
            get_text_fn   = lambda: self.editor.toPlainText(),
            parse_dates_fn= self._parse_dates,
            scroll_to_fn  = self._jump_highlight,
            get_doc_fn    = lambda: self.editor.document(),
            activate_doc_fn = self._activate_doc,
            open_path_fn  = self._open_path_safe,
        )
        # 모달이 아니라서 닫혀도 부모(self) 아래 남아 있었음 → 닫으면 결과 표와 함께 해제
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.show()

    def _activate_doc(self, doc):
        """doc 을 가진 탭으로 전환. 그 탭이 닫혔으면 False"""
        if doc is None: return False
        if self.editor.document() is doc: return True
        for i in range(self.doc_tabs.count()):
            t = self._tab_at(i)
            if t and t['doc'] is doc:
                self.doc_tabs.setCurrentIndex(i); return True
        self.statusBar().showMessage("검색했던 문서 탭이 닫혀 있습니다", 3000)
        return False

    def _open_path_safe(self, path):
        try:
            if path.lower().endswith('.txt'):
                # 텍스트 파일: 읽기용 탭(저장 경로 없음)으로 — HTML 로 덮어쓰지 않게
                name = os.path.basename(path) + " (텍스트)"
                for i in range(self.doc_tabs.count()):
                    t = self._tab_at(i)
                    if t and t['path'] is None and t['name'] == name:
                        self.doc_tabs.setCurrentIndex(i); return True
                with open(path, 'r', encoding='utf-8', errors='replace') as f:
                    raw = f.read()
                doc = self._make_doc(); doc.setPlainText(raw); doc.setModified(False)
                self._add_doc_tab(doc, None, name); return True
            self._open_path(path); return True
        except Exception as e:
            QMessageBox.warning(self, "열기 실패", f"{os.path.basename(path)}\n{e}"); return False

    # ────────────────────────────────────────────────────────────
    #  범위 추출
    # ────────────────────────────────────────────────────────────
    def _extract_range(self):
        text = self.editor.toPlainText()
        dates = self._parse_dates(text)
        keys = sorted(dates.keys(), key=lambda d: (
            int(d.split(' ')[0].split('.')[0])*100 + int(d.split(' ')[0].split('.')[1])
        ))
        if not keys:
            QMessageBox.information(self,"추출","날짜 섹션이 없습니다."); return
        start, ok1 = QInputDialog.getItem(self,"범위 추출","시작:", keys, 0, False)
        if not ok1: return
        end, ok2 = QInputDialog.getItem(self,"범위 추출","끝:", keys, len(keys)-1, False)
        if not ok2: return
        si=keys.index(start); ei=keys.index(end)
        if si>ei: si,ei=ei,si
        selected=set(keys[si:ei+1])
        lines=text.split('\n'); result=[]; cur=None
        for line in lines:
            m=re.match(r'^/(\d{2}\.\d{2}\s+[가-힣]+요일)/', line)
            if m: cur=m.group(1).strip()
            if cur in selected: result.append(line)
            if line.strip()=='/===/' and cur not in selected: cur=None
        dlg=QDialog(self); dlg.setWindowTitle(f"추출: {start} ~ {end}"); dlg.resize(680,480)
        lay=QVBoxLayout(dlg)
        view=QTextEdit(); view.setReadOnly(True); view.setPlainText('\n'.join(result))
        save_btn=QPushButton("파일로 저장")
        def save_ex():
            path=self._next_filename()
            with open(path,'w',encoding='utf-8') as f: f.write(view.toHtml())
            self.statusBar().showMessage(f"추출 저장: {os.path.basename(path)}",3000)
        save_btn.clicked.connect(save_ex)
        lay.addWidget(view); lay.addWidget(save_btn); dlg.exec_()
        dlg.deleteLater()   # 추출 텍스트 전체를 들고 있는 QTextEdit 해제

    # ────────────────────────────────────────────────────────────
    #  단축키 / 자동저장
    # ────────────────────────────────────────────────────────────
    def _init_shortcuts(self):
        for i in range(1,8):
            QShortcut(QKeySequence(f"Ctrl+{i}"),self).activated.connect(
                lambda idx=i-1: self._apply_highlight(idx))
        # Alt+1 / Alt+2: 줄 전체 크게 / 작게 (누를 때마다 1pt)
        QShortcut(QKeySequence("Alt+1"),self).activated.connect(lambda: self._resize_selection(1, True))
        QShortcut(QKeySequence("Alt+2"),self).activated.connect(lambda: self._resize_selection(-1, True))
        QShortcut(QKeySequence("Ctrl+Alt+1"),self).activated.connect(lambda: self._emphasize(2))
        QShortcut(QKeySequence("Ctrl+Alt+2"),self).activated.connect(lambda: self._emphasize(-2))
        QShortcut(QKeySequence("Ctrl+Down"), self).activated.connect(lambda: self._jump_date(1))
        QShortcut(QKeySequence("Ctrl+Up"),   self).activated.connect(lambda: self._jump_date(-1))
        QShortcut(QKeySequence("Ctrl+]"),    self).activated.connect(lambda: self._resize_selection(1))
        QShortcut(QKeySequence("Ctrl+["),    self).activated.connect(lambda: self._resize_selection(-1))
        QShortcut(QKeySequence("F1"),        self).activated.connect(self._show_help)
        QShortcut(QKeySequence("Alt+Down"),  self).activated.connect(lambda: self._search_step(1))
        QShortcut(QKeySequence("Alt+Up"),    self).activated.connect(lambda: self._search_step(-1))
        QShortcut(QKeySequence("Ctrl+Shift+F"),self).activated.connect(self._compound_search)
        QShortcut(QKeySequence("Ctrl+Alt+F"),self).activated.connect(self._compound_search)  # 예전 키
        QShortcut(QKeySequence("Alt+O"),     self).activated.connect(self._load_files)
        QShortcut(QKeySequence("Ctrl+N"),    self).activated.connect(self._new_file)
        QShortcut(QKeySequence("Alt+N"),     self).activated.connect(self._new_file)
        QShortcut(QKeySequence("Alt+S"),     self).activated.connect(self._save_current)
        QShortcut(QKeySequence("Ctrl+S"),    self).activated.connect(self._save_current)

    def _init_autosave(self):
        self.autosave_timer = QTimer(self)
        self.autosave_timer.setInterval(30000)
        self.autosave_timer.timeout.connect(lambda: self.auto_save and self._save_current())
        self.chk_auto.stateChanged.connect(
            lambda s: self.autosave_timer.start() if s else self.autosave_timer.stop())
        self.backup_timer = QTimer(self)
        self.backup_timer.setInterval(60000)
        self.backup_timer.timeout.connect(self._auto_backup)
        self.backup_timer.start()
        self._tree_update_timer = QTimer(self)
        self._tree_update_timer.setSingleShot(True)
        self._tree_update_timer.setInterval(500)
        self._tree_update_timer.timeout.connect(self._update_tree)

    # ────────────────────────────────────────────────────────────
    #  종료 시 세부기록 저장
    # ────────────────────────────────────────────────────────────
    def closeEvent(self, e):
        unsaved = [self._tab_at(i) for i in range(self.doc_tabs.count())
                   if self._tab_at(i)['doc'].isModified()]
        if unsaved:
            names = "\n".join("  · " + self._tab_label(t).lstrip('● ') for t in unsaved)
            ans = QMessageBox.question(self, "종료", f"저장 안 된 파일이 있습니다:\n{names}\n\n저장할까요?",
                                       QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if ans == QMessageBox.Cancel: e.ignore(); return
            if ans == QMessageBox.Save:
                for t in unsaved:
                    if not self._save_tab(t): e.ignore(); return
        self.detail_panel.save_current(silent=True)
        self._remember_file()
        self._save_session()
        super().closeEvent(e)


# ────────────────────────────────────────────────────────────────
def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = Editor()
    win.show()
    sys.exit(app.exec_())

if __name__ == '__main__':
    main()
