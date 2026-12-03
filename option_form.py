"""
option_form.py — 옵션 매수 폼 (날짜 우클릭 → 📈 옵션 매수 폼)

입력: 전략, 매수 행사가, 매수 프리미엄, (스프레드: 매도 행사가, 매도 프리미엄),
      수량(계약), 목표 수익률(%), 수수료(원, 왕복 합계), 거래승수
자동: 목표 매도, 예상 손익, 손익분기점, 최대 손실, (스프레드) 최대 이익

계산 규칙 (프리미엄은 pt 단위, 금액 = pt × 수량 × 승수)
  순 프리미엄 = 매수 프리미엄 − 매도 프리미엄(스프레드만)
  목표 매도   = 순 프리미엄 × (1 + 목표 수익률)   (스프레드는 행사가 폭이 상한)
  예상 손익   = (목표 매도 − 순 프리미엄) × 수량 × 승수 − 수수료
  손익분기점  = 콜: 매수 행사가 + 순 프리미엄 / 풋: 매수 행사가 − 순 프리미엄
저장: 날짜 메모 옆 'MM.DD_요일.option.json'
"""
import json, os

STRATEGIES = ["콜 매수", "풋 매수", "콜 스프레드", "풋 스프레드"]
DEFAULT_MULT = 250000          # KOSPI200 옵션 거래승수 (원/pt)


def calc_option(d):
    """d: 입력 dict → 결과 dict (Qt 없이 테스트 가능)"""
    st = d.get('strategy', STRATEGIES[0])
    spread = '스프레드' in st
    is_call = st.startswith('콜')
    k1, p1 = d.get('buy_strike', 0.0), d.get('buy_premium', 0.0)
    k2, p2 = d.get('sell_strike', 0.0), d.get('sell_premium', 0.0)
    qty, tgt = d.get('qty', 0.0), d.get('target_pct', 0.0) / 100
    fee, mult = d.get('fee', 0.0), d.get('mult', DEFAULT_MULT) or DEFAULT_MULT

    net = p1 - p2 if spread else p1
    target = net * (1 + tgt)
    width = abs(k2 - k1) if spread else None
    capped = spread and target > width
    if capped:
        target = width
    unit = qty * mult
    r = {
        'net_premium': net,
        'target_sell': target,
        'pnl':         (target - net) * unit - fee,
        'bep':         k1 + net if is_call else k1 - net,
        'max_loss':    -(net * unit + fee),
        'max_profit':  ((width - net) * unit - fee) if spread else None,
        'capped':      capped,
        'cost':        net * unit,
    }
    return r


def option_path_for(memo_path):
    if not memo_path:
        return None
    return os.path.splitext(memo_path)[0] + '.option.json'


# ────────────────────────────────────────────────────────────────
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
                             QDoubleSpinBox, QComboBox, QPushButton, QFrame, QWidget)


def _won(v):
    return f"{v:+,.0f}원" if v else "0원"


class OptionFormDialog(QDialog):
    FIELDS = [  # key, 라벨, 소수점, 최대값, 단위
        ('buy_strike',   "매수 행사가",   2, 100000, " pt"),
        ('buy_premium',  "매수 프리미엄", 2, 100000, " pt"),
        ('sell_strike',  "매도 행사가",   2, 100000, " pt"),
        ('sell_premium', "매도 프리미엄", 2, 100000, " pt"),
        ('qty',          "수량",          0, 1e6,    " 계약"),
        ('target_pct',   "목표 수익률",   1, 10000,  " %"),
        ('fee',          "수수료 (왕복)", 0, 1e9,    " 원"),
        ('mult',         "거래승수",      0, 1e9,    " 원/pt"),
    ]

    def __init__(self, parent, path, title, on_saved=None):
        super().__init__(parent)
        self.path, self.on_saved = path, on_saved
        self.setWindowTitle(f"📈 옵션 매수 폼 — {title}")
        self.resize(400, 520)
        self._loading = True

        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        self.cmb = QComboBox(); self.cmb.addItems(STRATEGIES)
        form.addRow("전략", self.cmb)
        self.inp, self._rows = {}, {}
        for key, label, dec, mx, suf in self.FIELDS:
            sp = QDoubleSpinBox()
            sp.setDecimals(dec); sp.setRange(0, mx); sp.setSuffix(suf)
            sp.setGroupSeparatorShown(True)
            sp.setMinimumWidth(170)
            if key == 'mult':
                sp.setValue(DEFAULT_MULT)
            self.inp[key] = sp
            lbl = QLabel(label)
            form.addRow(lbl, sp)
            self._rows[key] = (lbl, sp)
        lay.addLayout(form)

        line = QFrame(); line.setFrameShape(QFrame.HLine); line.setStyleSheet("color:#ddd;")
        lay.addWidget(line)

        out = QFormLayout(); out.setLabelAlignment(Qt.AlignRight)
        self.out = {}
        for key, label in [('target_sell', "목표 매도"), ('pnl', "예상 손익"),
                           ('bep', "손익분기점"), ('cost', "투입 프리미엄"),
                           ('max_loss', "최대 손실"), ('max_profit', "최대 이익")]:
            v = QLabel("-"); v.setTextInteractionFlags(Qt.TextSelectableByMouse)
            v.setStyleSheet("font-weight:700;font-size:13px;")
            lbl = QLabel(label)
            out.addRow(lbl, v)
            self.out[key] = (lbl, v)
        lay.addLayout(out)
        self.lbl_note = QLabel(""); self.lbl_note.setStyleSheet("color:#c62828;font-size:11px;")
        lay.addWidget(self.lbl_note)
        lay.addStretch()

        bottom = QHBoxLayout()
        self.lbl_saved = QLabel(""); self.lbl_saved.setStyleSheet("color:#0f9d58;font-size:11px;")
        btn_del = QPushButton("🗑 폼 삭제"); btn_del.clicked.connect(self._delete)
        btn_close = QPushButton("닫기"); btn_close.clicked.connect(self.close)
        bottom.addWidget(self.lbl_saved); bottom.addStretch()
        bottom.addWidget(btn_del); bottom.addWidget(btn_close)
        lay.addLayout(bottom)

        self._load()
        self.cmb.currentIndexChanged.connect(self._changed)
        for sp in self.inp.values():
            sp.valueChanged.connect(self._changed)
        self._loading = False
        self._recalc()
        if not self.path:
            self.lbl_saved.setText("⚠ 날짜가 선택되지 않아 저장되지 않습니다")

    def data(self):
        d = {k: sp.value() for k, sp in self.inp.items()}
        d['strategy'] = self.cmb.currentText()
        return d

    def _load(self):
        if not (self.path and os.path.exists(self.path)):
            return
        try:
            with open(self.path, encoding='utf-8') as f:
                d = json.load(f)
        except Exception:
            return
        if d.get('strategy') in STRATEGIES:
            self.cmb.setCurrentText(d['strategy'])
        for k, sp in self.inp.items():
            if isinstance(d.get(k), (int, float)):
                sp.setValue(d[k])

    def _changed(self, *_):
        if self._loading:
            return
        self._recalc()
        self._save()

    def _recalc(self):
        d = self.data()
        spread = '스프레드' in d['strategy']
        for k in ('sell_strike', 'sell_premium'):
            for w in self._rows[k]:
                w.setVisible(spread)
        for w in self.out['max_profit']:
            w.setVisible(spread)
        r = calc_option(d)
        unit = "pt"
        self.out['target_sell'][1].setText(f"{r['target_sell']:,.2f} {unit}")
        pnl = self.out['pnl'][1]
        pnl.setText(_won(r['pnl']))
        pnl.setStyleSheet("font-weight:700;font-size:14px;color:%s;" %
                          ('#c62828' if r['pnl'] > 0 else '#1565c0' if r['pnl'] < 0 else '#000'))
        self.out['bep'][1].setText(f"{r['bep']:,.2f} {unit}")
        self.out['cost'][1].setText(f"{r['cost']:,.0f}원")
        self.out['max_loss'][1].setText(_won(r['max_loss']))
        if r['max_profit'] is not None:
            self.out['max_profit'][1].setText(_won(r['max_profit']))
        notes = []
        if spread and d['sell_premium'] > d['buy_premium']:
            notes.append("매도 프리미엄이 매수 프리미엄보다 큽니다 (순 수취 스프레드).")
        if r['capped']:
            notes.append("목표 매도가 행사가 폭을 넘어 최대값(행사가 폭)으로 맞췄습니다.")
        self.lbl_note.setText("\n".join(notes))

    def _save(self):
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            d = self.data()
            d['result'] = {k: v for k, v in calc_option(d).items() if k != 'capped'}
            with open(self.path, 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            self.lbl_saved.setText("저장됨 ✓")
            if self.on_saved:
                self.on_saved()
        except Exception as e:
            self.lbl_saved.setText(f"저장 오류: {e}")

    def _delete(self):
        if self.path and os.path.exists(self.path):
            os.remove(self.path)
            if self.on_saved:
                self.on_saved()
        self.close()
