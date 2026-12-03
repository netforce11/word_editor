"""
mini_sheet.py — 초간단 계산표 (날짜 우클릭 → 오른쪽 메모 아래에 표 표시)

- 외부 라이브러리 없음 (PyQt5 + 표준 라이브러리만)
- 셀에 숫자/글자 입력, '='로 시작하면 수식
    예) =A1*B2+3   =SUM(A1:A10)   =PMT(5%/12, 36, -10000000)
- 함수: SUM AVERAGE MIN MAX COUNT ROUND ABS
        PV FV PMT NPER NPV IRR  (엑셀과 같은 부호 규칙)
- 옵션 매수 양식: 콜 매수 / 풋 매수 / 콜 스프레드 / 풋 스프레드
  (노란 칸 입력 → 파란 칸 목표 매도·예상 손익 등 자동 계산)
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
#  옵션 매수 양식 (엑셀처럼 라벨 / 입력칸 / 수식칸)
# ────────────────────────────────────────────────────────────────
OPTION_STRATEGIES = ["콜 매수", "풋 매수", "콜 스프레드", "풋 스프레드"]


def option_template(strategy, top):
    """
    top(0부터) 행부터 옵션 매수 양식을 만든다.
    반환: (cells, styles) — styles: 'title' | 'input' | 'calc'
    목표 매도 = 순 프리미엄 × (1+목표 수익률)  (스프레드는 행사가 폭이 상한)
    예상 손익 = (목표 매도 − 순 프리미엄) × 수량 × 승수 − 수수료
    """
    spread = '스프레드' in strategy
    call = strategy.startswith('콜')
    rows = [("title", f"📈 옵션 매수 — {strategy}", None, None)]
    rows += [
        ("input", "매수 행사가",   "",       "pt"),
        ("input", "매수 프리미엄", "",       "pt"),
    ]
    if spread:
        rows += [
            ("input", "매도 행사가",   "",   "pt"),
            ("input", "매도 프리미엄", "",   "pt"),
        ]
    rows += [
        ("input", "수량",          "1",      "계약"),
        ("input", "목표 수익률",   "50%",    ""),
        ("input", "수수료",        "0",      "원 (왕복 합계)"),
        ("input", "거래승수",      "250000", "원/pt"),
    ]
    # 행 번호(엑셀식 1부터) 계산
    pos = {label: top + i + 1 for i, (_, label, _, _) in enumerate(rows)}
    B = lambda label: f"B{pos[label]}"
    net = f"{B('매수 프리미엄')}-{B('매도 프리미엄')}" if spread else B('매수 프리미엄')
    calc = [("calc", "순 프리미엄", f"={net}", "pt")]
    pos["순 프리미엄"] = top + len(rows) + 1
    if spread:
        width = f"ABS({B('매도 행사가')}-{B('매수 행사가')})"
        tgt = f"=MIN({B('순 프리미엄')}*(1+{B('목표 수익률')}),{width})"
    else:
        tgt = f"={B('순 프리미엄')}*(1+{B('목표 수익률')})"
    calc.append(("calc", "목표 매도", tgt, "pt"))
    pos["목표 매도"] = pos["순 프리미엄"] + 1
    unit = f"{B('수량')}*{B('거래승수')}"
    calc += [
        ("calc", "예상 손익",
         f"=({B('목표 매도')}-{B('순 프리미엄')})*{unit}-{B('수수료')}", "원"),
        ("calc", "손익분기점",
         f"={B('매수 행사가')}{'+' if call else '-'}{B('순 프리미엄')}", "pt"),
        ("calc", "최대 손실", f"=-({B('순 프리미엄')}*{unit}+{B('수수료')})", "원"),
    ]
    if spread:
        calc.append(("calc", "최대 이익",
                     f"=({width}-{B('순 프리미엄')})*{unit}-{B('수수료')}", "원"))
    cells, styles = {}, {}
    for i, (st, label, val, note) in enumerate(rows + calc):
        r = top + i + 1
        cells[f"A{r}"] = label
        styles[f"A{r}"] = 'title' if st == 'title' else 'label'
        if val:
            cells[f"B{r}"] = val
        if st != 'title':
            styles[f"B{r}"] = st
        if note:
            cells[f"C{r}"] = note
            styles[f"C{r}"] = 'note'
    return cells, styles


# ────────────────────────────────────────────────────────────────
#  Qt 위젯 (오른쪽 메모 패널 안에 표시)
# ────────────────────────────────────────────────────────────────
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QKeySequence, QColor, QFont
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QShortcut,
                             QTableWidget, QTableWidgetItem, QStyledItemDelegate,
                             QPushButton, QApplication, QAbstractItemView, QMessageBox)

ROWS, COLS = 40, 8
RAW = Qt.UserRole
STYLE_BG = {'input': '#fff8d6', 'calc': '#eef4ff', 'title': '#e8f5e9'}


class _RawDelegate(QStyledItemDelegate):
    """편집할 때는 수식 원본을, 평소엔 계산값을 보여줌"""

    def setEditorData(self, editor, index):
        editor.setText(index.data(RAW) or '')

    def setModelData(self, editor, model, index):
        model.setData(index, editor.text(), RAW)


class MiniSheetWidget(QWidget):
    """날짜별 계산표. load(path, title)로 날짜 전환, 입력할 때마다 자동 저장."""

    def __init__(self, on_saved=None, on_close=None):
        super().__init__()
        self.on_saved, self.on_close = on_saved, on_close
        self.path = None
        self.sheet, self.styles = Sheet(), {}
        self._updating = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(0)

        hdr = QWidget(); hdr.setStyleSheet("background:#1a73e8;"); hdr.setFixedHeight(28)
        hl = QHBoxLayout(hdr); hl.setContentsMargins(10, 0, 6, 0)
        self.lbl_title = QLabel("📊 계산표")
        self.lbl_title.setStyleSheet("color:#fff;font-weight:700;font-size:12px;")
        self.lbl_saved = QLabel(""); self.lbl_saved.setStyleSheet("color:#cfe0ff;font-size:11px;")
        bss = ("QPushButton{border:1px solid #fff;border-radius:4px;color:#fff;"
               "background:transparent;font-size:11px;padding:0 8px;}"
               "QPushButton:hover{background:rgba(255,255,255,0.15);}")
        btn_del = QPushButton("🗑 삭제"); btn_del.setFixedHeight(20); btn_del.setStyleSheet(bss)
        btn_del.clicked.connect(self._delete_all)
        btn_hide = QPushButton("✕ 닫기"); btn_hide.setFixedHeight(20); btn_hide.setStyleSheet(bss)
        btn_hide.clicked.connect(self._hide)
        hl.addWidget(self.lbl_title); hl.addStretch(); hl.addWidget(self.lbl_saved)
        hl.addSpacing(6); hl.addWidget(btn_del); hl.addWidget(btn_hide)
        lay.addWidget(hdr)

        self.lbl_cell = QLabel()
        self.lbl_cell.setStyleSheet("font-family:Consolas,monospace;color:#333;padding:2px 6px;"
                                    "background:#fafafa;border-bottom:1px solid #e0e0e0;")
        self.lbl_cell.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.lbl_cell)

        self.table = QTableWidget(ROWS, COLS)
        self.table.setHorizontalHeaderLabels([idx_to_col(c) for c in range(COLS)])
        self.table.setItemDelegate(_RawDelegate(self.table))
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked |
                                   QAbstractItemView.EditKeyPressed |
                                   QAbstractItemView.AnyKeyPressed)
        self.table.setColumnWidth(0, 130)
        for c in range(1, COLS):
            self.table.setColumnWidth(c, 110 if c == 2 else 90)
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.installEventFilter(self)
        sc = QShortcut(QKeySequence.Copy, self.table); sc.setContext(Qt.WidgetShortcut)
        sc.activated.connect(self._copy)
        lay.addWidget(self.table)

        for r in range(ROWS):
            for c in range(COLS):
                self.table.setItem(r, c, QTableWidgetItem())
        self.table.itemChanged.connect(self._on_changed)
        self.table.currentCellChanged.connect(lambda *_: self._show_current())

    # ── 날짜 전환 / 저장 ───────────────────────────────────────
    def load(self, path, title):
        self.path = path
        self.lbl_title.setText(f"📊 {title} 계산표")
        cells, styles = {}, {}
        if path and os.path.exists(path):
            try:
                with open(path, encoding='utf-8') as f:
                    d = json.load(f)
                cells, styles = d.get('cells', {}), d.get('styles', {})
            except Exception:
                pass
        self.sheet, self.styles = Sheet(cells), dict(styles)
        self.lbl_saved.setText("" if path else "⚠ 파일 저장 전이라 보관되지 않음")
        self._fill(); self._show_current()

    def has_data(self):
        return bool(self.sheet.cells)

    def _save(self):
        if not self.path:
            return
        try:
            if self.sheet.cells:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                styles = {k: v for k, v in self.styles.items() if k in self.sheet.cells
                          or v == 'input'}
                with open(self.path, 'w', encoding='utf-8') as f:
                    json.dump({'cells': self.sheet.cells, 'styles': styles},
                              f, ensure_ascii=False, indent=1)
            elif os.path.exists(self.path):
                os.remove(self.path)          # 비우면 파일도 정리 → 날짜 표시도 사라짐
            self.lbl_saved.setText("저장됨 ✓")
            if self.on_saved:
                self.on_saved()
        except Exception as e:
            self.lbl_saved.setText(f"저장 오류: {e}")

    # ── 양식 삽입 ──────────────────────────────────────────────
    def insert_option_form(self, strategy):
        """기존 내용 아래(한 줄 띄우고)에 옵션 매수 양식 추가"""
        used = [split_ref(k)[0] for k in self.sheet.cells]
        top = (max(used) + 2) if used else 0
        cells, styles = option_template(strategy, top)
        for k, v in cells.items():
            self.sheet.set(k, v)
        self.styles.update(styles)
        self._fill()
        first_input = next(k for k, s in styles.items() if s == 'input')
        r, c = split_ref(first_input)
        self.table.setCurrentCell(r, c)
        self.table.scrollToItem(self.table.item(r, c))
        self.table.setFocus()
        self._save()

    # ── 화면 ───────────────────────────────────────────────────
    def _fill(self):
        self._updating = True
        need = max([split_ref(k)[0] for k in self.sheet.cells] + [ROWS - 1]) + 1
        if need > self.table.rowCount():
            old = self.table.rowCount()
            self.table.setRowCount(need + 10)
            for r in range(old, need + 10):
                for c in range(COLS):
                    self.table.setItem(r, c, QTableWidgetItem())
        bold = QFont(); bold.setBold(True)
        for r in range(self.table.rowCount()):
            for c in range(COLS):
                ref = f"{idx_to_col(c)}{r + 1}"
                it = self.table.item(r, c)
                raw = self.sheet.cells.get(ref, '')
                v = self.sheet.value(ref) if raw else None
                st = self.styles.get(ref)
                it.setData(RAW, raw)
                pct = raw.endswith('%') and not raw.startswith('=') and isinstance(v, float)
                it.setText(raw if pct else fmt_value(v))     # 50% 는 그대로 50% 로 표시
                is_num = isinstance(v, (int, float))
                it.setTextAlignment((Qt.AlignRight if is_num else Qt.AlignLeft) | Qt.AlignVCenter)
                err = isinstance(v, str) and v.startswith('#오류')
                color = '#c62828' if err else '#1a56db' if raw.startswith('=') else \
                        '#888' if st == 'note' else '#000'
                if st == 'calc' and is_num and ref.startswith('B'):
                    label = self.sheet.cells.get(f"A{r + 1}", '')
                    if label in ('예상 손익', '최대 손실', '최대 이익') and v:
                        color = '#c62828' if v > 0 else '#1565c0'   # 이익 빨강 / 손실 파랑
                it.setForeground(QColor(color))
                it.setBackground(QColor(STYLE_BG[st]) if st in STYLE_BG else QColor(0, 0, 0, 0))
                it.setFont(bold if st in ('title', 'calc') else QFont())
                it.setToolTip(raw if raw.startswith('=') or err else '')
        self._updating = False

    def _on_changed(self, item):
        if self._updating:
            return
        ref = f"{idx_to_col(item.column())}{item.row() + 1}"
        self.sheet.set(ref, item.data(RAW))
        self._fill(); self._show_current(); self._save()

    def _show_current(self):
        r, c = self.table.currentRow(), self.table.currentColumn()
        if r < 0 or c < 0:
            self.lbl_cell.setText(" ")
            return
        ref = f"{idx_to_col(c)}{r + 1}"
        self.lbl_cell.setText(f"{ref}:  {self.sheet.cells.get(ref, '')}")

    def eventFilter(self, obj, e):
        if obj is self.table and e.type() == e.KeyPress and \
                e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and \
                self.table.state() != QAbstractItemView.EditingState:
            changed = False
            for it in self.table.selectedItems():
                ref = f"{idx_to_col(it.column())}{it.row() + 1}"
                if ref in self.sheet.cells:
                    self.sheet.set(ref, ''); changed = True
            if changed:
                self._fill(); self._show_current(); self._save()
            return True
        return super().eventFilter(obj, e)

    def _copy(self):
        """선택 영역의 계산값을 탭 구분 텍스트로 복사 (엑셀/메모 붙여넣기용)"""
        rng = self.table.selectedRanges()
        if not rng:
            return
        rg = rng[0]
        lines = ['\t'.join(self.table.item(r, c).text()
                           for c in range(rg.leftColumn(), rg.rightColumn() + 1))
                 for r in range(rg.topRow(), rg.bottomRow() + 1)]
        QApplication.clipboard().setText('\n'.join(lines))

    def _delete_all(self):
        if not self.sheet.cells:
            self._hide(); return
        if QMessageBox.question(self, "계산표 삭제", "이 날짜의 계산표를 모두 지울까요?") \
                != QMessageBox.Yes:
            return
        self.sheet, self.styles = Sheet(), {}
        self._fill(); self._save(); self._hide()

    def _hide(self):
        self.hide()
        if self.on_close:
            self.on_close()


def sheet_path_for(memo_path):
    """'.../12.02_월요일.html' → '.../12.02_월요일.sheet.json'"""
    if not memo_path:
        return None
    return os.path.splitext(memo_path)[0] + '.sheet.json'
