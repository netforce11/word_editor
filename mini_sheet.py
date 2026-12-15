"""
mini_sheet.py — 초간단 계산표 (날짜 우클릭 → 오른쪽 메모 아래에 표 표시)

- 외부 라이브러리 없음 (PyQt5 + 표준 라이브러리만)
- 셀에 숫자/글자 입력, '='로 시작하면 수식
    예) =A1*B2+3   =SUM(A1:A10)   =PMT(5%/12, 36, -10000000)
- 함수: SUM AVERAGE MIN MAX COUNT ROUND ABS
        PV FV PMT NPER NPV IRR  (엑셀과 같은 부호 규칙)
- 옵션 매수 양식: 콜 매수 / 풋 매수 / 콜 스프레드 / 풋 스프레드
  (노란 칸 입력 → 파란 칸 목표 매도·예상 손익 등 자동 계산)
- 시트 3장(Sheet1~3, ＋로 추가), ◫ 나란히 보기로 두 시트를 좌/우에 함께 표시
- 셀 병합: 여러 칸 선택 → 우클릭 '셀 병합' (왼쪽 위 칸 내용만 남음) / '셀 병합 해제'
- 저장: 날짜 메모 파일 옆 'MM.DD_요일.sheet.json' (시트별 입력값/수식, 병합 범위)
"""
import csv, html, io, json, math, os, re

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


# 수식 안의 셀 주소(A1, B2:C5). 함수 이름(LOG10( 등)과 단어 중간은 제외.
_FORMULA_REF = re.compile(r'(?<![A-Za-z0-9_.])([A-Za-z]{1,3}\d+)(?::([A-Za-z]{1,3}\d+))?'
                          r'(?![A-Za-z0-9_(:])')


def formula_refs(text):
    """'=A1+SUM(B2:C3)' → [(start, end, 'A1', (r1, c1, r2, c2)), ...] (편집 중 하이라이트용)"""
    if not text.startswith('='):
        return []
    out = []
    for m in _FORMULA_REF.finditer(text):
        (r1, c1) = split_ref(m.group(1))
        (r2, c2) = split_ref(m.group(2)) if m.group(2) else (r1, c1)
        r1, r2 = sorted((r1, r2)); c1, c2 = sorted((c1, c2))
        if r1 < 0:                                   # A0 같은 잘못된 주소
            continue
        out.append((m.start(), m.end(), m.group(0).upper(), (r1, c1, r2, c2)))
    return out


def ref_slot_ok(text, pos):
    """커서 위치에 셀 주소를 끼워 넣을 수 있나? ('=' '+' '(' ',' ':' 등 바로 뒤)"""
    if not text.startswith('='):
        return False
    before = text[:pos].rstrip()
    after = text[pos:].lstrip()
    return bool(before) and before[-1] in '=+-*/^(,;:<>&' and \
        (not after or after[0] in ')+-*/^,;<>&%')


def tokenize(src: str):
    pos, out = 0, []
    src = src.rstrip()
    while pos < len(src):
        m = _TOKEN.match(src, pos)
        if not m or m.end() == pos:
            if src.startswith('#REF', pos):
                raise FormulaError("#REF 지워진 칸 참조")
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
            r = fn(args)
            return float(r) if isinstance(r, (int, float)) else r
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


def selection_stats(sheet, boxes):
    """선택 영역 요약 (엑셀 오른쪽 아래처럼).
    boxes: [(top, left, bottom, right), ...] — Ctrl+클릭으로 겹쳐도 한 칸은 한 번만 셈.
    반환: (개수, 숫자 개수, 합계) — 개수는 비어 있지 않은 칸, 합계는 숫자 칸만 (오류·글자는 제외).
    칸 전체를 훑지 않고 내용이 있는 칸만 보므로 열 전체를 선택해도 가볍다."""
    count = nums = 0
    total = 0.0
    for ref in sheet.cells:
        r, c = split_ref(ref)
        if not any(t <= r <= b and l <= c <= rt for t, l, b, rt in boxes):
            continue
        v = sheet.value(ref)
        if v is None or v == '':
            continue
        count += 1
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            nums += 1
            total += v
    return count, nums, total


def stats_text(count, nums, total):
    """상태 표시 문구: '평균: 2  개수: 3  합계: 6' (숫자가 없으면 개수만)"""
    if count == 0:
        return ''
    if nums == 0:
        return f"개수: {count}"
    return f"평균: {fmt_value(total / nums)}    개수: {count}    합계: {fmt_value(total)}"


# ────────────────────────────────────────────────────────────────
#  옵션 매수 양식 (엑셀처럼 라벨 / 입력칸 / 수식칸)
# ────────────────────────────────────────────────────────────────
OPTION_STRATEGIES = ["콜 매수", "풋 매수", "콜 스프레드", "풋 스프레드"]
BROKERS = ["IBKR Tiered", "IBKR Fixed", "Tradier Pro"]

# 수수료 표 (IBKR Pro vs Tradier 비교 문서 기준, 계약당 USD)
#   IBKR Tiered : 프리미엄 <$0.05 → $0.25 / <$0.10 → $0.50 / 그 이상 → $0.65, 주문당 최소 $1.00
#   IBKR Fixed  : $0.65, 주문당 최소 $1.00
#   Tradier Pro : ETF 옵션 $0, 지수(SPX·XSP) $0.35, 주문당 최소 없음
#   거래소·청산 비용(근사): IBKR $0.05, Tradier $0.10, 지수 추가 SPX $0.60 / XSP $0.04
PASS_BASE = {'tiered': 0.05, 'fixed': 0.05, 'tradier': 0.10}
INDEX_EXTRA = {'SPX': 0.60, 'XSP': 0.04}


def _broker_kind(b):
    b = str(b or '').lower()
    if 'tradier' in b or '트레이디어' in b:
        return 'tradier'
    if 'fix' in b or '고정' in b:
        return 'fixed'
    return 'tiered'


def _product_kind(p):
    p = str(p or '').upper()
    for k in INDEX_EXTRA:
        if k in p:
            return k
    return 'ETF'


def option_fee(broker, product, premium, qty):
    """한 다리(leg), 한 번 체결(진입 또는 청산)의 수수료 합계 (USD)"""
    if qty <= 0:
        return 0.0
    bk, pk = _broker_kind(broker), _product_kind(product)
    if bk == 'tiered':
        rate = 0.25 if premium < 0.05 else 0.50 if premium < 0.10 else 0.65
        comm = max(rate * qty, 1.00)
    elif bk == 'fixed':
        comm = max(0.65 * qty, 1.00)
    else:
        comm = (0.35 if pk != 'ETF' else 0.0) * qty
    passthru = (PASS_BASE[bk] + INDEX_EXTRA.get(pk, 0.0)) * qty
    return comm + passthru


def _optfee_args(a):
    if len(a) != 4:
        raise FormulaError("OPTFEE(브로커, 상품, 프리미엄, 수량)")
    vals = []
    for x in a:
        if isinstance(x, list):
            x = x[0] if x else None
        vals.append(x)
    b, p, prem, q = vals
    prem, q = _Parser.num(prem), _Parser.num(q)
    return b, p, prem, q


FUNCS['OPTFEE'] = lambda a: option_fee(*_optfee_args(a))


def option_warnings(lang, broker, product, qty, ratio, buy_prem, sell_prem=None):
    """수수료/배정 경고 문장 목록. 앞 글자: 🔴 빨강 / 🟠 주황 / 🟡 노랑"""
    en = bool(lang)
    bk, pk = _broker_kind(broker), _product_kind(product)
    out = []
    if ratio > 0.10:
        out.append(f"🔴 Fee ratio {ratio*100:.1f}% > 10% — recheck cost vs. profit" if en else
                   f"🔴 수수료 비중 {ratio*100:.1f}% (10% 초과) — 비용 대비 수익 재검토 권장")
    if bk in ('tiered', 'fixed') and qty > 0:
        legs = [p for p in (buy_prem, sell_prem) if p is not None]
        for p in legs:
            rate = 0.65 if bk == 'fixed' else 0.25 if p < 0.05 else 0.50 if p < 0.10 else 0.65
            if rate * qty < 1.00:
                need = int(-(-1.00 // rate))
                out.append(
                    f"🟠 IBKR $1.00 minimum per order applies (${rate*qty:.2f} → $1.00); use {need}+ contracts"
                    if en else
                    f"🟠 주문당 최소 수수료 $1.00 적용 (계산값 ${rate*qty:.2f} → $1.00), {need}계약 이상이면 해제")
                break
    if bk == 'tiered' and any(p is not None and 0 < p < 0.05 for p in (buy_prem, sell_prem)):
        out.append("🟡 Premium < $0.05: $0.25 minimum commission tier (fee share rises)" if en else
                   "🟡 프리미엄 $0.05 미만: 최저 커미션 $0.25 고정 구간 (수수료 비중 상승)")
    if sell_prem is not None and pk == 'ETF' and 0 < sell_prem <= 0.10:
        out.append("🟠 SPY short leg ≤ $0.10: early assignment risk (esp. near ex-dividend)" if en else
                   "🟠 SPY 매도 다리 $0.10 이하: 조기 배정 위험 (배당락 임박 시 특히 주의)")
    if not out:
        out.append("✅ No fee warnings" if en else "✅ 수수료 경고 없음")
    return "\n".join(out)


def _optwarn_args(a):
    if not 6 <= len(a) <= 7:
        raise FormulaError("OPTWARN(언어, 브로커, 상품, 수량, 수수료비중, 매수프리미엄[, 매도프리미엄])")
    v = [x[0] if isinstance(x, list) and x else x for x in a]
    num = _Parser.num
    return [num(v[0]), v[1], v[2], num(v[3]), num(v[4]), num(v[5])] + ([num(v[6])] if len(v) == 7 else [])


FUNCS['OPTWARN'] = lambda a: option_warnings(*_optwarn_args(a))


FEE_NOTES_KO = [
    "[수수료 적용 방식]",
    "· IBKR Tiered: 계약당 프리미엄 $0.05 미만 $0.25 / $0.05~0.10 $0.50 / $0.10 이상 $0.65, 주문당 최소 $1.00",
    "· IBKR Fixed: 계약당 $0.65, 주문당 최소 $1.00",
    "· Tradier Pro: ETF 옵션(SPY·QQQ) $0, 지수 옵션(SPX·XSP) 계약당 $0.35, 월 구독료 $10 별도",
    "· 거래소·청산 비용(계약당, 근사): IBKR 약 $0.05, Tradier 약 $0.10, SPX +$0.60, XSP +$0.04",
    "· 스프레드는 매수·매도 다리에 각각 부과, 진입과 청산 때 모두 부과 (만기 소멸이면 청산 수수료 없음)",
    "[주의사항]",
    "· IBKR 1~3계약 주문은 최소 $1.00이 붙음 → 4계약 이상을 한 번에 지정가로 주문",
    "· IBKR은 SMART 라우팅 유지 (거래소 직접 지정 시 계약당 $1.00)",
    "· 초저가 진입 주의: $0.01 옵션은 수수료 비중 약 23%, 스프레드는 최소 $0.08~0.10 이상 권장",
    "· SPY(미국식 실물 결제): 매도 다리 시간가치가 $0.05~0.10 이하이거나 배당락 임박 시 조기 배정 위험 (Tradier 배정 수수료 $9/건)",
    "· XSP(유럽식 현금 결제): 조기 배정 위험 없음, 대신 지수 옵션 수수료 추가",
    "· 수수료는 문서 기준 근사치이며 실제 체결 내역으로 확인",
]
FEE_NOTES_EN = [
    "[How fees are applied]",
    "· IBKR Tiered: per contract $0.25 if premium < $0.05 / $0.50 for $0.05–0.10 / $0.65 for $0.10+, $1.00 min per order",
    "· IBKR Fixed: $0.65 per contract, $1.00 min per order",
    "· Tradier Pro: ETF options (SPY·QQQ) $0, index options (SPX·XSP) $0.35 per contract, $10/month subscription",
    "· Exchange/clearing pass-through (per contract, approx.): IBKR ~$0.05, Tradier ~$0.10, SPX +$0.60, XSP +$0.04",
    "· Spreads pay on both legs, at entry and at exit (no exit fee if it expires worthless)",
    "[Cautions]",
    "· IBKR orders of 1–3 contracts hit the $1.00 minimum → send 4+ contracts in one limit order",
    "· Keep IBKR SMART routing (direct routing costs $1.00 per contract)",
    "· Very cheap entries: a $0.01 option loses ~23% to fees; keep spreads at $0.08–0.10 or more",
    "· SPY (American, physical): early assignment risk on the short leg when extrinsic < $0.05–0.10 or near ex-dividend (Tradier $9 per assignment)",
    "· XSP (European, cash-settled): no early assignment, but index option fees apply",
    "· Fees are approximations from the reference document; check actual fills",
]


def option_template(strategy, top):
    """
    top(0부터) 행부터 옵션 매수 양식을 만든다 (미국 옵션, USD).
    반환: (cells, styles) — styles: 'title' | 'label' | 'input' | 'calc' | 'pct' | 'note' | 'memo'
    목표 매도 = 순 프리미엄 × (1+목표 수익률)  (스프레드는 행사가 폭이 상한)
    예상 손익 = (목표 매도 − 순 프리미엄) × 수량 × 승수 − 총 수수료(진입+청산)
    """
    spread = '스프레드' in strategy
    call = strategy.startswith('콜')
    rows = [("title", f"📈 옵션 매수 — {strategy}", None, None),
            ("input", "브로커", "IBKR Tiered", "IBKR Tiered / IBKR Fixed / Tradier Pro"),
            ("input", "상품",   "SPY",         "SPY·QQQ (ETF) / SPX / XSP"),
            ("input", "매수 행사가",   "", "pt"),
            ("input", "매수 프리미엄", "", "$ (1주당)")]
    if spread:
        rows += [("input", "매도 행사가",   "", "pt"),
                 ("input", "매도 프리미엄", "", "$ (1주당)")]
    rows += [("input", "수량",        "4",   "계약"),
             ("input", "목표 수익률", "50%", ""),
             ("input", "거래승수",    "100", "주/계약")]
    labels = [r[1] for r in rows]
    B = lambda label: f"B{top + labels.index(label) + 1}"

    calc = []
    def add(st, label, val, note):
        calc.append((st, label, val, note)); labels.append(label)

    net = f"{B('매수 프리미엄')}-{B('매도 프리미엄')}" if spread else B('매수 프리미엄')
    add("calc", "순 프리미엄", f"={net}", "$ (1주당)")
    if spread:
        width = f"ABS({B('매도 행사가')}-{B('매수 행사가')})"
        add("calc", "목표 매도", f"=MIN({B('순 프리미엄')}*(1+{B('목표 수익률')}),{width})", "$ (1주당)")
    else:
        add("calc", "목표 매도", f"={B('순 프리미엄')}*(1+{B('목표 수익률')})", "$ (1주당)")
    fee = lambda prem: f"OPTFEE({B('브로커')},{B('상품')},{prem},{B('수량')})"
    if spread:
        entry = f"={fee(B('매수 프리미엄'))}+{fee(B('매도 프리미엄'))}"
        exit_ = entry                       # 청산도 두 다리 (같은 요율로 근사)
        add("calc", "진입 수수료", entry, "$ (두 다리)")
        add("calc", "청산 수수료", exit_, "$ (두 다리)")
    else:
        add("calc", "진입 수수료", f"={fee(B('매수 프리미엄'))}", "$")
        add("calc", "청산 수수료", f"={fee(B('목표 매도'))}", "$")
    add("calc", "총 수수료", f"={B('진입 수수료')}+{B('청산 수수료')}", "$ (왕복)")
    unit = f"{B('수량')}*{B('거래승수')}"
    add("calc", "투입 금액", f"={B('순 프리미엄')}*{unit}", "$")
    add("pct",  "수수료 비중", f"={B('진입 수수료')}/({B('투입 금액')}+{B('진입 수수료')})", "진입 기준")
    add("calc", "예상 손익", f"=({B('목표 매도')}-{B('순 프리미엄')})*{unit}-{B('총 수수료')}", "$")
    add("calc", "손익분기점",
        f"={B('매수 행사가')}{'+' if call else '-'}({B('순 프리미엄')}+{B('총 수수료')}/({unit}))", "pt")
    add("calc", "최대 손실", f"=-({B('투입 금액')}+{B('진입 수수료')})", "$ (만기 소멸)")
    if spread:
        add("calc", "최대 이익", f"=({width}-{B('순 프리미엄')})*{unit}-{B('총 수수료')}", "$")

    warn_args = f"0,{B('브로커')},{B('상품')},{B('수량')},{B('수수료 비중')},{B('매수 프리미엄')}"
    if spread:
        warn_args += f",{B('매도 프리미엄')}"
    cells, styles = {}, {}
    all_rows = rows + calc
    for i, (st, label, val, note) in enumerate(all_rows):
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
    r = top + len(all_rows) + 1             # 바로 아래: 자동 경고 줄
    cells[f"A{r}"] = f"=OPTWARN({warn_args})"
    styles[f"A{r}"] = 'warn'
    r += 1                                  # 한 줄 띄우고 설명/주의사항
    for line in FEE_NOTES_KO:
        r += 1
        cells[f"A{r}"] = line
        styles[f"A{r}"] = 'memo'
    return cells, styles


# 한글 ↔ 영어 라벨 (🌐 버튼)
KO_EN = {
    "브로커": "Broker", "상품": "Underlying",
    "매수 행사가": "Buy Strike", "매수 프리미엄": "Buy Premium",
    "매도 행사가": "Sell Strike", "매도 프리미엄": "Sell Premium",
    "수량": "Quantity", "목표 수익률": "Target Return", "거래승수": "Multiplier",
    "순 프리미엄": "Net Premium", "목표 매도": "Target Exit",
    "진입 수수료": "Entry Fees", "청산 수수료": "Exit Fees", "총 수수료": "Total Fees",
    "투입 금액": "Cost", "수수료 비중": "Fee Ratio",
    "예상 손익": "Est. P&L", "손익분기점": "Break-even",
    "최대 손실": "Max Loss", "최대 이익": "Max Profit",
    "계약": "contracts", "주/계약": "shares/contract", "$ (1주당)": "$ per share",
    "$ (두 다리)": "$ (both legs)", "$ (왕복)": "$ (round trip)", "$ (만기 소멸)": "$ (expires worthless)",
    "진입 기준": "of entry", "SPY·QQQ (ETF) / SPX / XSP": "SPY·QQQ (ETF) / SPX / XSP",
    "콜 매수": "Long Call", "풋 매수": "Long Put",
    "콜 스프레드": "Call Debit Spread", "풋 스프레드": "Put Debit Spread",
    "옵션 매수": "Option Buy",
}
KO_EN.update(zip(FEE_NOTES_KO, FEE_NOTES_EN))
EN_KO = {v: k for k, v in KO_EN.items()}
PNL_LABELS = {"예상 손익", "최대 손실", "최대 이익", "Est. P&L", "Max Loss", "Max Profit"}


def translate_label(text, to_en):
    """라벨/제목 한 칸을 한글↔영어로. 모르는 글자는 그대로."""
    table = KO_EN if to_en else EN_KO
    if text in table:
        return table[text]
    m = re.fullmatch(r'(📈 )(.+?) — (.+)', text)        # 제목: 📈 옵션 매수 — 콜 매수
    if m:
        return f"{m.group(1)}{table.get(m.group(2), m.group(2))} — {table.get(m.group(3), m.group(3))}"
    return text


# ── 복사/붙여넣기 도우미 (Qt 없이 테스트 가능) ─────────────────────
_REF_IN_FORMULA = re.compile(r'(?<![A-Za-z0-9_])([A-Za-z]+)(\d+)(?![A-Za-z0-9_])')


def shift_formula(raw, dr, dc):
    """수식 안의 셀 참조를 (dr, dc)만큼 옮김 (엑셀의 상대 참조 붙여넣기).
    수식이 아니면 그대로. 표 밖으로 밀려난 참조는 #REF 로 바꿔 오류로 표시."""
    if not raw.startswith('=') or (dr == 0 and dc == 0):
        return raw

    def sub(m):
        r, c = int(m.group(2)) - 1 + dr, col_to_idx(m.group(1)) + dc
        return f"{idx_to_col(c)}{r + 1}" if r >= 0 and c >= 0 else '#REF'
    return '=' + _REF_IN_FORMULA.sub(sub, raw[1:])


def to_tsv(rows):
    """2차원 문자열 목록 → 탭/줄바꿈 텍스트 (엑셀·구글 시트와 같은 형식).
    탭·줄바꿈·따옴표가 든 칸만 따옴표로 감쌈."""
    def q(t):
        return '"' + t.replace('"', '""') + '"' if any(ch in t for ch in '\t\n\r"') else t
    return '\n'.join('\t'.join(q(t) for t in row) for row in rows)


def parse_tsv(text):
    """탭/줄바꿈 텍스트 → 2차원 문자열 목록. 맨 끝 빈 줄은 버림."""
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    if text.endswith('\n'):
        text = text[:-1]
    if '"' in text:
        rows = list(csv.reader(io.StringIO(text), delimiter='\t'))
    else:
        rows = [line.split('\t') for line in text.split('\n')]
    return rows or [['']]


# ── 행/열/빈칸 삽입 (Qt 없이 테스트 가능) ─────────────────────────
def _mover(kind, top, left, bottom, right):
    """삽입 종류별로 (행, 열) → 옮겨진 (행, 열) 함수.
    row: top 이상 행을 아래로 / col: left 이상 열을 오른쪽으로
    down: left~right 열에서 top 이상 칸만 아래로 / right: top~bottom 행에서 left 이상 칸만 오른쪽으로"""
    nr, nc = bottom - top + 1, right - left + 1

    def move(r, c):
        if kind == 'row' and r >= top:
            return r + nr, c
        if kind == 'col' and c >= left:
            return r, c + nc
        if kind == 'down' and left <= c <= right and r >= top:
            return r + nr, c
        if kind == 'right' and top <= r <= bottom and c >= left:
            return r, c + nc
        return r, c

    def range_ok(r1, c1, r2, c2):
        """빈칸 삽입 때 범위는 밀리는 줄/열 안에 통째로 들어 있을 때만 고침 (엑셀과 같음)"""
        if kind == 'down':
            return left <= min(c1, c2) and max(c1, c2) <= right
        if kind == 'right':
            return top <= min(r1, r2) and max(r1, r2) <= bottom
        return True
    move.range_ok = range_ok
    return move


def adjust_refs(raw, move):
    """수식 안의 셀 주소를 move(행, 열)에 따라 고침. 범위(A1:B5)는 양 끝을 각각 고침
    → 범위 중간에 넣으면 범위가 늘어남 (엑셀과 같음). 함수 이름(LOG10( 등)은 건드리지 않음."""
    if not raw.startswith('='):
        return raw

    def one(ref):
        r, c = split_ref(ref)
        r2, c2 = move(r, c)
        return f"{idx_to_col(c2)}{r2 + 1}"

    def sub(m):
        if m.group(2):
            ok = getattr(move, 'range_ok', None)
            if ok and not ok(*split_ref(m.group(1)), *split_ref(m.group(2))):
                return m.group(0)
            return one(m.group(1)) + ':' + one(m.group(2))
        return one(m.group(1))
    return '=' + _FORMULA_REF.sub(sub, raw[1:])


def insert_cells(cells, styles, kind, top, left, bottom, right, max_cols=None):
    """선택 영역(top,left)~(bottom,right) 기준으로 빈 행/열/칸 삽입.
    kind: 'row' 한 줄(선택 높이만큼) / 'col' 한 열(선택 너비만큼) /
          'down' 빈칸 넣고 아래로 밀기 / 'right' 빈칸 넣고 오른쪽으로 밀기.
    반환: (새 cells, 새 styles). 표 오른쪽 끝(max_cols) 밖으로 밀려나는 내용이 있으면 ValueError."""
    move = _mover(kind, top, left, bottom, right)
    new_cells, new_styles = {}, {}
    for src, dst in ((cells, new_cells), (styles, new_styles)):
        for ref, v in src.items():
            r, c = move(*split_ref(ref))
            if max_cols is not None and c >= max_cols:
                if src is cells or ref in cells or v == 'input':
                    raise ValueError("오른쪽 끝 칸에 내용이 있어서 더 밀 수 없습니다")
                continue
            dst[f"{idx_to_col(c)}{r + 1}"] = v
    new_cells = {k: adjust_refs(v, move) for k, v in new_cells.items()}
    return new_cells, new_styles


# ── 행/열 삭제 (Qt 없이 테스트 가능) ──────────────────────────────
def _deleter(lo, hi):
    """lo~hi 줄(또는 열)을 지울 때 번호 i → 새 번호. 지워지는 줄이면 None."""
    n = hi - lo + 1
    return lambda i: i if i < lo else (None if i <= hi else i - n)


def _shrink(a, z, lo, hi):
    """a~z 구간에서 lo~hi 를 지운 뒤의 구간. 통째로 지워지면 None (엑셀처럼 범위가 줄어듦)."""
    pos = _deleter(lo, hi)
    na = pos(a)
    nz = pos(z)
    na = lo if na is None else na              # 시작 줄이 지워지면 바로 다음 줄부터
    nz = lo - 1 if nz is None else nz          # 끝 줄이 지워지면 바로 앞 줄까지
    return (na, nz) if na <= nz else None


def delete_refs(raw, kind, lo, hi):
    """행/열 삭제 때 수식 주소 고침. 지운 칸을 가리키면 #REF, 범위는 줄어들고 통째로 지워지면 #REF."""
    if not raw.startswith('='):
        return raw
    pos = _deleter(lo, hi)

    def one(ref):
        r, c = split_ref(ref)
        if kind == 'row':
            r = pos(r)
        else:
            c = pos(c)
        return None if r is None or c is None else f"{idx_to_col(c)}{r + 1}"

    def sub(m):
        if not m.group(2):
            return one(m.group(1)) or '#REF'
        (r1, c1), (r2, c2) = split_ref(m.group(1)), split_ref(m.group(2))
        r1, r2, c1, c2 = min(r1, r2), max(r1, r2), min(c1, c2), max(c1, c2)
        if kind == 'row':
            span = _shrink(r1, r2, lo, hi)
            if span is None:
                return '#REF'
            r1, r2 = span
        else:
            span = _shrink(c1, c2, lo, hi)
            if span is None:
                return '#REF'
            c1, c2 = span
        return f"{idx_to_col(c1)}{r1 + 1}:{idx_to_col(c2)}{r2 + 1}"
    return '=' + _FORMULA_REF.sub(sub, raw[1:])


def delete_cells(cells, styles, kind, top, left, bottom, right):
    """선택 영역이 걸친 행('row') 또는 열('col')을 통째로 지우고 아래/오른쪽 내용을 당김.
    수식의 셀 주소도 같이 고침. 반환: (새 cells, 새 styles)."""
    lo, hi = (top, bottom) if kind == 'row' else (left, right)
    pos = _deleter(lo, hi)
    new_cells, new_styles = {}, {}
    for src, dst in ((cells, new_cells), (styles, new_styles)):
        for ref, v in src.items():
            r, c = split_ref(ref)
            if kind == 'row':
                r = pos(r)
            else:
                c = pos(c)
            if r is not None and c is not None:
                dst[f"{idx_to_col(c)}{r + 1}"] = v
    new_cells = {k: delete_refs(v, kind, lo, hi) for k, v in new_cells.items()}
    return new_cells, new_styles


def delete_merges(merges, kind, top, left, bottom, right):
    """행/열 삭제 때 병합도 줄이거나 당김. 통째로 지워지거나 한 칸만 남으면 없앰."""
    lo, hi = (top, bottom) if kind == 'row' else (left, right)
    out = []
    for t, l, b, r in merges:
        if kind == 'row':
            span = _shrink(t, b, lo, hi)
            box = span and (span[0], l, span[1], r)
        else:
            span = _shrink(l, r, lo, hi)
            box = span and (t, span[0], b, span[1])
        if box and (box[0], box[1]) != (box[2], box[3]):
            out.append(box)
    return out


# ── 셀 병합 (Qt 없이 테스트 가능) ─────────────────────────────────
#  병합 하나 = (top, left, bottom, right) 0부터 세는 행/열. 파일에는 "A1:C1" 문자열로 저장.
def _overlaps(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def merge_to_str(m):
    t, l, b, r = m
    return f"{idx_to_col(l)}{t + 1}:{idx_to_col(r)}{b + 1}"


def merge_from_str(s):
    a, b = s.split(':')
    (r1, c1), (r2, c2) = split_ref(a), split_ref(b)
    return (min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2))


def merge_cells(cells, styles, merges, top, left, bottom, right):
    """(top,left)~(bottom,right)를 한 칸으로 병합. 엑셀처럼 왼쪽 위 칸 내용만 남기고 나머지는 지움.
    선택이 기존 병합과 겹치면 그 병합까지 포함하도록 넓힘.
    반환: (새 cells, 새 styles, 새 merges, 병합 영역). 한 칸뿐이면 영역은 None."""
    box = (top, left, bottom, right)
    rest = list(merges)
    grown = True
    while grown:                               # 겹치는 병합을 다 삼킬 때까지 영역 넓히기
        grown = False
        for m in rest:
            if _overlaps(box, m):
                box = (min(box[0], m[0]), min(box[1], m[1]), max(box[2], m[2]), max(box[3], m[3]))
                rest.remove(m); grown = True
                break
    t, l, b, r = box
    if t == b and l == r:
        return dict(cells), dict(styles), rest, None
    keep = f"{idx_to_col(l)}{t + 1}"
    inside = lambda ref: (lambda rc: t <= rc[0] <= b and l <= rc[1] <= r)(split_ref(ref))
    new_cells = {k: v for k, v in cells.items() if k == keep or not inside(k)}
    new_styles = {k: v for k, v in styles.items() if k == keep or not inside(k)}
    return new_cells, new_styles, rest + [box], box


def merge_lost(cells, top, left, bottom, right):
    """병합하면 지워질(왼쪽 위가 아닌) 칸 중 내용이 있는 칸 수"""
    keep = f"{idx_to_col(left)}{top + 1}"
    n = 0
    for k, v in cells.items():
        r, c = split_ref(k)
        if k != keep and v and top <= r <= bottom and left <= c <= right:
            n += 1
    return n


def unmerge_cells(merges, top, left, bottom, right):
    """선택 영역과 겹치는 병합을 모두 해제. 반환: (남은 merges, 해제한 개수)"""
    box = (top, left, bottom, right)
    keep = [m for m in merges if not _overlaps(box, m)]
    return keep, len(merges) - len(keep)


def shift_merges(merges, kind, top, left, bottom, right, max_cols=None):
    """행/열/빈칸 삽입 때 병합 위치도 같이 옮김. 행/열 삽입이 병합 안쪽이면 병합이 늘어남(엑셀과 같음).
    빈칸 삽입으로 병합이 찢어지면(일부만 밀림) 그 병합은 해제."""
    move = _mover(kind, top, left, bottom, right)
    out = []
    for t, l, b, r in merges:
        # 빈칸 삽입으로 밀리는 영역에 병합이 일부만 걸치면 찢어지므로 해제
        if kind == 'down' and _overlaps((t, l, b, r), (top, left, 10 ** 9, right)) and \
                not (left <= l and r <= right):
            continue
        if kind == 'right' and _overlaps((t, l, b, r), (top, left, bottom, 10 ** 9)) and \
                not (top <= t and b <= bottom):
            continue
        nt, nl = move(t, l)                        # 병합 중간에 줄/열을 넣으면 위·왼쪽은 그대로,
        nb, nr = move(b, r)                        # 아래·오른쪽만 밀려서 병합이 늘어남
        if max_cols is not None and nr >= max_cols:
            nr = max_cols - 1
            if nl > nr:
                continue
        if (nt, nl) != (nb, nr):
            out.append((nt, nl, nb, nr))
    return out


def _load_merges(d):
    """파일의 "A1:C1" 목록 → [(top, left, bottom, right)]. 깨진 값·표 밖·한 칸짜리는 버림."""
    out = []
    for m in d.get('merges', []) or []:
        try:
            t, l, b, r = merge_from_str(m)
        except Exception:
            continue
        if r < COLS and (t, l) != (b, r):
            out.append((t, l, b, r))
    return out


# ────────────────────────────────────────────────────────────────
#  Qt 위젯 (오른쪽 메모 패널 안에 표시)
# ────────────────────────────────────────────────────────────────
from PyQt5.QtCore import Qt, QEvent, QTimer
from PyQt5.QtGui import QKeySequence, QColor, QFont, QPainter, QPen
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QShortcut, QLineEdit, QMenu,
                             QTableWidget, QTableWidgetItem, QTableWidgetSelectionRange,
                             QStyledItemDelegate,
                             QPushButton, QApplication, QAbstractItemView, QMessageBox,
                             QTabBar, QSplitter, QInputDialog)

ROWS, COLS = 100, 8      # 기본 100행 (내용이 더 아래까지 있으면 자동으로 늘어남)
SHEETS = 3               # 새 계산표는 Sheet1~Sheet3
COL_W = 90               # 모든 열 같은 기본 너비
RAW = Qt.UserRole
REF_COLORS = ['#1a73e8', '#d93025', '#188038', '#a142f4', '#e37400', '#00838f']   # 참조 칸 박스 색
STYLE_BG = {'input': '#fff8d6', 'calc': '#eef4ff', 'pct': '#eef4ff', 'title': '#e8f5e9', 'memo': '#fafafa'}


def _wrap(text, width=30):
    """설명 줄 줄바꿈 (한글은 2칸으로 계산)"""
    lines, cur, w = [], '', 0
    for word in text.split(' '):
        ww = sum(2 if ord(ch) > 0x1100 else 1 for ch in word) + 1
        if cur and w + ww > width * 2:
            lines.append(cur); cur, w = '   ' + word, 3 + ww
        else:
            cur, w = (cur + ' ' + word if cur else word), w + ww
    lines.append(cur)
    return '\n'.join(lines)


class _RawDelegate(QStyledItemDelegate):
    """편집할 때는 수식 원본을, 평소엔 계산값을 보여줌"""

    def createEditor(self, parent, option, index):
        ed = super().createEditor(parent, option, index)
        if isinstance(ed, QLineEdit):
            self.parent().attach_editor(ed)
        return ed

    def destroyEditor(self, editor, index):
        self.parent().detach_editor(editor)
        super().destroyEditor(editor, index)

    def setEditorData(self, editor, index):
        editor.setText(index.data(RAW) or '')

    def setModelData(self, editor, model, index):
        model.setData(index, editor.text(), RAW)

    def eventFilter(self, editor, e):
        # 편집 중 Enter → 저장하고 아래 칸으로 (엑셀처럼)
        if e.type() == e.KeyPress and e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.commitData.emit(editor)
            self.closeEditor.emit(editor, QStyledItemDelegate.NoHint)
            self.parent().move_down()
            return True
        # 수식 편집 중 표를 마우스로 누르면 → 바로 닫지 말고, 셀 주소 넣기인지 표가 먼저 판단
        if e.type() == QEvent.FocusOut and e.reason() == Qt.MouseFocusReason and \
                isinstance(editor, QLineEdit) and editor.text().startswith('=') and \
                QApplication.focusWidget() is self.parent():
            QTimer.singleShot(0, lambda: self.parent().late_focus_out(editor))
            return True
        return super().eventFilter(editor, e)


class _SheetTable(QTableWidget):
    """수식 편집 중: 참조 칸에 색 박스, 칸 클릭/드래그 → 수식에 주소 삽입"""

    def __init__(self, *a):
        super().__init__(*a)
        self.editor = None        # 지금 열린 편집칸 (QLineEdit)
        self.refs = []            # [(r1, c1, r2, c2, 색)] 박스 그릴 참조
        self.on_refs = None       # 참조가 바뀔 때 알림 (위 수식 줄 색칠용)
        self._pick = None         # 클릭으로 넣은 주소의 (시작, 끝) 위치 → 다시 누르면 교체
        self._anchor = None       # 드래그 시작 칸

    # ── 편집칸 연결 ──
    def attach_editor(self, ed):
        self.editor, self._pick, self._anchor = ed, None, None
        ed.textChanged.connect(self._refs_changed)
        ed.textEdited.connect(self._end_pick)       # 직접 타이핑하면 클릭 교체 모드 끝

    def detach_editor(self, ed):
        if self.editor is ed:
            self.editor, self._pick, self._anchor = None, None, None
            self._set_refs('', [])

    def late_focus_out(self, ed):
        """마우스로 포커스를 뺏겼는데 주소 넣기가 아니었으면 → 평소처럼 저장하고 닫기"""
        if self.editor is not ed or ed.hasFocus():
            return
        d = self.itemDelegate()
        d.commitData.emit(ed)
        d.closeEditor.emit(ed, QStyledItemDelegate.NoHint)

    def _end_pick(self, *_):
        self._pick = None

    def _refs_changed(self, text):
        refs = formula_refs(text)
        colors, boxes = {}, []
        for _s, _e, name, rect in refs:
            col = colors.setdefault(name, REF_COLORS[len(colors) % len(REF_COLORS)])
            boxes.append(rect + (col,))
        self._set_refs(text, boxes, [(s, e, colors[n]) for s, e, n, _ in refs])

    def _set_refs(self, text, boxes, spans=()):
        if boxes or self.refs:
            self.refs = boxes
            self.viewport().update()
        if self.on_refs:
            self.on_refs(text, spans)

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.refs:
            return
        p = QPainter(self.viewport())
        n_rows, m = self.rowCount(), self.model()
        for r1, c1, r2, c2, col in self.refs:
            if r1 >= n_rows or c1 >= COLS:
                continue
            r2, c2 = min(r2, n_rows - 1), min(c2, COLS - 1)
            rect = self.visualRect(m.index(r1, c1)).united(self.visualRect(m.index(r2, c2)))
            fill = QColor(col); fill.setAlpha(30)
            p.fillRect(rect, fill)
            p.setPen(QPen(QColor(col), 2))
            p.drawRect(rect.adjusted(1, 1, -1, -1))
        p.end()

    # ── 클릭으로 주소 넣기 ──
    def _can_pick(self):
        ed = self.editor
        if ed is None or not ed.text().startswith('='):
            return False
        if self._pick and ed.cursorPosition() == self._pick[1] and not ed.hasSelectedText():
            return True
        self._pick = None
        pos = ed.selectionStart() if ed.hasSelectedText() else ed.cursorPosition()
        t = ed.text()
        if ed.hasSelectedText():
            t = t[:pos] + t[pos + len(ed.selectedText()):]
        return ref_slot_ok(t, pos)

    def _put_ref(self, r1, c1, r2, c2):
        ed = self.editor
        r1, r2 = sorted((r1, r2)); c1, c2 = sorted((c1, c2))
        ref = f"{idx_to_col(c1)}{r1 + 1}"
        if (r1, c1) != (r2, c2):
            ref += f":{idx_to_col(c2)}{r2 + 1}"
        t = ed.text()
        if self._pick:
            s, e = self._pick
        elif ed.hasSelectedText():
            s = ed.selectionStart(); e = s + len(ed.selectedText())
        else:
            s = e = ed.cursorPosition()
        ed.setText(t[:s] + ref + t[e:])
        ed.setCursorPosition(s + len(ref))
        self._pick = (s, s + len(ref))

    def mousePressEvent(self, e):
        idx = self.indexAt(e.pos())
        if e.button() == Qt.LeftButton and idx.isValid() and self._can_pick():
            self._anchor = (idx.row(), idx.column())
            self._put_ref(*self._anchor, *self._anchor)
            self.editor.setFocus()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._anchor and self.editor is not None and e.buttons() & Qt.LeftButton:
            idx = self.indexAt(e.pos())
            if idx.isValid():
                self._put_ref(*self._anchor, idx.row(), idx.column())   # 드래그 → A1:B3
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._anchor:
            self._anchor = None
            return
        super().mouseReleaseEvent(e)

    def move_down(self):
        r, c = self.currentRow(), self.currentColumn()
        if 0 <= r < self.rowCount() - 1:
            self.setCurrentCell(r + 1, c)

    def keyPressEvent(self, e):
        # 편집 중이 아닐 때 Enter → 아래 칸으로
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.state() != self.EditingState:
            self.move_down(); return
        super().keyPressEvent(e)


class _SheetPane(QWidget):
    """시트 한 장을 보여주는 칸: 수식 줄 + 표 + 아래 시트 탭(Sheet1 | Sheet2 | ...).
    나란히 보기에서는 이 칸이 좌/우 두 개. 데이터는 MiniSheetWidget.sheets 를 함께 씀."""

    def __init__(self, owner, idx=0):
        super().__init__()
        self.owner, self.idx = owner, idx
        self._updating = False
        self._clip = None      # 이 표에서 복사한 내용: (클립보드 텍스트, 원본 수식 칸, 스타일 칸, 시작 행, 시작 열)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(0)

        self.lbl_cell = QLabel()
        self.lbl_cell.setStyleSheet("font-family:Consolas,monospace;color:#333;padding:2px 6px;"
                                    "background:#fafafa;border-bottom:1px solid #e0e0e0;")
        self.lbl_cell.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.lbl_cell)

        self.table = _SheetTable(ROWS, COLS)
        self.table.setHorizontalHeaderLabels([idx_to_col(c) for c in range(COLS)])
        self.table.setItemDelegate(_RawDelegate(self.table))
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked |
                                   QAbstractItemView.EditKeyPressed |
                                   QAbstractItemView.AnyKeyPressed)
        self.table.horizontalHeader().setDefaultSectionSize(COL_W)   # 모든 열 같은 너비
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.setWordWrap(True); self.table.setTextElideMode(Qt.ElideNone)
        self.table.installEventFilter(self)
        self.table.on_refs = self._show_formula
        for key, fn in ((QKeySequence.Copy, self._copy), (QKeySequence.Cut, self._cut),
                        (QKeySequence.Paste, self._paste)):
            sc = QShortcut(key, self.table); sc.setContext(Qt.WidgetShortcut)
            sc.activated.connect(fn)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        lay.addWidget(self.table)

        # 아래 시트 탭 (엑셀처럼) + 시트 추가 버튼
        bar = QWidget(); bar.setObjectName("sheetTabs")
        bar.setStyleSheet("#sheetTabs{background:#f1f3f4;border-top:1px solid #dadce0;}")
        bl = QHBoxLayout(bar); bl.setContentsMargins(4, 0, 4, 0); bl.setSpacing(2)
        self.tabs = QTabBar(); self.tabs.setDrawBase(False); self.tabs.setExpanding(False)
        self.tabs.setShape(QTabBar.RoundedSouth)
        self.tabs.setStyleSheet("QTabBar::tab{padding:2px 12px;font-size:11px;background:#f1f3f4;"
                                "border:none;color:#444;}"
                                "QTabBar::tab:selected{background:#fff;color:#188038;font-weight:700;"
                                "border-bottom:2px solid #188038;}")
        self.tabs.setToolTip("두 번 클릭: 시트 이름 바꾸기")
        self.tabs.currentChanged.connect(self._tab_changed)
        self.tabs.tabBarDoubleClicked.connect(self.owner.rename_sheet)
        btn_add = QPushButton("+"); btn_add.setFixedSize(24, 22); btn_add.setToolTip("시트 추가")
        btn_add.setStyleSheet("QPushButton{border:none;padding:0;color:#444;font-size:16px;font-weight:700;}"
                              "QPushButton:hover{background:#e0e0e0;}")
        btn_add.clicked.connect(lambda: self.owner.add_sheet(self))
        # 오른쪽 아래: 여러 칸을 선택하면 평균 / 개수 / 합계 (엑셀 상태 표시줄처럼)
        self.lbl_stats = QLabel("")
        self.lbl_stats.setStyleSheet("color:#444;font-size:11px;padding:0 6px;")
        self.lbl_stats.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_stats.setToolTip("선택한 칸의 평균 · 개수(비어 있지 않은 칸) · 합계(숫자 칸)")
        bl.addWidget(self.tabs); bl.addWidget(btn_add); bl.addStretch(); bl.addWidget(self.lbl_stats)
        lay.addWidget(bar)

        for r in range(ROWS):
            for c in range(COLS):
                self.table.setItem(r, c, QTableWidgetItem())
        self.table.itemChanged.connect(self._on_changed)
        self.table.currentCellChanged.connect(lambda *_: self._show_current())
        self.table.itemSelectionChanged.connect(self._show_stats)

    # ── 보여줄 시트 (MiniSheetWidget.sheets 의 한 장) ──
    @property
    def sheet(self):
        return self.owner.sheets[self.idx]['sheet']

    @sheet.setter
    def sheet(self, v):
        self.owner.sheets[self.idx]['sheet'] = v

    @property
    def styles(self):
        return self.owner.sheets[self.idx]['styles']

    @styles.setter
    def styles(self, v):
        self.owner.sheets[self.idx]['styles'] = v

    @property
    def merges(self):
        return self.owner.sheets[self.idx].setdefault('merges', [])   # 병합한 칸들 [(top, left, bottom, right)]

    @merges.setter
    def merges(self, v):
        self.owner.sheets[self.idx]['merges'] = v

    def sync_tabs(self):
        """시트 목록이 바뀌면 탭 다시 그림 (현재 탭 유지)"""
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        for s in self.owner.sheets:
            self.tabs.addTab(s['name'])
        self.idx = min(self.idx, len(self.owner.sheets) - 1)
        self.tabs.setCurrentIndex(self.idx)
        self.tabs.blockSignals(False)

    def _tab_changed(self, i):
        if i >= 0 and i != self.idx:
            self.show_sheet(i)
            self.table.setFocus()

    def show_sheet(self, idx):
        """이 칸에 다른 시트 표시. 앞 시트에서 늘어난 행·설명 줄 높이·합친 칸은 정리."""
        self.idx = idx
        self._clip = None
        self.tabs.blockSignals(True); self.tabs.setCurrentIndex(idx); self.tabs.blockSignals(False)
        if self.table.rowCount() > ROWS:
            self.table.setRowCount(ROWS)   # 앞 시트에서 늘어난 행(칸 아이템)은 버림, 필요하면 _fill이 다시 늘림
        self.table.clearSpans()
        h = self.table.verticalHeader().defaultSectionSize()
        for row in range(self.table.rowCount()):
            self.table.setRowHeight(row, h)
        self._fill(); self._show_current()

    def _save(self):
        self.owner._save(self)

    # ── 화면 ───────────────────────────────────────────────────
    def _fill(self):
        self._updating = True
        need = max([split_ref(k)[0] for k in self.sheet.cells] +
                   [m[2] for m in self.merges] + [ROWS - 1]) + 1
        if need > self.table.rowCount():
            old = self.table.rowCount()
            self.table.setRowCount(need + 10)
            for r in range(old, need + 10):
                for c in range(COLS):
                    self.table.setItem(r, c, QTableWidgetItem())
        bold = QFont(); bold.setBold(True)
        self.table.clearSpans()
        spans = []                                   # 양식이 자동으로 넓히는 칸 (r, c, 높이, 너비)
        for ref, st in self.styles.items():          # 설명 줄은 표 전체 너비로
            if st == 'memo' and ref in self.sheet.cells:
                r, c = split_ref(ref)
                if c == 0:
                    spans.append((r, 0, 1, COLS))         # 열 너비가 같아도 다 보이도록 A~H 전체에 걸쳐 표시
                    n = len(_wrap(self.sheet.cells[ref]).split('\n'))
                    self.table.setRowHeight(r, self.fontMetrics().lineSpacing() * n + 8)
            elif st == 'warn' and ref in self.sheet.cells:
                r, c = split_ref(ref)
                v = self.sheet.value(ref)
                lines = sum(len(_wrap(x).split('\n')) for x in str(v).split('\n'))
                spans.append((r, 0, 1, COLS))
                self.table.setRowHeight(r, self.fontMetrics().lineSpacing() * lines + 10)
            elif st == 'title' and ref in self.sheet.cells:
                r, c = split_ref(ref)
                if c == 0: spans.append((r, 0, 1, 3))
        for r, c, h, w in spans:                     # 직접 병합한 칸과 겹치면 직접 병합이 우선
            if not any(_overlaps((r, c, r + h - 1, c + w - 1), m) for m in self.merges):
                self.table.setSpan(r, c, h, w)
        for t, l, b, r in self.merges:
            self.table.setSpan(t, l, b - t + 1, r - l + 1)
        for r in range(self.table.rowCount()):
            for c in range(COLS):
                ref = f"{idx_to_col(c)}{r + 1}"
                it = self.table.item(r, c)
                raw = self.sheet.cells.get(ref, '')
                v = self.sheet.value(ref) if raw else None
                st = self.styles.get(ref)
                it.setData(RAW, raw)
                pct = raw.endswith('%') and not raw.startswith('=') and isinstance(v, float)
                if st == 'memo':
                    it.setText(_wrap(raw))                    # 긴 설명은 여러 줄로
                elif st == 'warn':
                    it.setText('\n'.join(_wrap(x) for x in str(v).split('\n')))
                elif st == 'pct' and isinstance(v, float):
                    it.setText(f"{v * 100:.1f}%")
                else:
                    it.setText(raw if pct else fmt_value(v))     # 50% 는 그대로 50% 로 표시
                is_num = isinstance(v, (int, float))
                it.setTextAlignment((Qt.AlignRight if is_num and st != 'warn' else Qt.AlignLeft) |
                                    (Qt.AlignTop if st in ('memo', 'warn') else Qt.AlignVCenter))
                err = isinstance(v, str) and v.startswith('#오류')
                color = '#c62828' if err else '#1a56db' if raw.startswith('=') else \
                        '#888' if st == 'note' else '#444' if st == 'memo' else '#000'
                if st == 'calc' and is_num and ref.startswith('B'):
                    label = self.sheet.cells.get(f"A{r + 1}", '')
                    if label in PNL_LABELS and v:
                        color = '#c62828' if v > 0 else '#1565c0'   # 이익 빨강 / 손실 파랑
                bg = STYLE_BG.get(st)
                if st == 'warn' and isinstance(v, str):        # 가장 심한 경고 색으로
                    color, bg = ('#c62828', '#fdecea') if '🔴' in v else \
                                ('#e65100', '#fff3e0') if '🟠' in v else \
                                ('#8d6e00', '#fffde7') if '🟡' in v else ('#2e7d32', '#e8f5e9')
                if st == 'pct' and isinstance(v, float) and v > 0.10:
                    color, bg = '#c62828', '#fdecea'               # 수수료 비중 10% 초과 → 빨강
                it.setForeground(QColor(color))
                it.setBackground(QColor(bg) if bg else QColor(0, 0, 0, 0))
                it.setFont(bold if st in ('title', 'calc', 'pct', 'warn') or
                           (st == 'memo' and raw.startswith('[')) else QFont())
                it.setToolTip(raw if raw.startswith('=') or err or st == 'memo' else '')
        self._updating = False
    def _on_changed(self, item):
        if self._updating:
            return
        ref = f"{idx_to_col(item.column())}{item.row() + 1}"
        self.sheet.set(ref, item.data(RAW))
        self._fill(); self._show_current(); self._save()

    def _show_formula(self, text, spans):
        """편집 중인 수식을 위 줄에 표시, 참조 주소는 박스와 같은 색으로"""
        if self.table.editor is None:
            self._show_current(); return
        r, c = self.table.currentRow(), self.table.currentColumn()
        out, last = [], 0
        for s, e, col in spans:
            out.append(html.escape(text[last:s]))
            out.append(f'<b style="color:{col}">{html.escape(text[s:e])}</b>')
            last = e
        out.append(html.escape(text[last:]))
        self.lbl_cell.setTextFormat(Qt.RichText)
        self.lbl_cell.setText(f"{idx_to_col(c)}{r + 1}:&nbsp; {''.join(out)}")

    def _show_current(self):
        self.lbl_cell.setTextFormat(Qt.PlainText)
        r, c = self.table.currentRow(), self.table.currentColumn()
        if r < 0 or c < 0:
            self.lbl_cell.setText(" ")
            return
        ref = f"{idx_to_col(c)}{r + 1}"
        self.lbl_cell.setText(f"{ref}:  {self.sheet.cells.get(ref, '')}")
        self._show_stats()

    def _show_stats(self):
        """선택이 두 칸 이상일 때만 합계 표시 (한 칸이면 엑셀처럼 비움)"""
        boxes = [(g.topRow(), g.leftColumn(), g.bottomRow(), g.rightColumn())
                 for g in self.table.selectedRanges()]
        cells = sum((b - t + 1) * (r - l + 1) for t, l, b, r in boxes)
        self.lbl_stats.setText(stats_text(*selection_stats(self.sheet, boxes)) if cells > 1 else '')

    def eventFilter(self, obj, e):
        if obj is self.table and e.type() == QEvent.FocusIn:
            self.owner._active = self
        if obj is self.table and e.type() == e.KeyPress and \
                e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and \
                self.table.state() != QAbstractItemView.EditingState:
            self._clear_selected()
            return True
        return super().eventFilter(obj, e)

    def _clear_selected(self):
        changed = False
        for it in self.table.selectedItems():
            ref = f"{idx_to_col(it.column())}{it.row() + 1}"
            if ref in self.sheet.cells:
                self.sheet.set(ref, ''); changed = True
        if changed:
            self._fill(); self._show_current(); self._save()

    # ── 복사 / 잘라내기 / 붙여넣기 ────────────────────────────────
    def _sel_box(self):
        """선택 영역을 감싸는 사각형 (top, left, bottom, right). 선택이 없으면 현재 칸."""
        rngs = self.table.selectedRanges()
        if rngs:
            return (min(g.topRow() for g in rngs), min(g.leftColumn() for g in rngs),
                    max(g.bottomRow() for g in rngs), max(g.rightColumn() for g in rngs))
        r, c = self.table.currentRow(), self.table.currentColumn()
        return (r, c, r, c) if r >= 0 and c >= 0 else None

    def _copy(self):
        """선택 영역을 클립보드로 복사.
        클립보드엔 화면에 보이는 값(탭/줄바꿈 구분) → 엑셀·구글 시트·메모에 그대로 붙여넣기.
        이 표 안에서 붙여넣으면 수식과 칸 색까지 복사 (수식의 셀 참조는 엑셀처럼 옮겨짐)."""
        box = self._sel_box()
        if not box:
            return
        t, l, b, r = box
        refs = [[f"{idx_to_col(c)}{row + 1}" for c in range(l, r + 1)] for row in range(t, b + 1)]
        shown = [[self.table.item(row, c).text() for c in range(l, r + 1)] for row in range(t, b + 1)]
        text = to_tsv(shown)
        self._clip = (text, [[self.sheet.cells.get(x, '') for x in row] for row in refs],
                      [[self.styles.get(x) for x in row] for row in refs], t, l)
        QApplication.clipboard().setText(text)
        n = (b - t + 1) * (r - l + 1)
        self.owner.lbl_saved.setText(f"{n}칸 복사됨" if n > 1 else "복사됨")

    def _cut(self):
        self._copy()
        self._clear_selected()

    def _paste(self):
        """클립보드 내용을 현재 칸부터 붙여넣기.
        한 칸을 복사해서 여러 칸을 선택하고 붙여넣으면 선택한 칸 모두에 채움."""
        box = self._sel_box()
        if not box:
            return
        text = QApplication.clipboard().text()
        internal = self._clip is not None and self._clip[0] == text
        if internal:
            _, raws, styles, src_r, src_c = self._clip
        elif text:
            raws, styles, src_r, src_c = parse_tsv(text), None, None, None
        else:
            return
        t, l, b, r = box
        h, w = len(raws), max(len(row) for row in raws)
        if h == 1 and w == 1:                  # 한 칸 → 선택 영역 전체에 채움
            bh, bw = b - t + 1, r - l + 1
        else:
            bh, bw = h, w
        for i in range(bh):
            for j in range(bw):
                row, col = t + i, l + j
                if col >= COLS:
                    continue                   # 표 오른쪽 밖은 버림
                si, sj = i % h, j % w
                raw = raws[si][sj] if sj < len(raws[si]) else ''
                ref = f"{idx_to_col(col)}{row + 1}"
                if internal:
                    raw = shift_formula(raw, row - (src_r + si), col - (src_c + sj))
                    st = styles[si][sj]
                    if st:
                        self.styles[ref] = st
                    else:
                        self.styles.pop(ref, None)
                self.sheet.set(ref, raw)
        self._fill()
        self.table.clearSelection()
        last_c = min(l + bw, COLS) - 1
        self.table.setCurrentCell(t, l)
        self.table.setRangeSelected(QTableWidgetSelectionRange(t, l, t + bh - 1, last_c), True)
        self._show_current(); self._save()

    def _context_menu(self, pos):
        if self.table.state() == QAbstractItemView.EditingState:
            return                         # 수식 입력 중에는 표 메뉴를 띄우지 않음
        m = QMenu(self.table)
        m.addAction("복사\tCtrl+C", self._copy)
        m.addAction("잘라내기\tCtrl+X", self._cut)
        a = m.addAction("붙여넣기\tCtrl+V", self._paste)
        a.setEnabled(bool(QApplication.clipboard().text()))
        m.addSeparator()
        m.addAction("지우기\tDelete", self._clear_selected)
        box = self._sel_box()
        if box:
            t, l, b, r = box
            h, w = b - t + 1, r - l + 1
            m.addSeparator()
            m.addAction(f"한 줄 삽입 (위에 {h}줄)" if h > 1 else "한 줄 삽입",
                        lambda: self._insert('row'))
            m.addAction(f"한 열 삽입 (왼쪽에 {w}열)" if w > 1 else "한 열 삽입",
                        lambda: self._insert('col'))
            m.addAction("빈칸 아래로 삽입", lambda: self._insert('down'))
            m.addAction("빈칸 우측 삽입", lambda: self._insert('right'))
            m.addSeparator()
            m.addAction(f"한 줄 삭제 ({h}줄)" if h > 1 else "한 줄 삭제",
                        lambda: self._delete('row'))
            m.addAction(f"한 열 삭제 ({w}열)" if w > 1 else "한 열 삭제",
                        lambda: self._delete('col'))
            m.addSeparator()
            a = m.addAction("셀 병합", self._merge)
            a.setEnabled(h > 1 or w > 1)
            a = m.addAction("셀 병합 해제", self._unmerge)
            a.setEnabled(any(_overlaps(box, g) for g in self.merges))
        m.exec_(self.table.viewport().mapToGlobal(pos))

    # ── 행 / 열 / 빈칸 삽입 ────────────────────────────────────
    def _insert(self, kind):
        """선택 영역 기준으로 빈 행/열/칸을 넣고, 수식의 셀 주소도 같이 옮김"""
        box = self._sel_box()
        if not box:
            return
        t, l, b, r = box
        try:
            cells, styles = insert_cells(self.sheet.cells, self.styles, kind, t, l, b, r, COLS)
        except ValueError as e:
            QMessageBox.information(self, "삽입할 수 없음", str(e))
            return
        self.sheet, self.styles = Sheet(cells), styles
        self.merges = shift_merges(self.merges, kind, t, l, b, r, COLS)
        self._clip = None                  # 복사해 둔 원래 위치가 바뀌었으므로 내부 복사 정보는 버림
        self.table.clearSpans()
        for row in range(self.table.rowCount()):   # 설명 줄 높이는 _fill 이 새 위치에 다시 맞춤
            self.table.setRowHeight(row, self.table.verticalHeader().defaultSectionSize())
        self._fill()
        self.table.clearSelection()
        if kind == 'row':
            rng = QTableWidgetSelectionRange(t, 0, b, COLS - 1)
        elif kind == 'col':
            rng = QTableWidgetSelectionRange(0, l, self.table.rowCount() - 1, r)
        else:
            rng = QTableWidgetSelectionRange(t, l, b, r)
        self.table.setCurrentCell(t, l)
        self.table.setRangeSelected(rng, True)
        self._show_current(); self._save()

    # ── 행 / 열 삭제 ───────────────────────────────────────────
    def _delete(self, kind):
        """선택 영역이 걸친 행/열을 통째로 지우고, 아래/오른쪽 내용을 당기며 수식 주소도 고침"""
        box = self._sel_box()
        if not box:
            return
        t, l, b, r = box
        cells, styles = delete_cells(self.sheet.cells, self.styles, kind, t, l, b, r)
        self.sheet, self.styles = Sheet(cells), styles
        self.merges = delete_merges(self.merges, kind, t, l, b, r)
        self._clip = None                  # 복사해 둔 원래 위치가 바뀌었으므로 내부 복사 정보는 버림
        self.table.clearSpans()
        for row in range(self.table.rowCount()):   # 설명 줄 높이는 _fill 이 새 위치에 다시 맞춤
            self.table.setRowHeight(row, self.table.verticalHeader().defaultSectionSize())
        self._fill()
        self.table.clearSelection()
        last_r = self.table.rowCount() - 1
        if kind == 'row':
            t = min(t, last_r)
            rng = QTableWidgetSelectionRange(t, 0, t, COLS - 1)
            self.table.setCurrentCell(t, l)
        else:
            l = min(l, COLS - 1)
            rng = QTableWidgetSelectionRange(0, l, last_r, l)
            self.table.setCurrentCell(t, l)
        self.table.setRangeSelected(rng, True)
        self._show_current(); self._save()

    # ── 셀 병합 ────────────────────────────────────────────────
    def _merge(self):
        """선택 영역을 한 칸으로 병합 (왼쪽 위 칸 내용만 남김, 엑셀과 같음)"""
        box = self._sel_box()
        if not box:
            return
        cells, styles, merges, area = merge_cells(self.sheet.cells, self.styles, self.merges, *box)
        if area is None:
            return
        lost = merge_lost(self.sheet.cells, *area)
        if lost and QMessageBox.question(
                self, "셀 병합",
                f"병합하면 왼쪽 위 칸({idx_to_col(area[1])}{area[0] + 1})의 내용만 남고 "
                f"나머지 {lost}칸의 내용은 지워집니다. 계속할까요?") != QMessageBox.Yes:
            return
        self.sheet, self.styles, self.merges = Sheet(cells), styles, merges
        self._clip = None
        self._fill()
        self.table.clearSelection()
        self.table.setCurrentCell(area[0], area[1])
        self._show_current(); self._save()

    def _unmerge(self):
        box = self._sel_box()
        if not box:
            return
        self.merges, n = unmerge_cells(self.merges, *box)
        if n:
            self._fill(); self._show_current(); self._save()


class MiniSheetWidget(QWidget):
    """날짜별 계산표 (시트 여러 장). load(path, title)로 날짜 전환, 입력할 때마다 자동 저장.
    ◫ 나란히 보기: 표를 좌/우 두 칸으로 나눠 Sheet1 | Sheet2 처럼 두 시트를 함께 봄."""

    def __init__(self, on_saved=None, on_close=None):
        super().__init__()
        self.on_saved, self.on_close = on_saved, on_close
        self.path = None
        self.sheets = self._blank_sheets()
        self.lang = 'ko'
        self._active = None       # 마지막으로 입력한 칸 (나란히 보기에서 왼쪽/오른쪽)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(0)

        hdr = QWidget(); hdr.setStyleSheet("background:#1a73e8;"); hdr.setFixedHeight(28)
        hl = QHBoxLayout(hdr); hl.setContentsMargins(10, 0, 6, 0)
        self.lbl_title = QLabel("📊 계산표")
        self.lbl_title.setStyleSheet("color:#fff;font-weight:700;font-size:12px;")
        self.lbl_saved = QLabel(""); self.lbl_saved.setStyleSheet("color:#cfe0ff;font-size:11px;")
        bss = ("QPushButton{border:1px solid #fff;border-radius:4px;color:#fff;"
               "background:transparent;font-size:11px;padding:0 8px;}"
               "QPushButton:hover{background:rgba(255,255,255,0.15);}"
               "QPushButton:checked{background:rgba(255,255,255,0.3);}")
        self.btn_split = QPushButton("◫ 나란히"); self.btn_split.setFixedHeight(20)
        self.btn_split.setStyleSheet(bss); self.btn_split.setCheckable(True)
        self.btn_split.setToolTip("시트 두 장을 좌/우로 나란히 보기 (Sheet1 | Sheet2)")
        self.btn_split.toggled.connect(self.set_split)
        self.btn_lang = QPushButton("🌐 English"); self.btn_lang.setFixedHeight(20)
        self.btn_lang.setStyleSheet(bss); self.btn_lang.setToolTip("양식 라벨 한글 ↔ 영어")
        self.btn_lang.clicked.connect(self.toggle_lang)
        btn_del = QPushButton("🗑 삭제"); btn_del.setFixedHeight(20); btn_del.setStyleSheet(bss)
        btn_del.clicked.connect(self._delete_all)
        btn_hide = QPushButton("✕ 닫기"); btn_hide.setFixedHeight(20); btn_hide.setStyleSheet(bss)
        btn_hide.clicked.connect(self._hide)
        hl.addWidget(self.lbl_title); hl.addStretch(); hl.addWidget(self.lbl_saved)
        hl.addSpacing(6)
        for b in (self.btn_split, self.btn_lang, btn_del, btn_hide):
            hl.addWidget(b)
        lay.addWidget(hdr)

        self.split = QSplitter(Qt.Horizontal); self.split.setChildrenCollapsible(False)
        self.panes = [_SheetPane(self, 0)]
        self.split.addWidget(self.panes[0])
        lay.addWidget(self.split)
        self.panes[0].sync_tabs()

    @staticmethod
    def _blank_sheets():
        return [{'name': f"Sheet{i + 1}", 'sheet': Sheet(), 'styles': {}} for i in range(SHEETS)]

    # 지금 입력 중인(마지막으로 포커스가 간) 칸 — 양식 넣기·외부 setFocus 대상
    @property
    def pane(self):
        return self._active if self._active in self.panes else self.panes[0]

    @property
    def table(self):
        return self.pane.table

    @property
    def sheet(self):
        return self.pane.sheet

    # ── 시트 추가 / 이름 / 나란히 보기 ─────────────────────────
    def add_sheet(self, pane=None):
        n = len(self.sheets) + 1
        names = {s['name'] for s in self.sheets}
        while f"Sheet{n}" in names:
            n += 1
        self.sheets.append({'name': f"Sheet{n}", 'sheet': Sheet(), 'styles': {}})
        for p in self.panes:
            p.sync_tabs()
        (pane or self.pane).show_sheet(len(self.sheets) - 1)
        self._save_file()

    def rename_sheet(self, i):
        if i < 0:
            return
        name, ok = QInputDialog.getText(self, "시트 이름", "새 이름:", text=self.sheets[i]['name'])
        name = name.strip()
        if ok and name and name != self.sheets[i]['name']:
            self.sheets[i]['name'] = name
            for p in self.panes:
                p.sync_tabs()
            self._save_file()

    def set_split(self, on):
        """좌/우 나란히 보기. 오른쪽 칸은 켤 때만 만들고, 끄면 해제 (메모리)."""
        if self.btn_split.isChecked() != on:
            self.btn_split.blockSignals(True); self.btn_split.setChecked(on); self.btn_split.blockSignals(False)
        if on and len(self.panes) == 1:
            left = self.panes[0]
            right = _SheetPane(self, 1 if left.idx == 0 else 0)   # Sheet1 | Sheet2
            self.panes.append(right)
            self.split.addWidget(right)
            right.sync_tabs(); right.show_sheet(right.idx)
            w = max(self.split.width(), 400)
            self.split.setSizes([w // 2, w - w // 2])
        elif not on and len(self.panes) == 2:
            right = self.panes.pop()
            right.hide(); right.setParent(None); right.deleteLater()

    # ── 날짜 전환 / 저장 ───────────────────────────────────────
    def load(self, path, title):
        self.path = path
        self.lbl_title.setText(f"📊 {title} 계산표")
        d = {}
        if path and os.path.exists(path):
            try:
                with open(path, encoding='utf-8') as f:
                    d = json.load(f)
            except Exception:
                d = {}
        self.sheets = self._blank_sheets()
        if d.get('sheets'):
            self.sheets = [{'name': s.get('name') or f"Sheet{i + 1}", 'sheet': Sheet(s.get('cells', {})),
                            'styles': dict(s.get('styles', {})), 'merges': _load_merges(s)}
                           for i, s in enumerate(d['sheets'])]
        elif d.get('cells'):                        # 예전 파일 (시트 1장) → Sheet1
            self.sheets[0]['sheet'] = Sheet(d['cells'])
            self.sheets[0]['styles'] = dict(d.get('styles', {}))
            self.sheets[0]['merges'] = _load_merges(d)
        self.lang = d.get('lang', 'ko')
        self.btn_lang.setText("🌐 한글" if self.lang == 'en' else "🌐 English")
        self.lbl_saved.setText("" if path else "⚠ 파일 저장 전이라 보관되지 않음")
        for i, p in enumerate(self.panes):
            p.sync_tabs(); p.show_sheet(min(i, len(self.sheets) - 1))

    def has_data(self):
        return any(s['sheet'].cells for s in self.sheets)

    def _save(self, origin=None):
        """칸이 바뀐 뒤 호출: 같은 시트를 보고 있는 다른 칸도 새로 그리고 파일 저장"""
        for p in self.panes:
            if p is not origin and origin is not None and p.idx == origin.idx:
                p._fill(); p._show_current()
        self._save_file()

    def _save_file(self):
        if not self.path:
            return
        try:
            if self.has_data():
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                out = []
                for s in self.sheets:
                    cells = s['sheet'].cells
                    out.append({'name': s['name'], 'cells': cells,
                                'styles': {k: v for k, v in s['styles'].items()
                                           if k in cells or v == 'input'}})
                    if s.get('merges'):
                        out[-1]['merges'] = [merge_to_str(m) for m in s['merges']]
                with open(self.path, 'w', encoding='utf-8') as f:
                    json.dump({'sheets': out, 'lang': self.lang}, f, ensure_ascii=False, indent=1)
            elif os.path.exists(self.path):
                os.remove(self.path)          # 비우면 파일도 정리 → 날짜 표시도 사라짐
            self.lbl_saved.setText("저장됨 ✓")
            if self.on_saved:
                self.on_saved()
        except Exception as e:
            self.lbl_saved.setText(f"저장 오류: {e}")

    # ── 양식 삽입 ──────────────────────────────────────────────
    def insert_option_form(self, strategy):
        """지금 보고 있는 시트의 기존 내용 아래(한 줄 띄우고)에 옵션 매수 양식 추가"""
        p = self.pane
        used = [split_ref(k)[0] for k in p.sheet.cells]
        top = (max(used) + 2) if used else 0
        cells, styles = option_template(strategy, top)
        if self.lang == 'en':
            cells = {k: (translate_label(v, True) if styles.get(k) in ('title', 'label', 'note', 'memo') else
                         v.replace('=OPTWARN(0,', '=OPTWARN(1,') if styles.get(k) == 'warn' else v)
                     for k, v in cells.items()}
        for k, v in cells.items():
            p.sheet.set(k, v)
        p.styles.update(styles)
        p._fill()
        first_input = next(k for k, s in styles.items() if s == 'input')
        r, c = split_ref(first_input)
        p.table.setCurrentCell(r, c)
        p.table.scrollToItem(p.table.item(r, c))
        p.table.setFocus()
        self._save(p)

    def toggle_lang(self):
        """양식 라벨(제목/항목/단위)을 한글 ↔ 영어로 전환 (모든 시트). 수식과 값은 그대로."""
        to_en = self.lang != 'en'
        for s in self.sheets:
            sheet, sty = s['sheet'], s['styles']
            for ref, st in sty.items():
                raw = sheet.cells.get(ref)
                if raw and st in ('title', 'label', 'note', 'memo') and not raw.startswith('='):
                    sheet.set(ref, translate_label(raw, to_en))
            for ref, st in sty.items():                # 경고 문장 언어
                raw = sheet.cells.get(ref, '')
                if st == 'warn' and raw.startswith('=OPTWARN('):
                    sheet.set(ref, '=OPTWARN(' + ('1' if to_en else '0') + raw[len('=OPTWARN(') + 1:])
        self.lang = 'en' if to_en else 'ko'
        self.btn_lang.setText("🌐 한글" if to_en else "🌐 English")
        for p in self.panes:
            p._fill(); p._show_current()
        if self.has_data():
            self._save_file()

    def _delete_all(self):
        if not self.has_data():
            self._hide(); return
        if QMessageBox.question(self, "계산표 삭제", "이 날짜의 계산표(모든 시트)를 지울까요?") \
                != QMessageBox.Yes:
            return
        self.sheets = self._blank_sheets()
        for p in self.panes:
            p.sync_tabs(); p.show_sheet(p.idx)
        self._save_file(); self._hide()

    def _hide(self):
        self.hide()
        if self.on_close:
            self.on_close()


def sheet_path_for(memo_path):
    """'.../12.02_월요일.html' → '.../12.02_월요일.sheet.json'"""
    if not memo_path:
        return None
    return os.path.splitext(memo_path)[0] + '.sheet.json'
