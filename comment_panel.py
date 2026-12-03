#!/usr/bin/env python3
"""
comment_panel.py  —  분석 코멘트 패널
저장: <현재파일명>_comments.json
"""
import os, json, uuid
from PyQt5.QtWidgets import *
from PyQt5.QtCore    import *
from PyQt5.QtGui     import *

class CommentCard(QFrame):
    deleted = pyqtSignal(str)
    changed = pyqtSignal()

    def __init__(self, cid, anchor, content, parent=None):
        super().__init__(parent)
        self.cid = cid; self.anchor = anchor
        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet("CommentCard{background:#fffde7;border:1px solid #f9a825;"
                           "border-radius:8px;margin:2px 4px;}"
                           "CommentCard:hover{border-color:#f57f17;}")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        lay = QVBoxLayout(self); lay.setContentsMargins(8,6,8,6); lay.setSpacing(4)

        lbl = QLabel(f"📌 {anchor[:40]}{'…' if len(anchor)>40 else ''}")
        lbl.setStyleSheet("font-size:10px;color:#888;"); lay.addWidget(lbl)

        self.te = QTextEdit(); self.te.setPlainText(content)
        self.te.setMinimumHeight(60); self.te.setMaximumHeight(200)
        self.te.setStyleSheet("border:none;background:transparent;"
                              "font-size:12px;font-family:'맑은 고딕';color:#333;")
        self.te.textChanged.connect(self.changed); lay.addWidget(self.te)

        del_btn = QPushButton("✕"); del_btn.setFixedSize(20,20)
        del_btn.setStyleSheet("border:none;background:transparent;color:#aaa;font-size:12px;")
        del_btn.clicked.connect(lambda: self.deleted.emit(self.cid))
        row = QHBoxLayout(); row.addStretch(); row.addWidget(del_btn); lay.addLayout(row)

    def get_content(self): return self.te.toPlainText()


class CommentPanel(QWidget):
    def __init__(self, editor: QTextEdit, save_dir: str, parent=None):
        super().__init__(parent)
        self.editor = editor; self.save_dir = save_dir
        self.src_file = None
        self._comments = {}   # id -> {anchor, content, block_number}
        self._cards    = {}   # id -> CommentCard
        self._setup_ui()
        editor.verticalScrollBar().valueChanged.connect(self._reposition)
        editor.document().contentsChanged.connect(self._reposition)

    def _setup_ui(self):
        root = QVBoxLayout(self); root.setContentsMargins(0,0,0,0); root.setSpacing(0)
        hdr = QFrame(); hdr.setFixedHeight(32)
        hdr.setStyleSheet("background:#f5f5f5;border-bottom:1px solid #ddd;")
        hl = QHBoxLayout(hdr); hl.setContentsMargins(8,0,8,0)
        lbl = QLabel("💬 코멘트"); lbl.setStyleSheet("font-weight:600;font-size:12px;")
        hl.addWidget(lbl); hl.addStretch(); root.addWidget(hdr)

        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("border:none;background:#fafafa;")
        self.container = QWidget(); self.container.setStyleSheet("background:#fafafa;")
        self.scroll.setWidget(self.container); root.addWidget(self.scroll)

    # ── 카드 추가/삭제 ────────────────────────────────────────────
    def add_comment(self, anchor_text: str, block_number: int, content: str = ""):
        cid = str(uuid.uuid4())[:8]
        self._comments[cid] = {"anchor": anchor_text, "content": content, "block_number": block_number}
        self._make_card(cid, anchor_text, content)
        self._reposition(); self._save()

    def _make_card(self, cid, anchor, content):
        card = CommentCard(cid, anchor, content, self.container)
        card.deleted.connect(self._delete_comment)
        card.changed.connect(lambda: self._on_card_changed(cid))
        card.show(); self._cards[cid] = card

    def _delete_comment(self, cid):
        if cid in self._cards: self._cards.pop(cid).deleteLater()
        self._comments.pop(cid, None)
        self._reposition(); self._save()

    def _on_card_changed(self, cid):
        if cid in self._cards and cid in self._comments:
            self._comments[cid]["content"] = self._cards[cid].get_content()
        self._save()

    # ── y좌표 재계산 ──────────────────────────────────────────────
    def _reposition(self):
        sv = self.editor.verticalScrollBar().value()
        pw = self.scroll.viewport().width() - 8
        self.container.setMinimumHeight(max(int(self.editor.document().size().height()), self.scroll.height()))
        next_y = {}   # 겹침 방지: 마지막 카드 하단 y 기록
        layout = self.editor.document().documentLayout()

        for cid, meta in self._comments.items():
            if cid not in self._cards: continue
            card  = self._cards[cid]
            block = self.editor.document().findBlockByNumber(meta["block_number"])
            if not block.isValid(): block = self.editor.document().firstBlock()
            y = int(layout.blockBoundingRect(block).top()) - sv
            # 이전 카드와 겹치면 밀기
            y = max(y, next_y.get("last", 0))
            card.setFixedWidth(pw); card.move(4, max(0, y)); card.adjustSize()
            next_y["last"] = max(0, y) + card.sizeHint().height() + 6

        self.scroll.verticalScrollBar().setValue(sv)

    # ── 파일 연결 / 저장 / 불러오기 ──────────────────────────────
    def set_source_file(self, filename: str):
        self.src_file = filename
        for c in self._cards.values(): c.deleteLater()
        self._cards.clear(); self._comments.clear()
        path = self._json_path()
        if path and os.path.exists(path):
            try:
                for cid, meta in json.load(open(path, encoding='utf-8')).items():
                    self._comments[cid] = meta
                    self._make_card(cid, meta["anchor"], meta["content"])
            except Exception: pass
        self._reposition()

    def _json_path(self):
        if not self.src_file: return None
        return os.path.join(self.save_dir, os.path.splitext(self.src_file)[0] + "_comments.json")

    def _save(self):
        path = self._json_path()
        if path:
            json.dump(self._comments, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
