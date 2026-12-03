"""
키워드 자동 서식 (Keyword auto-highlight)

에디터 본문에 등록된 단어가 나오면 굵게/글자색/배경색을 실시간으로 입혀 준다.
QSyntaxHighlighter 위에서 동작하므로 화면 표시용 서식이며, 저장되는 HTML 에는
들어가지 않는다(규칙을 지우면 서식도 바로 사라진다).

규칙 저장 파일: BASE_DIR/_keyword_rules.json
  [{"word": "워딩", "bold": true, "italic": false, "underline": false,
    "fg": "", "bg": "#fef08a", "whole_word": false, "ignore_case": true,
    "enabled": true}, ...]
"""
import json
import os
import re
import weakref

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat
from PyQt5.QtWidgets import (
    QCheckBox, QColorDialog, QDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QAbstractItemView, QWidget,
)

# 색상 빠른 선택(기존 하이라이트 7색 + 진한 글자색 몇 개)
QUICK_BG = ["#fef08a", "#fecaca", "#fed7aa", "#bbf7d0", "#bfdbfe", "#c7d2fe", "#e9d5ff"]
QUICK_FG = ["#dc2626", "#ea580c", "#ca8a04", "#16a34a", "#2563eb", "#7c3aed", "#111111"]

DEFAULT_RULE = {
    "word": "", "bold": True, "italic": False, "underline": False,
    "fg": "", "bg": "#fef08a", "whole_word": False, "ignore_case": True,
    "enabled": True,
}


def normalize_rule(r):
    out = dict(DEFAULT_RULE)
    if isinstance(r, dict):
        for k in DEFAULT_RULE:
            if k in r:
                out[k] = r[k]
    out["word"] = str(out["word"])
    return out


# ────────────────────────────────────────────────────────────────
#  규칙 집합 (모든 에디터가 공유)
# ────────────────────────────────────────────────────────────────
class KeywordRuleSet:
    def __init__(self, path):
        self.path = path
        self.rules = []
        self._compiled = []          # [(regex, QTextCharFormat)]
        self._highlighters = weakref.WeakSet()
        self.load()

    # ── 저장/불러오기 ──
    def load(self):
        rules = []
        if self.path and os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    rules = [normalize_rule(r) for r in data]
            except Exception:
                rules = []
        self.set_rules(rules, save=False)

    def save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.rules, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    # ── 규칙 변경 ──
    def set_rules(self, rules, save=True):
        self.rules = [normalize_rule(r) for r in rules]
        self._compile()
        if save:
            self.save()
        self.rehighlight_all()

    def _compile(self):
        compiled = []
        # 짧은 단어부터 적용 → 긴 단어가 겹치는 부분을 덮어씀
        active = [r for r in self.rules if r["enabled"] and r["word"].strip()]
        for r in sorted(active, key=lambda r: len(r["word"])):
            rx = compile_rule(r)
            if rx is not None:
                compiled.append((rx, make_format(r)))
        self._compiled = compiled

    # ── 하이라이터 연결 ──
    def register(self, hl):
        self._highlighters.add(hl)

    def rehighlight_all(self):
        for hl in list(self._highlighters):
            try:
                doc = hl.document()
                if doc is None:
                    continue
                # 서식만 바뀌는 것이므로 textChanged(→ 수정됨/자동저장)가 울리지 않게 막음
                was = doc.blockSignals(True)
                try:
                    hl.rehighlight()
                finally:
                    doc.blockSignals(was)
            except RuntimeError:     # 이미 삭제된 문서
                pass

    def apply(self, hl, text):
        """highlightBlock 안에서 호출: 이 블록(줄)에 키워드 서식 적용"""
        for rx, fmt in self._compiled:
            for m in rx.finditer(text):
                if m.end() > m.start():
                    hl.setFormat(m.start(), m.end() - m.start(), fmt)


def compile_rule(r):
    word = r["word"].strip()
    if not word:
        return None
    pat = re.escape(word)
    if r.get("whole_word"):
        # 앞뒤가 글자/숫자가 아닐 때만 (한글 포함)
        pat = r"(?<!\w)" + pat + r"(?!\w)"
    flags = re.IGNORECASE if r.get("ignore_case") else 0
    try:
        return re.compile(pat, flags)
    except re.error:
        return None


def make_format(r):
    fmt = QTextCharFormat()
    if r.get("bold"):
        fmt.setFontWeight(QFont.Bold)
    if r.get("italic"):
        fmt.setFontItalic(True)
    if r.get("underline"):
        fmt.setFontUnderline(True)
    if r.get("fg"):
        fmt.setForeground(QColor(r["fg"]))
    if r.get("bg"):
        fmt.setBackground(QColor(r["bg"]))
    return fmt


class KeywordHighlighter(QSyntaxHighlighter):
    """키워드 규칙만 적용하는 하이라이터 (오른쪽 세부기록 에디터 등)"""
    def __init__(self, doc, ruleset):
        super().__init__(doc)
        self.ruleset = ruleset
        ruleset.register(self)

    def highlightBlock(self, text):
        self.ruleset.apply(self, text)


# ────────────────────────────────────────────────────────────────
#  설정 패널
# ────────────────────────────────────────────────────────────────
def preview_html(r):
    style = []
    if r.get("bold"):
        style.append("font-weight:700")
    if r.get("italic"):
        style.append("font-style:italic")
    if r.get("underline"):
        style.append("text-decoration:underline")
    if r.get("fg"):
        style.append(f"color:{r['fg']}")
    if r.get("bg"):
        style.append(f"background-color:{r['bg']}")
    word = (r.get("word") or "미리보기").replace("&", "&amp;").replace("<", "&lt;")
    return f"<span style=\"{';'.join(style)}\">{word}</span>"


class ColorPicker(QWidget):
    """색 버튼 + 빠른 색 + '없음'"""
    def __init__(self, quick_colors, on_change, parent=None):
        super().__init__(parent)
        self._color = ""
        self._on_change = on_change
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        self.btn = QPushButton("색 선택…")
        self.btn.setFixedWidth(84)
        self.btn.clicked.connect(self._pick)
        lay.addWidget(self.btn)
        for c in quick_colors:
            b = QPushButton()
            b.setFixedSize(20, 20)
            b.setToolTip(c)
            b.setStyleSheet(f"QPushButton{{background:{c};border:1px solid #bbb;border-radius:3px;padding:0}}"
                            f"QPushButton:hover{{border:2px solid #333}}")
            b.clicked.connect(lambda _=False, c=c: self.set_color(c, notify=True))
            lay.addWidget(b)
        none_btn = QPushButton("없음")
        none_btn.setFixedWidth(44)
        none_btn.clicked.connect(lambda: self.set_color("", notify=True))
        lay.addWidget(none_btn)
        lay.addStretch()

    def color(self):
        return self._color

    def set_color(self, c, notify=False):
        self._color = c or ""
        if self._color:
            self.btn.setText(self._color)
            self.btn.setStyleSheet(f"QPushButton{{background:{self._color};color:#000;"
                                   "border:1px solid #888;border-radius:5px}")
        else:
            self.btn.setText("색 선택…")
            self.btn.setStyleSheet("")
        if notify:
            self._on_change()

    def _pick(self):
        init = QColor(self._color) if self._color else QColor("#ffffff")
        c = QColorDialog.getColor(init, self, "색 선택")
        if c.isValid():
            self.set_color(c.name(), notify=True)


class KeywordRulesDialog(QDialog):
    """
    키워드 규칙 추가/수정/삭제. 변경 즉시 에디터에 반영(미리보기)되고,
    '저장'을 누르면 파일에 기록, '취소'를 누르면 원래 규칙으로 되돌린다.
    """
    COLS = ["사용", "단어", "미리보기", "옵션"]

    def __init__(self, parent, ruleset):
        super().__init__(parent)
        self.setWindowTitle("키워드 자동 서식")
        self.setMinimumSize(620, 560)
        self.ruleset = ruleset
        self._original = [dict(r) for r in ruleset.rules]
        self.rules = [dict(r) for r in ruleset.rules]
        self._filling = False
        self._init_ui()
        self._refresh_table()
        self._load_form(dict(DEFAULT_RULE))

    # ── UI ──
    def _init_ui(self):
        lay = QVBoxLayout(self)
        info = QLabel("등록한 단어가 본문에 나오면 자동으로 서식이 입혀집니다. "
                      "(화면 표시용 — 저장 파일 내용은 바뀌지 않음)")
        info.setWordWrap(True)
        info.setStyleSheet("color:#666;font-size:11px;")
        lay.addWidget(info)

        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        h.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._on_select)
        self.table.itemChanged.connect(self._on_item_changed)
        lay.addWidget(self.table, 1)

        box = QGroupBox("규칙 편집")
        fl = QFormLayout(box)
        self.inp_word = QLineEdit()
        self.inp_word.setPlaceholderText("단어 또는 문구 (예: 워딩)")
        self.inp_word.textChanged.connect(self._update_preview)
        self.inp_word.returnPressed.connect(self._add_or_update)
        fl.addRow("단어:", self.inp_word)

        style_row = QHBoxLayout()
        self.chk_bold = QCheckBox("굵게")
        self.chk_italic = QCheckBox("기울임")
        self.chk_under = QCheckBox("밑줄")
        for c in (self.chk_bold, self.chk_italic, self.chk_under):
            c.toggled.connect(self._update_preview)
            style_row.addWidget(c)
        style_row.addStretch()
        fl.addRow("스타일:", style_row)

        self.bg_picker = ColorPicker(QUICK_BG, self._update_preview)
        self.fg_picker = ColorPicker(QUICK_FG, self._update_preview)
        fl.addRow("배경색:", self.bg_picker)
        fl.addRow("글자색:", self.fg_picker)

        opt_row = QHBoxLayout()
        self.chk_whole = QCheckBox("단어 단위로만 (앞뒤에 글자가 붙으면 제외)")
        self.chk_case = QCheckBox("대소문자 무시")
        opt_row.addWidget(self.chk_whole)
        opt_row.addWidget(self.chk_case)
        opt_row.addStretch()
        fl.addRow("일치:", opt_row)

        self.lbl_preview = QLabel()
        self.lbl_preview.setTextFormat(Qt.RichText)
        self.lbl_preview.setStyleSheet("font-size:15px;padding:6px;background:#fff;"
                                       "border:1px solid #ddd;border-radius:5px;")
        fl.addRow("미리보기:", self.lbl_preview)
        lay.addWidget(box)

        btn_row = QHBoxLayout()
        self.btn_add = QPushButton("추가")
        self.btn_add.clicked.connect(self._add_or_update)
        self.btn_new = QPushButton("새 규칙")
        self.btn_new.setToolTip("선택 해제하고 빈 입력칸으로")
        self.btn_new.clicked.connect(self._new_rule)
        self.btn_del = QPushButton("선택 삭제")
        self.btn_del.setObjectName("danger")
        self.btn_del.clicked.connect(self._delete)
        btn_row.addWidget(self.btn_add)
        btn_row.addWidget(self.btn_new)
        btn_row.addWidget(self.btn_del)
        btn_row.addStretch()
        ok = QPushButton("저장")
        ok.setDefault(False)
        ok.setAutoDefault(False)
        ok.clicked.connect(self.accept)
        cancel = QPushButton("취소")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        btn_row.addWidget(ok)
        btn_row.addWidget(cancel)
        lay.addLayout(btn_row)
        for b in (self.btn_add, self.btn_new, self.btn_del):
            b.setAutoDefault(False)

    # ── 표 ──
    def _refresh_table(self, select_row=-1):
        self._filling = True
        self.table.setRowCount(len(self.rules))
        for i, r in enumerate(self.rules):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Checked if r["enabled"] else Qt.Unchecked)
            self.table.setItem(i, 0, chk)
            self.table.setItem(i, 1, QTableWidgetItem(r["word"]))
            lbl = QLabel(preview_html(r))
            lbl.setTextFormat(Qt.RichText)
            lbl.setStyleSheet("padding:0 6px;background:transparent;")
            self.table.setCellWidget(i, 2, lbl)
            opts = []
            if r["whole_word"]:
                opts.append("단어단위")
            if r["ignore_case"]:
                opts.append("대소문자무시")
            self.table.setItem(i, 3, QTableWidgetItem(", ".join(opts)))
        self._filling = False
        if 0 <= select_row < len(self.rules):
            self.table.selectRow(select_row)
        else:
            self.table.clearSelection()
        self._update_buttons()

    def _selected_row(self):
        rows = self.table.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def _update_buttons(self):
        row = self._selected_row()
        self.btn_add.setText("수정 적용" if row >= 0 else "추가")
        self.btn_del.setEnabled(row >= 0)

    def _on_select(self):
        if self._filling:
            return
        row = self._selected_row()
        if row >= 0:
            self._load_form(self.rules[row])
        self._update_buttons()

    def _on_item_changed(self, item):
        if self._filling or item.column() != 0:
            return
        self.rules[item.row()]["enabled"] = item.checkState() == Qt.Checked
        self._apply_live()

    # ── 폼 ──
    def _load_form(self, r):
        self._filling = True
        self.inp_word.setText(r["word"])
        self.chk_bold.setChecked(bool(r["bold"]))
        self.chk_italic.setChecked(bool(r["italic"]))
        self.chk_under.setChecked(bool(r["underline"]))
        self.bg_picker.set_color(r["bg"])
        self.fg_picker.set_color(r["fg"])
        self.chk_whole.setChecked(bool(r["whole_word"]))
        self.chk_case.setChecked(bool(r["ignore_case"]))
        self._filling = False
        self._update_preview()

    def _form_rule(self, enabled=True):
        return normalize_rule({
            "word": self.inp_word.text().strip(),
            "bold": self.chk_bold.isChecked(),
            "italic": self.chk_italic.isChecked(),
            "underline": self.chk_under.isChecked(),
            "fg": self.fg_picker.color(),
            "bg": self.bg_picker.color(),
            "whole_word": self.chk_whole.isChecked(),
            "ignore_case": self.chk_case.isChecked(),
            "enabled": enabled,
        })

    def _update_preview(self, *_):
        self.lbl_preview.setText(preview_html(self._form_rule()))

    # ── 동작 ──
    def _add_or_update(self):
        r = self._form_rule()
        if not r["word"]:
            QMessageBox.warning(self, "키워드", "단어를 입력하세요.")
            return
        if not (r["bold"] or r["italic"] or r["underline"] or r["fg"] or r["bg"]):
            QMessageBox.warning(self, "키워드", "굵게/색 등 서식을 하나 이상 골라 주세요.")
            return
        row = self._selected_row()
        dup = next((i for i, x in enumerate(self.rules)
                    if x["word"] == r["word"] and i != row), -1)
        if dup >= 0:
            QMessageBox.warning(self, "키워드", f"'{r['word']}' 은(는) 이미 등록되어 있습니다.")
            return
        if row >= 0:
            r["enabled"] = self.rules[row]["enabled"]
            self.rules[row] = r
            self._refresh_table(row)
        else:
            self.rules.append(r)
            self._refresh_table()
            self._load_form(dict(DEFAULT_RULE, bg=r["bg"], fg=r["fg"], bold=r["bold"]))
            self.inp_word.setFocus()
        self._apply_live()

    def _new_rule(self):
        self.table.clearSelection()
        self._load_form(dict(DEFAULT_RULE))
        self.inp_word.setFocus()

    def _delete(self):
        row = self._selected_row()
        if row < 0:
            return
        self.rules.pop(row)
        self._refresh_table()
        self._load_form(dict(DEFAULT_RULE))
        self._apply_live()

    def _apply_live(self):
        self.ruleset.set_rules(self.rules, save=False)

    # ── 닫기 ──
    def accept(self):
        self.ruleset.set_rules(self.rules, save=True)
        super().accept()

    def reject(self):
        self.ruleset.set_rules(self._original, save=False)
        super().reject()
