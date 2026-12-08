"""
file_tree.py — 왼쪽 패널 '📁 파일 트리' 탭 (주제 / 소주제 / 세부 제목)

- 항목마다 이름 + (선택) 연결된 파일 경로. 파일이 연결된 항목을 누르면 그 파일이 탭으로 열림
  (이미 열려 있으면 그 탭으로 이동 → 원래 파일로는 탭을 눌러 돌아감)
- 단계 제한 없음 (주제 → 소주제 → 세부 제목 → ...)
- 시작할 때는 모두 접힌 상태. 파일 없는 항목을 누르면 펼침/접힘
- 끌어서 놓기로 순서/위치 변경
- 저장: BASE_DIR/_file_tree.json  [{"name", "path", "children": [...]}, ...]
- 외부 라이브러리 없음. 탭을 처음 열 때만 불러옴 (editor.py 에서 지연 import)
"""
import json, os

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QBrush, QColor
from PyQt5.QtWidgets import (QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMenu,
                             QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem,
                             QAbstractItemView, QVBoxLayout, QWidget)

PATH_ROLE = Qt.UserRole


def load_tree(path):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_tree(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)   # 쓰다가 꺼져도 예전 파일은 남음


class _Tree(QTreeWidget):
    """끌어서 놓으면 저장하도록 dropEvent 만 가로챔"""
    def __init__(self, on_moved):
        super().__init__()
        self._on_moved = on_moved

    def dropEvent(self, e):
        super().dropEvent(e)
        self._on_moved()


class FileTreePanel(QWidget):
    def __init__(self, store_path, open_fn, current_fn, start_dir, parent=None):
        """
        store_path : 트리를 저장할 json 경로
        open_fn    : open_fn(path) → 파일을 탭으로 열기 (실패 시 False)
        current_fn : current_fn() → 지금 보고 있는 파일 경로 (없으면 None)
        start_dir  : 파일 고르기 대화상자의 시작 폴더
        """
        super().__init__(parent)
        self._store, self._open, self._current, self._start_dir = \
            store_path, open_fn, current_fn, start_dir

        lay = QVBoxLayout(self); lay.setContentsMargins(0, 4, 0, 0); lay.setSpacing(4)
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0)
        btn_add = QPushButton("➕ 주제 추가"); btn_add.setFixedHeight(24)
        btn_add.setToolTip("맨 위 단계에 새 주제 추가\n항목 우클릭: 하위 항목 추가 / 이름 변경 / 파일 연결 / 삭제")
        btn_add.clicked.connect(lambda: self.add_item(None))
        btn_fold = QPushButton("모두 접기"); btn_fold.setFixedHeight(24)
        btn_fold.clicked.connect(lambda: self.tree.collapseAll())
        row.addWidget(btn_add); row.addWidget(btn_fold)
        lay.addLayout(row)

        self.tree = _Tree(self.save)
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setDragDropMode(QAbstractItemView.InternalMove)
        self.tree.setDefaultDropAction(Qt.MoveAction)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.itemClicked.connect(self._clicked)
        self.tree.setStyleSheet("QTreeWidget{font-size:12px;}")
        lay.addWidget(self.tree)

        self.hint = QLabel("‘➕ 주제 추가’로 시작하세요.\n항목 우클릭 → 하위 항목 / 파일 연결")
        self.hint.setObjectName("hint"); self.hint.setWordWrap(True)
        lay.addWidget(self.hint)

        for d in load_tree(store_path):
            self.tree.addTopLevelItem(self._from_dict(d))
        self.tree.collapseAll()   # 시작할 때는 모두 접힘
        self._update_hint()

    # ── 항목 <-> dict ─────────────────────────────────────────────
    def _from_dict(self, d):
        it = self._new_item(str(d.get('name') or '제목 없음'), d.get('path') or None)
        for c in d.get('children') or []:
            it.addChild(self._from_dict(c))
        return it

    def _to_dict(self, it):
        d = {'name': it.text(0)}
        p = it.data(0, PATH_ROLE)
        if p: d['path'] = p
        kids = [self._to_dict(it.child(i)) for i in range(it.childCount())]
        if kids: d['children'] = kids
        return d

    def _new_item(self, name, path=None):
        it = QTreeWidgetItem([name])
        it.setFlags(it.flags() | Qt.ItemIsDragEnabled | Qt.ItemIsDropEnabled)
        self._set_path(it, path)
        return it

    def _set_path(self, it, path):
        it.setData(0, PATH_ROLE, path or None)
        name = it.text(0)
        if path:
            ok = os.path.exists(path)
            it.setToolTip(0, path if ok else f"파일 없음: {path}")
            it.setForeground(0, QBrush(QColor('#1a56c4' if ok else '#c0392b')))
            it.setIcon(0, self.style().standardIcon(self.style().SP_FileIcon))
        else:
            it.setToolTip(0, f"{name}\n(파일 없음 — 우클릭 → 파일 연결)")
            it.setForeground(0, QBrush())
            it.setIcon(0, self.style().standardIcon(self.style().SP_DirIcon))

    def save(self):
        data = [self._to_dict(self.tree.topLevelItem(i))
                for i in range(self.tree.topLevelItemCount())]
        try:
            save_tree(self._store, data)
        except Exception as e:
            QMessageBox.warning(self, "트리 저장 실패", str(e))
        self._update_hint()

    def _update_hint(self):
        self.hint.setVisible(self.tree.topLevelItemCount() == 0)

    # ── 동작 ──────────────────────────────────────────────────────
    def _clicked(self, it, _col=0):
        path = it.data(0, PATH_ROLE)
        if not path:
            it.setExpanded(not it.isExpanded()); return
        if not os.path.exists(path):
            QMessageBox.warning(self, "파일 없음",
                                f"연결된 파일을 찾을 수 없습니다.\n{path}\n\n우클릭 → 파일 연결로 다시 지정하세요.")
            self._set_path(it, path); return
        self._open(path)

    def add_item(self, parent, name=None, path=None):
        if name is None:
            title = "하위 항목 추가" if parent else "주제 추가"
            name, ok = QInputDialog.getText(self, title, "이름:")
            name = name.strip()
            if not ok or not name: return None
        it = self._new_item(name, path)
        if parent is None:
            self.tree.addTopLevelItem(it)
        else:
            parent.addChild(it); parent.setExpanded(True)
        self.tree.setCurrentItem(it)
        self.save()
        return it

    def _pick_file(self, it):
        cur = it.data(0, PATH_ROLE)
        start = os.path.dirname(cur) if cur else self._start_dir
        path, _ = QFileDialog.getOpenFileName(self, "연결할 파일", start,
                                              "문서 (*.html *.htm *.txt);;모든 파일 (*)")
        if path:
            self._set_path(it, path); self.save()

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        m = QMenu(self)
        cur = self._current()
        if it is None:
            m.addAction("➕ 주제 추가", lambda: self.add_item(None))
            if cur:
                m.addAction("➕ 지금 파일을 주제로 추가",
                            lambda: self.add_item(None, self._title_of(cur), cur))
        else:
            m.addAction("➕ 하위 항목 추가", lambda: self.add_item(it))
            if cur:
                m.addAction("➕ 지금 파일을 하위 항목으로",
                            lambda: self.add_item(it, self._title_of(cur), cur))
            m.addSeparator()
            m.addAction("✏️ 이름 변경", lambda: self._rename(it))
            m.addAction("📎 파일 연결...", lambda: self._pick_file(it))
            if cur:
                m.addAction("📎 지금 보고 있는 파일 연결", lambda: (self._set_path(it, cur), self.save()))
            if it.data(0, PATH_ROLE):
                m.addAction("⛓ 파일 연결 해제", lambda: (self._set_path(it, None), self.save()))
            m.addSeparator()
            m.addAction("⬆ 위로", lambda: self._move(it, -1))
            m.addAction("⬇ 아래로", lambda: self._move(it, +1))
            m.addSeparator()
            m.addAction("🗑 삭제", lambda: self._delete(it))
        m.exec_(self.tree.viewport().mapToGlobal(pos))
        m.deleteLater()

    @staticmethod
    def _title_of(path):
        n = os.path.splitext(os.path.basename(path))[0]
        return n[:-5] if n.endswith('_main') else n

    def _rename(self, it):
        name, ok = QInputDialog.getText(self, "이름 변경", "이름:", text=it.text(0))
        name = name.strip()
        if ok and name:
            it.setText(0, name); self._set_path(it, it.data(0, PATH_ROLE)); self.save()

    def _siblings(self, it):
        p = it.parent()
        return (p.childCount(), p.indexOfChild(it), p.takeChild, p.insertChild) if p else \
               (self.tree.topLevelItemCount(), self.tree.indexOfTopLevelItem(it),
                self.tree.takeTopLevelItem, self.tree.insertTopLevelItem)

    def _move(self, it, step):
        n, i, take, insert = self._siblings(it)
        j = i + step
        if not 0 <= j < n: return
        exp = it.isExpanded()
        insert(j, take(i))
        it.setExpanded(exp)
        self.tree.setCurrentItem(it)
        self.save()

    def _delete(self, it):
        cnt = self._count(it) - 1
        msg = f"'{it.text(0)}' 항목을 삭제할까요?"
        if cnt: msg += f"\n하위 항목 {cnt}개도 함께 삭제됩니다."
        msg += "\n(연결된 파일 자체는 지워지지 않습니다)"
        if QMessageBox.question(self, "삭제", msg) != QMessageBox.Yes: return
        _, i, take, _ = self._siblings(it)
        take(i)
        self.save()

    def _count(self, it):
        return 1 + sum(self._count(it.child(i)) for i in range(it.childCount()))
