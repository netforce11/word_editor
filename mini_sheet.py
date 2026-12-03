"""
mini_sheet.py — 초간단 계산표 (날짜 우클릭 → 📊 일반 계산표)

- 외부 라이브러리 없음 (PyQt5 + 표준 라이브러리만)
- 셀에 숫자/글자 입력, '='로 시작하면 수식
    예) =A1*B2+3   =SUM(A1:A10)   =PMT(5%/12, 36, -10000000)
- 함수: SUM AVERAGE MIN MAX COUNT ROUND ABS
        PV FV PMT NPER NPV IRR  (엑셀과 같은 부호 규칙)
- 저장: 날짜 메모 파일 옆 'MM.DD_요일.sheet.json' (입력값/수식만)
"""
import json, math, os, re

# ────────────────────────────────────────────────────────────────
#  수식 계산기 (Qt 없이 단독 사용/테스트 가능)
# ────────────────────────────────────────────────────────────────
class FormulaError(Exception):
    pass


_TOKEN = re.compile(r"""
    \s*(?:
      (?P<num>\d+(?:\.\d*)?|\.\d+)
    | (?P<ref>[A-Za-z]+\d+(?::[A-Za-z]+\d+)?)
    | (?P<name>[A-Za-z_][A-Za-z_0-9]*)
    | (?P<op>[-+*/^(),%;])
    )""", re.X)


def col_to_idx(col: str) -> int:
    n = 0
    for ch in col.upper():
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def idx_to_col(i: int) -> str:
    s = ''
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def split_ref(ref: str):
    m = re.fullmatch(r'([A-Za-z]+)(\d+)', ref)
    return int(m.group(2)) - 1, col_to_idx(m.group(1))


def tokenize(src: str):
    pos, out = 0, []
    src = src.rstrip()
    while pos < len(src):
        m = _TOKEN.match(src, pos)
        if not m or m.end() == pos:
            raise FormulaError(f"알 수 없는 문자: {src[pos:pos+5]}")
        pos = m.end()
        kind = m.lastgroup
        val = m.group(kind)
        if kind == 'ref':
            # 'LOG10'처럼 함수 이름 뒤에 '('가 오면 함수로 취급
            if ':' not in val and src[pos:].lstrip().startswith('('):
                kind = 'name'
            else:
                val = val.upper()
        if kind == 'op' and val == ';':
            val = ','
        out.append((kind, val))
    return out


# ── 재무 함수 (엑셀 규칙: 나가는 돈은 음수) ─────────────────────
def _pv(rate, nper, pmt, fv=0, typ=0):
    if rate == 0:
        return -(fv + pmt * nper)
    g = (1 + rate) ** nper
    return -(fv + pmt * (1 + rate * typ) * (g - 1) / rate) / g


def _fv(rate, nper, pmt, pv=0, typ=0):
    if rate == 0:
        return -(pv + pmt * nper)
    g = (1 + rate) ** nper
    return -(pv * g + pmt * (1 + rate * typ) * (g - 1) / rate)


def _pmt(rate, nper, pv, fv=0, typ=0):
    if nper == 0:
        raise FormulaError("NPER가 0")
    if rate == 0:
        return -(pv + fv) / nper
    g = (1 + rate) ** nper
    return -(fv + pv * g) * rate / ((1 + rate * typ) * (g - 1))


def _nper(rate, pmt, pv, fv=0, typ=0):
    if rate == 0:
        if pmt == 0:
            raise FormulaError("PMT가 0")
        return -(pv + fv) / pmt
    k = pmt * (1 + rate * typ) / rate
    try:
        return math.log((k - fv) / (k + pv)) / math.log(1 + rate)
    except (ValueError, ZeroDivisionError):
        raise FormulaError("NPER 계산 불가")


def _npv(rate, values):
    return sum(v / (1 + rate) ** (i + 1) for i, v in enumerate(values))


def _irr(values, guess=0.1):
    if not (any(v > 0 for v in values) and any(v < 0 for v in values)):
        raise FormulaError("IRR: 양수/음수 현금흐름이 모두 필요")
    f = lambda r: sum(v / (1 + r) ** i for i, v in enumerate(values))
    df = lambda r: sum(-i * v / (1 + r) ** (i + 1) for i, v in enumerate(values))
    r = guess
    for _ in range(100):                      # 뉴턴법
        try:
            d = df(r)
            if d == 0:
                break
            nr = r - f(r) / d
        except (ZeroDivisionError, OverflowError):
            break
        if nr <= -1:
            break
        if abs(nr - r) < 1e-10:
            return nr
        r = nr
    lo, hi = -0.9999, 10.0                    # 실패 시 이분법
    flo, fhi = f(lo), f(hi)
    if flo * fhi > 0:
        raise FormulaError("IRR 수렴 실패")
    for _ in range(300):
        mid = (lo + hi) / 2
        fm = f(mid)
        if abs(fm) < 1e-10:
            return mid
        if flo * fm < 0:
            hi = mid
        else:
            lo, flo = mid, fm
    return (lo + hi) / 2


def _nums(args):
    """인자(스칼라/범위)를 평탄화하고 숫자만 남김"""
    out = []
    for a in args:
        if isinstance(a, list):
            out.extend(v for v in a if isinstance(v, (int, float)))
        elif isinstance(a, (int, float)):
            out.append(a)
    return out


def _scalars(args, name, lo, hi):
    if not (lo <= len(args) <= hi):
        raise FormulaError(f"{name}: 인자 개수 오류")
    out = []
    for a in args:
        if isinstance(a, list):
            if len(a) != 1:
                raise FormulaError(f"{name}: 범위 대신 값이 필요")
            a = a[0]
        if a is None:
            a = 0
        if not isinstance(a, (int, float)):
            raise FormulaError(f"{name}: 숫자가 아님")
        out.append(float(a))
    return out


def _avg(args):
    v = _nums(args)
    if not v:
        raise FormulaError("AVERAGE: 숫자 없음")
    return sum(v) / len(v)


FUNCS = {
    'SUM':     lambda a: sum(_nums(a)),
    'AVERAGE': _avg,
    'AVG':     _avg,
    'MIN':     lambda a: min(_nums(a) or [0]),
    'MAX':     lambda a: max(_nums(a) or [0]),
    'COUNT':   lambda a: len(_nums(a)),
    'ABS':     lambda a: abs(*_scalars(a, 'ABS', 1, 1)),
    'ROUND':   lambda a: round(*(lambda x, d=0: (x, int(d)))(*_scalars(a, 'ROUND', 1, 2))),
    'PV':      lambda a: _pv(*_scalars(a, 'PV', 3, 5)),
    'FV':      lambda a: _fv(*_scalars(a, 'FV', 3, 5)),
    'PMT':     lambda a: _pmt(*_scalars(a, 'PMT', 3, 5)),
    'NPER':    lambda a: _nper(*_scalars(a, 'NPER', 3, 5)),
    'NPV':     lambda a: _npv(_scalars(a[:1], 'NPV', 1, 1)[0], _nums(a[1:])),
    'IRR':     lambda a: _irr(_nums(a[:1]), *_scalars(a[1:], 'IRR', 0, 1)),
}


class Sheet:
    """셀 원본(raw) 문자열 저장 + 재계산"""

    def __init__(self, cells=None):
        self.cells = dict(cells or {})    # {'A1': '=SUM(B1:B3)'}
        self._cache, self._busy = {}, set()

    def set(self, ref, raw):
        raw = (raw or '').strip()
        if raw:
            self.cells[ref] = raw
        else:
            self.cells.pop(ref, None)
        self._cache.clear()

    def value(self, ref):
        """계산된 값: float | str | None, 오류 시 '#오류' 문자열"""
        if ref in self._cache:
            return self._cache[ref]
        if ref in self._busy:
            raise FormulaError("순환 참조")
        raw = self.cells.get(ref)
        if raw is None:
            v = None
        elif raw.startswith('='):
            self._busy.add(ref)
            try:
                v = _Parser(self, raw[1:]).parse()
                if isinstance(v, list):
                    raise FormulaError("범위는 함수 안에서만")
                if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                    raise FormulaError("계산 불가")
            except FormulaError as e:
                v = f"#오류: {e}"
            except ZeroDivisionError:
                v = "#오류: 0으로 나눔"
            except (OverflowError, ValueError, TypeError):
                v = "#오류: 계산 불가"
            finally:
                self._busy.discard(ref)
        else:
            v = _to_number(raw)
        self._cache[ref] = v
        return v

    def range_values(self, a, b):
        r1, c1 = split_ref(a)
        r2, c2 = split_ref(b)
        out = []
        for r in range(min(r1, r2), max(r1, r2) + 1):
            for c in range(min(c1, c2), max(c1, c2) + 1):
                out.append(self.value(f"{idx_to_col(c)}{r + 1}"))
        return out


def _to_number(raw):
    s = raw.replace(',', '').strip()
    pct = s.endswith('%')
    if pct:
        s = s[:-1]
    try:
        n = float(s)
    except ValueError:
        return raw
    return n / 100 if pct else n


class _Parser:
    """
    expr  := term (('+'|'-') term)*
    term  := power (('*'|'/') power)*
    power := unary ('^' power)?
    unary := ('-'|'+') unary | post
    post  := atom '%'?
    atom  := num | ref | range | NAME '(' args ')' | '(' expr ')'
    """

    def __init__(self, sheet, src):
        self.sheet, self.toks, self.i = sheet, tokenize(src), 0

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def take(self, val=None):
        k, v = self.peek()
        if k is None or (val is not None and v != val):
            raise FormulaError(f"'{val}' 필요" if val else "수식이 끝남")
        self.i += 1
        return k, v

    def parse(self):
        if not self.toks:
            raise FormulaError("빈 수식")
        v = self.expr()
        if self.i != len(self.toks):
            raise FormulaError(f"예상치 못한 '{self.peek()[1]}'")
        return v

    @staticmethod
    def num(v):
        if isinstance(v, list):
            if len(v) != 1:
                raise FormulaError("범위는 함수 안에서만")
            v = v[0]
        if v is None:
            return 0.0
        if isinstance(v, str):
            raise FormulaError("숫자가 아닌 셀" if not v.startswith("#") else v[4:].strip())
        return v

    def expr(self):
        v = self.term()
        while self.peek()[1] in ('+', '-'):
            op = self.take()[1]
            r = self.term()
            v = self.num(v) + self.num(r) if op == '+' else self.num(v) - self.num(r)
        return v

    def term(self):
        v = self.power()
        while self.peek()[1] in ('*', '/'):
            op = self.take()[1]
            r = self.power()
            v = self.num(v) * self.num(r) if op == '*' else self.num(v) / self.num(r)
        return v

    def power(self):
        v = self.unary()
        if self.peek()[1] == '^':
            self.take()
            v = self.num(v) ** self.num(self.power())
        return v

    def unary(self):
        if self.peek()[1] in ('-', '+'):
            op = self.take()[1]
            v = self.num(self.unary())
            return -v if op == '-' else v
        return self.post()

    def post(self):
        v = self.atom()
        while self.peek()[1] == '%':
            self.take()
            v = self.num(v) / 100
        return v

    def atom(self):
        k, v = self.take()
        if k == 'num':
            return float(v)
        if k == 'ref':
            if ':' in v:
                return self.sheet.range_values(*v.split(':'))
            return self.sheet.value(v)
        if k == 'name':
            fn = FUNCS.get(v.upper())
            if fn is None:
                raise FormulaError(f"없는 함수: {v}")
            self.take('(')
            args = []
            if self.peek()[1] != ')':
                args.append(self.expr())
                while self.peek()[1] == ',':
                    self.take()
                    args.append(self.expr())
            self.take(')')
            return float(fn(args))
        if v == '(':
            r = self.expr()
            self.take(')')
            return r
        raise FormulaError(f"예상치 못한 '{v}'")


def fmt_value(v):
    if v is None:
        return ''
    if isinstance(v, str):
        return v
    if v == int(v) and abs(v) < 1e15:
        return f"{int(v):,}"
    return f"{v:,.4f}".rstrip('0').rstrip('.')


# ────────────────────────────────────────────────────────────────
#  Qt 창
# ────────────────────────────────────────────────────────────────
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QKeySequence, QColor
from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                             QTableWidget, QTableWidgetItem, QStyledItemDelegate,
                             QPushButton, QApplication, QAbstractItemView)

ROWS, COLS = 30, 10
RAW = Qt.UserRole


class _RawDelegate(QStyledItemDelegate):
    """편집할 때는 수식 원본을, 평소엔 계산값을 보여줌"""

    def setEditorData(self, editor, index):
        editor.setText(index.data(RAW) or '')

    def setModelData(self, editor, model, index):
        model.setData(index, editor.text(), RAW)


class MiniSheetDialog(QDialog):
    def __init__(self, parent, path, title, on_saved=None):
        super().__init__(parent)
        self.path, self.on_saved = path, on_saved
        self.setWindowTitle(f"📊 계산표 — {title}")
        self.resize(760, 480)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self._updating = False
        self.sheet = Sheet(self._load())

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        self.lbl_cell = QLabel()
        self.lbl_cell.setStyleSheet("font-family:Consolas,monospace;color:#333;padding:2px;")
        self.lbl_cell.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.lbl_cell)

        self.table = QTableWidget(ROWS, COLS)
        self.table.setHorizontalHeaderLabels([idx_to_col(c) for c in range(COLS)])
        self.table.setItemDelegate(_RawDelegate(self.table))
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked |
                                   QAbstractItemView.EditKeyPressed |
                                   QAbstractItemView.AnyKeyPressed)
        for c in range(COLS):
            self.table.setColumnWidth(c, 90)
        self.table.verticalHeader().setDefaultSectionSize(22)
        lay.addWidget(self.table)

        bottom = QHBoxLayout()
        help_ = QLabel("수식은 '='로 시작 · SUM AVERAGE MIN MAX COUNT ROUND ABS · "
                       "PV FV PMT NPER NPV IRR")
        help_.setStyleSheet("color:#777;font-size:11px;")
        self.lbl_saved = QLabel("")
        self.lbl_saved.setStyleSheet("color:#0f9d58;font-size:11px;")
        btn_close = QPushButton("닫기")
        btn_close.clicked.connect(self.close)
        bottom.addWidget(help_)
        bottom.addStretch()
        bottom.addWidget(self.lbl_saved)
        bottom.addWidget(btn_close)
        lay.addLayout(bottom)

        self._fill()
        self.table.itemChanged.connect(self._on_changed)
        self.table.currentCellChanged.connect(lambda *_: self._show_current())
        self._show_current()
        if not self.path:
            self.lbl_saved.setText("⚠ 날짜가 선택되지 않아 저장되지 않습니다")

    # ── 데이터 ─────────────────────────────────────────────────
    def _load(self):
        if self.path and os.path.exists(self.path):
            try:
                with open(self.path, encoding='utf-8') as f:
                    return json.load(f).get('cells', {})
            except Exception:
                pass
        return {}

    def _save(self):
        if not self.path:
            return
        try:
            if self.sheet.cells:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(self.path, 'w', encoding='utf-8') as f:
                    json.dump({'cells': self.sheet.cells}, f, ensure_ascii=False, indent=1)
            elif os.path.exists(self.path):
                os.remove(self.path)          # 비우면 파일도 정리
            self.lbl_saved.setText("저장됨 ✓")
            if self.on_saved:
                self.on_saved()
        except Exception as e:
            self.lbl_saved.setText(f"저장 오류: {e}")

    # ── 화면 ───────────────────────────────────────────────────
    def _fill(self):
        self._updating = True
        for r in range(ROWS):
            for c in range(COLS):
                ref = f"{idx_to_col(c)}{r + 1}"
                it = self.table.item(r, c)
                if it is None:
                    it = QTableWidgetItem()
                    self.table.setItem(r, c, it)
                raw = self.sheet.cells.get(ref, '')
                v = self.sheet.value(ref) if raw else None
                it.setData(RAW, raw)
                it.setText(fmt_value(v))
                is_num = isinstance(v, (int, float))
                it.setTextAlignment((Qt.AlignRight if is_num else Qt.AlignLeft) | Qt.AlignVCenter)
                err = isinstance(v, str) and v.startswith('#오류')
                it.setForeground(QColor('#c62828') if err else
                                 QColor('#1a56db') if raw.startswith('=') else QColor('#000'))
                it.setToolTip(raw if raw.startswith('=') or err else '')
        self._updating = False

    def _on_changed(self, item):
        if self._updating:
            return
        ref = f"{idx_to_col(item.column())}{item.row() + 1}"
        self.sheet.set(ref, item.data(RAW))
        self._fill()
        self._show_current()
        self._save()

    def _show_current(self):
        r, c = self.table.currentRow(), self.table.currentColumn()
        if r < 0 or c < 0:
            self.lbl_cell.setText("")
            return
        ref = f"{idx_to_col(c)}{r + 1}"
        self.lbl_cell.setText(f"{ref}:  {self.sheet.cells.get(ref, '')}")

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and \
                self.table.state() != QAbstractItemView.EditingState:
            changed = False
            for it in self.table.selectedItems():
                ref = f"{idx_to_col(it.column())}{it.row() + 1}"
                if ref in self.sheet.cells:
                    self.sheet.set(ref, '')
                    changed = True
            if changed:
                self._fill(); self._show_current(); self._save()
            return
        if e.matches(QKeySequence.Copy):
            self._copy()
            return
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            return                                    # Enter로 창이 닫히지 않게
        super().keyPressEvent(e)

    def _copy(self):
        """선택 영역의 계산값을 탭 구분 텍스트로 복사 (엑셀/메모 붙여넣기용)"""
        rng = self.table.selectedRanges()
        if not rng:
            return
        rg = rng[0]
        lines = []
        for r in range(rg.topRow(), rg.bottomRow() + 1):
            lines.append('\t'.join(self.table.item(r, c).text()
                                   for c in range(rg.leftColumn(), rg.rightColumn() + 1)))
        QApplication.clipboard().setText('\n'.join(lines))


def sheet_path_for(memo_path):
    """'.../12.02_월요일.html' → '.../12.02_월요일.sheet.json'"""
    if not memo_path:
        return None
    return os.path.splitext(memo_path)[0] + '.sheet.json'
