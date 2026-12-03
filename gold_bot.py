#!/usr/bin/env python3
"""
Gold Structure Bot — วิเคราะห์ราคาทองหลาย Timeframe (5m–1M)
หลักการ: Market Structure (Swing / BOS / ChoCH), Fibonacci (OTE 0.618–0.786),
Order Block, Fair Value Gap, Premium/Discount, ATR
ผลลัพธ์: สรุปในหน้าจอ + รายงาน gold_report.html (กราฟทุก TF) + แจ้ง LINE (ถ้าตั้งค่า)

ใช้งาน (Windows + เปิด MT5 ล็อกอินไว้):
  pip install MetaTrader5 pandas numpy
  python gold_bot.py                  # แผนรายวัน ราคาสดจาก MT5 (Bias 1D/4H, Setup 1H, Trigger 15m/5m)
  python gold_bot.py --mode week      # แผนรายสัปดาห์ (Bias 1W/1D, Setup 4H, Trigger 1H/15m)
  python gold_bot.py --watch 5        # รันซ้ำทุก 5 นาที แจ้งเมื่อสัญญาณเปลี่ยน
  python gold_bot.py --symbol XAUUSDm # ระบุชื่อสัญลักษณ์เอง ถ้าค้นหาอัตโนมัติไม่เจอ
  python gold_bot.py --source yahoo   # สำรอง: GC=F จาก Yahoo (ล่าช้า ~30 นาที, ต้อง pip install yfinance)

ใช้งานบนคลาวด์ (GitHub Actions) ดู README.md:
  TWELVE_API_KEY=xxx python gold_bot.py --source twelvedata --mode both --out site/index.html --no-open
"""
import argparse, json, os, sys, time, webbrowser, urllib.request, urllib.parse
import datetime as dt
import numpy as np
import pandas as pd

# key: (yfinance interval, period, pivot length, resample rule)
TFS = {
    "1M":  ("1mo", "max",  2, None),
    "1W":  ("1wk", "10y",  3, None),
    "1D":  ("1d",  "2y",   4, None),
    "4H":  ("60m", "180d", 3, "4h"),
    "1H":  ("60m", "60d",  4, None),
    "15m": ("15m", "20d",  3, None),
    "5m":  ("5m",  "5d",   3, None),
}
MODES = {
    "day":  {"name": "รายวัน",    "bias": ["1D", "4H"], "setup": "1H", "trigger": ["15m", "5m"]},
    "week": {"name": "รายสัปดาห์", "bias": ["1W", "1D"], "setup": "4H", "trigger": ["1H", "15m"]},
}
FIB_R = [0, 0.236, 0.382, 0.5, 0.618, 0.705, 0.786, 1]
FIB_X = [-0.272, -0.618]          # extension เป้ากำไร
THAI_FACTOR = 15.244 * 0.965 / 31.1035   # 1 บาททองคำ 96.5% เทียบ 1 troy oz
BKK = dt.timezone(dt.timedelta(hours=7))
def now_bkk(): return dt.datetime.now(BKK)


# ---------------- ข้อมูล ----------------
def fetch(symbol, tf):
    import yfinance as yf
    iv, per, _, rs = TFS[tf]
    df = yf.Ticker(symbol).history(interval=iv, period=per, auto_adjust=False)
    if df is None or df.empty:
        raise RuntimeError(f"ดึงข้อมูล {symbol} {tf} ไม่ได้")
    df = df[["Open", "High", "Low", "Close"]].dropna()
    if rs:
        df = df.resample(rs).agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
    return df


class MT5Feed:
    """ดึงราคาจริงจากโปรแกรม MetaTrader 5 ที่เปิดและล็อกอินอยู่ในเครื่อง (Windows)"""
    COUNT = {"1M": 240, "1W": 500, "1D": 600, "4H": 800, "1H": 1000, "15m": 800, "5m": 800}

    def __init__(self, symbol="auto", terminal=None, server_gmt=None):
        try:
            import MetaTrader5 as mt5
        except ImportError:
            sys.exit("ยังไม่ได้ติดตั้งแพ็กเกจ MT5: pip install MetaTrader5  (ใช้ได้เฉพาะ Windows)")
        self.mt5 = mt5
        ok = mt5.initialize(path=terminal) if terminal else mt5.initialize()
        if not ok:
            sys.exit(f"เชื่อม MT5 ไม่ได้ ({mt5.last_error()}) — เปิดโปรแกรม MT5 และล็อกอินบัญชีก่อน")
        self.TF = {"1M": mt5.TIMEFRAME_MN1, "1W": mt5.TIMEFRAME_W1, "1D": mt5.TIMEFRAME_D1,
                   "4H": mt5.TIMEFRAME_H4, "1H": mt5.TIMEFRAME_H1, "15m": mt5.TIMEFRAME_M15, "5m": mt5.TIMEFRAME_M5}
        self.symbol = self._find_symbol() if symbol == "auto" else symbol
        if not mt5.symbol_select(self.symbol, True):
            sys.exit(f"ไม่พบสัญลักษณ์ {self.symbol} ในโบรกเกอร์นี้ — ลองระบุ --symbol ให้ตรงกับชื่อใน Market Watch")
        self.offset = server_gmt * 3600 if server_gmt is not None else self._server_offset()

    def _find_symbol(self):
        names = [s.name for s in (self.mt5.symbols_get() or [])]
        for rule in (lambda n: n == "XAUUSD", lambda n: n.startswith("XAUUSD"),
                     lambda n: n.upper() in ("GOLD", "GOLD.") or n.upper().startswith("GOLD"), lambda n: "XAUUSD" in n):
            hit = [n for n in names if rule(n)]
            if hit:
                return sorted(hit, key=len)[0]
        sys.exit("หาสัญลักษณ์ทองไม่เจอ — ระบุเองด้วย --symbol เช่น --symbol XAUUSDm")

    def _server_offset(self):
        """เวลาเซิร์ฟเวอร์โบรกเกอร์ต่างจาก UTC กี่ชั่วโมง (ใช้แปลงกราฟเป็นเวลาไทย)"""
        t = self.mt5.symbol_info_tick(self.symbol)
        if not t:
            return 0
        d = t.time - time.time()
        h = round(d / 3600)
        if abs(d - h * 3600) > 300 or not -12 <= h <= 14:   # ตลาดปิด/tick เก่า → เดาไม่ได้
            print("แจ้ง: คำนวณเวลาเซิร์ฟเวอร์ไม่ได้ (ตลาดอาจปิด) ใช้ GMT+2 — ระบุเองได้ด้วย --server-gmt")
            return 2 * 3600
        return h * 3600

    def price(self):
        t = self.mt5.symbol_info_tick(self.symbol)
        return float(t.bid) if t and t.bid else None

    def bars(self, tf):
        # start_pos=1 = ใช้เฉพาะแท่งที่ปิดแล้ว ป้องกันสัญญาณกระพริบ (repaint)
        r = None
        for _ in range(3):
            r = self.mt5.copy_rates_from_pos(self.symbol, self.TF[tf], 1, self.COUNT[tf])
            if r is not None and len(r) > 50:
                break
            time.sleep(1)
        if r is None or len(r) < 50:
            raise RuntimeError(f"MT5 ส่งข้อมูล {self.symbol} {tf} ไม่พอ ({self.mt5.last_error()}) — เปิดกราฟ TF นี้ใน MT5 ครั้งหนึ่งเพื่อโหลดประวัติ")
        df = pd.DataFrame(r)
        df.index = pd.to_datetime(df["time"] - self.offset, unit="s", utc=True)
        return df.rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close"})[["Open", "High", "Low", "Close"]]

    def usdthb(self):
        for n in ("USDTHB", "USDTHBm", "USDTHB."):
            if self.mt5.symbol_select(n, True):
                t = self.mt5.symbol_info_tick(n)
                if t and t.bid:
                    return float(t.bid)
        return None


class TwelveFeed:
    """ดึงราคา XAU/USD จาก Twelve Data (แผนฟรี 8 เครดิต/นาที, 800/วัน)
    TF เล็ก (5m/15m/1H) ดึงใหม่ทุกครั้ง, TF ใหญ่ (4H/1D/1W/1M) และ USD/THB ดึงใหม่ชั่วโมงละครั้ง"""
    IV = {"1M": "1month", "1W": "1week", "1D": "1day", "4H": "4h", "1H": "1h", "15m": "15min", "5m": "5min"}
    LIVE = {"5m", "15m", "1H"}

    def __init__(self, key, symbol="XAU/USD", cache="cache", htf_minutes=55):
        if not key:
            sys.exit("ไม่พบ API key — ตั้งค่า TWELVE_API_KEY ก่อน")
        self.key, self.symbol, self.cache, self.ttl = key, symbol, cache, htf_minutes * 60
        os.makedirs(cache, exist_ok=True)
        self.meta_path = os.path.join(cache, "meta.json")
        try:
            self.meta = json.load(open(self.meta_path, encoding="utf-8"))
        except Exception:
            self.meta = {}
        self.calls, self.full = [], {}

    def _request(self, params):
        now = time.time()
        self.calls = [t for t in self.calls if now - t < 60]
        if len(self.calls) >= 7:                       # กันชนเพดาน 8 ครั้ง/นาที
            time.sleep(max(0, 61 - (now - self.calls[0])))
        q = dict(params, apikey=self.key, timezone="UTC", format="JSON")
        url = "https://api.twelvedata.com/time_series?" + urllib.parse.urlencode(q)
        for attempt in range(2):
            self.calls.append(time.time())
            with urllib.request.urlopen(url, timeout=30) as r:
                js = json.load(r)
            if js.get("status") == "error":
                if js.get("code") == 429 and attempt == 0:
                    time.sleep(62); continue
                raise RuntimeError(f"Twelve Data: {js.get('message')}")
            return js["values"]

    def _load(self, name, params, always):
        path = os.path.join(self.cache, f"{name}.csv")
        age = time.time() - self.meta.get(name, 0)
        if not always and age < self.ttl and os.path.exists(path):
            df = pd.read_csv(path, index_col=0)
        else:
            try:
                v = self._request(params)
                df = pd.DataFrame(v).iloc[::-1].set_index("datetime")
                df = df[["open", "high", "low", "close"]].astype(float)
                df.columns = ["Open", "High", "Low", "Close"]
                df.to_csv(path)
                self.meta[name] = time.time()
                json.dump(self.meta, open(self.meta_path, "w", encoding="utf-8"))
            except Exception as ex:
                if not os.path.exists(path):
                    raise
                print(f"แจ้ง: ใช้ข้อมูล {name} ชุดเดิม ({ex})")
                df = pd.read_csv(path, index_col=0)
        df.index = pd.to_datetime(df.index, utc=True)
        return df

    def bars(self, tf):
        n = 240 if tf == "1M" else 500
        df = self._load(tf, {"symbol": self.symbol, "interval": self.IV[tf], "outputsize": n}, tf in self.LIVE)
        self.full[tf] = df
        return df.iloc[:-1]          # ตัดแท่งที่ยังไม่ปิด ป้องกันสัญญาณกระพริบ

    def price(self):
        df = self.full.get("5m")
        return float(df.Close.iloc[-1]) if df is not None else None

    def usdthb(self):
        try:
            df = self._load("USDTHB", {"symbol": "USD/THB", "interval": "1day", "outputsize": 3}, False)
            return float(df.Close.iloc[-1])
        except Exception:
            return None


def demo_data(tf, seed=7):
    """ข้อมูลจำลองสำหรับทดสอบโค้ด (ไม่ใช่ราคาจริง)"""
    step = {"1M": "30D", "1W": "7D", "1D": "1D", "4H": "4h", "1H": "1h", "15m": "15min", "5m": "5min"}[tf]
    vol = {"1M": 60, "1W": 30, "1D": 14, "4H": 7, "1H": 4, "15m": 2, "5m": 1.2}[tf]
    rng = np.random.default_rng(seed + len(tf))
    n = 400
    c = 4000 + np.cumsum(rng.normal(0.15 * vol / 5, vol, n))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + rng.random(n) * vol * 0.6
    l = np.minimum(o, c) - rng.random(n) * vol * 0.6
    idx = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("min"), periods=n, freq=step)
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c}, index=idx)


# ---------------- เครื่องมือวิเคราะห์ ----------------
def atr(df, n=14):
    h, l, c = df.High, df.Low, df.Close
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return float(tr.rolling(n).mean().iloc[-1])


def pivots(df, n):
    h, l = df.High.values, df.Low.values
    ph, pl = [], []
    for i in range(n, len(df) - n):
        if h[i] == h[i - n:i + n + 1].max():
            ph.append(i)
        if l[i] == l[i - n:i + n + 1].min():
            pl.append(i)
    return ph, pl


def structure(df, n):
    """ไล่ปิดแท่งเทียบ swing ล่าสุดที่ยังไม่ถูกเบรก: เบรกตามเทรนด์ = BOS, เบรกสวนเทรนด์ = ChoCH"""
    h, l, c = df.High.values, df.Low.values, df.Close.values
    ph, pl = pivots(df, n)
    phs, pls = set(ph), set(pl)
    trend, last_h, last_l, ev = 0, None, None, []
    for i in range(len(df)):
        j = i - n                      # pivot ยืนยันได้หลังผ่านไป n แท่ง
        if j >= 0:
            if j in phs: last_h = j
            if j in pls: last_l = j
        if last_h is not None and c[i] > h[last_h]:
            ev.append({"i": i, "kind": "ChoCH" if trend == -1 else "BOS", "dir": 1, "level": float(h[last_h]), "piv": last_h})
            trend, last_h = 1, None
        elif last_l is not None and c[i] < l[last_l]:
            ev.append({"i": i, "kind": "ChoCH" if trend == 1 else "BOS", "dir": -1, "level": float(l[last_l]), "piv": last_l})
            trend, last_l = -1, None
    return trend, ev, ph, pl


def leg_and_fib(df, trend, ev):
    """ขา impulse ล่าสุดตามเทรนด์ → ระดับ Fibonacci (0 = ปลายขา, 1 = จุดเริ่มขา)"""
    last = next((e for e in reversed(ev) if e["dir"] == trend), None)
    if not last or trend == 0:
        return None
    h, l = df.High.values, df.Low.values
    a, b = last["piv"], last["i"]
    if trend == 1:
        o_idx = a + int(np.argmin(l[a:b + 1])); origin = float(l[o_idx])
        x_idx = b + int(np.argmax(h[b:]));      extreme = float(h[x_idx])
    else:
        o_idx = a + int(np.argmax(h[a:b + 1])); origin = float(h[o_idx])
        x_idx = b + int(np.argmin(l[b:]));      extreme = float(l[x_idx])
    rng = extreme - origin
    lv = {str(r): extreme - r * rng for r in FIB_R + FIB_X}
    return {"origin": origin, "extreme": extreme, "o_idx": o_idx, "x_idx": x_idx, "levels": lv}


def order_block(df, trend, fib):
    """แท่งสีตรงข้ามแท่งสุดท้ายก่อนเริ่มขา impulse"""
    if not fib: return None
    o, c = df.Open.values, df.Close.values
    k0 = fib["o_idx"]
    for k in range(min(k0 + 2, len(df) - 1), max(k0 - 6, 0), -1):
        if (trend == 1 and c[k] < o[k]) or (trend == -1 and c[k] > o[k]):
            return {"low": float(df.Low.values[k]), "high": float(df.High.values[k]), "i": k}
    return None


def fvg(df, trend, lookback=120):
    """FVG ฝั่งเทรนด์ที่ยังไม่ถูกเติมเต็ม ใกล้ราคาปัจจุบันที่สุด"""
    h, l = df.High.values, df.Low.values
    n, px, best = len(df), df.Close.values[-1], None
    for k in range(max(2, n - lookback), n):
        if trend == 1 and l[k] > h[k - 2]:
            lo, hi = h[k - 2], l[k]
            if k + 1 >= n or l[k + 1:].min() > lo:
                if hi <= px and (best is None or hi > best["high"]):
                    best = {"low": float(lo), "high": float(hi), "i": k}
        if trend == -1 and h[k] < l[k - 2]:
            lo, hi = h[k], l[k - 2]
            if k + 1 >= n or h[k + 1:].max() < hi:
                if lo >= px and (best is None or lo < best["low"]):
                    best = {"low": float(lo), "high": float(hi), "i": k}
    return best


def analyze(df, tf):
    n = TFS[tf][2]
    trend, ev, ph, pl = structure(df, n)
    fib = leg_and_fib(df, trend, ev)
    px = float(df.Close.iloc[-1])
    zone = None
    if fib:
        pos = (px - fib["origin"]) / (fib["extreme"] - fib["origin"])   # 1 = ปลายขา, 0 = จุดเริ่ม
        zone = "Premium" if (pos > 0.5) == (trend == 1) else "Discount"
        fib["retrace"] = 1 - pos
    return {"tf": tf, "df": df, "price": px, "trend": trend, "events": ev, "ph": ph, "pl": pl,
            "fib": fib, "zone": zone, "ob": order_block(df, trend, fib), "fvg": fvg(df, trend),
            "atr": atr(df), "bars_since": (len(df) - 1 - ev[-1]["i"]) if ev else None}


# ---------------- แผนการเทรด ----------------
def tname(t): return {1: "ขาขึ้น", -1: "ขาลง", 0: "ไม่ชัด"}[t]


def build_plan(R, mode):
    m = MODES[mode]
    b = [R[t]["trend"] for t in m["bias"]]
    if b[0] == b[1] and b[0] != 0:
        bias, conf = b[0], "แข็งแรง"
    elif b[0] != 0 and b[1] == 0:
        bias, conf = b[0], "ปานกลาง"
    else:
        bias, conf = 0, "ขัดแย้ง"
    plan = {"mode": m["name"], "bias": bias, "conf": conf, "bias_tfs": m["bias"],
            "setup_tf": m["setup"], "trigger_tfs": m["trigger"]}
    if bias == 0:
        plan["status"] = f"TF ใหญ่ ({' / '.join(m['bias'])}) ขัดแย้งกัน — ไม่เปิดสถานะ รอให้โครงสร้างชัด"
        plan["action"] = "WAIT"
        return plan
    s = R[m["setup"]]
    src = s if s["trend"] == bias and s["fib"] else R[m["bias"][1]]
    if src["trend"] != bias or not src["fib"]:
        plan.update(status="ยังไม่มีขา impulse ตาม Bias ให้วัด Fibonacci — รอ", action="WAIT")
        return plan
    f, lv, a = src["fib"], src["fib"]["levels"], src["atr"]
    px = R["5m"]["price"] if "5m" in R else src["price"]
    z1, z2 = lv["0.618"], lv["0.786"]
    zlo, zhi = min(z1, z2), max(z1, z2)
    entry = lv["0.705"]
    sl = f["origin"] - bias * 0.5 * a
    tp = [f["extreme"], lv["-0.272"], lv["-0.618"]]
    risk = abs(entry - sl)
    rr = [abs(t - entry) / risk if risk else 0 for t in tp]
    conf_z = []
    for nm, zz in (("Order Block", src["ob"]), ("FVG", src["fvg"])):
        if zz and zz["low"] <= zhi and zz["high"] >= zlo:
            conf_z.append(f"{nm} {zz['low']:.2f}–{zz['high']:.2f}")
    trig = None
    for t in m["trigger"]:
        e = R[t]["events"][-1] if R[t]["events"] else None
        if e and e["dir"] == bias and R[t]["bars_since"] is not None and R[t]["bars_since"] <= 12:
            trig = f"{e['kind']} {'ขึ้น' if bias == 1 else 'ลง'} บน {t} ({R[t]['bars_since']} แท่งที่แล้ว)"
            break
    side = "BUY" if bias == 1 else "SELL"
    in_zone = zlo <= px <= zhi
    beyond = (px < f["origin"]) if bias == 1 else (px > f["origin"])
    before = (px > zhi) if bias == 1 else (px < zlo)
    if beyond:
        status, action = f"ราคาหลุดจุดเริ่มขา ({f['origin']:.2f}) — Setup นี้ใช้ไม่ได้แล้ว รอโครงสร้างใหม่", "WAIT"
    elif in_zone and trig:
        status, action = f"ราคาอยู่ในโซน OTE และมี {trig} — เข้า {side} ได้ตามแผน", side
    elif in_zone:
        status, action = f"ราคาอยู่ในโซน OTE แล้ว — รอ ChoCH ฝั่ง{'ขึ้น' if bias == 1 else 'ลง'} บน {' / '.join(m['trigger'])} ยืนยันก่อนเข้า", f"WATCH {side}"
    elif before:
        status, action = f"ราคายังไม่ย่อถึงโซน — ตั้ง Limit {side} ที่ {entry:.2f} หรือรอราคาเข้าโซน {zlo:.2f}–{zhi:.2f}", f"PENDING {side}"
    else:
        status, action = "ราคาย่อลึกเกิน 0.786 แต่ยังไม่หลุดจุดเริ่มขา — ความเสี่ยงสูง รอ ChoCH ยืนยันเท่านั้น", f"WATCH {side}"
    plan.update(side=side, src_tf=src["tf"], price=px, zone=(zlo, zhi), entry=entry, sl=sl, tp=tp, rr=rr,
                confluence=conf_z, trigger=trig, status=status, action=action, atr=a,
                fib_leg=(f["origin"], f["extreme"]))
    return plan


def summary_text(R, plan, symbol, thai=None):
    L = [f"Gold Structure Bot | {symbol} | {now_bkk():%d/%m/%Y %H:%M}",
         f"ราคาล่าสุด: {plan.get('price', R['5m']['price']):.2f}"]
    if thai: L.append(f"ทองแท่ง 96.5% (ประมาณจาก Spot): ~{thai:,.0f} บาท/บาททองคำ")
    L.append("")
    L.append("โครงสร้างแต่ละ TF:")
    for tf, r in R.items():
        e = r["events"][-1] if r["events"] else None
        last = f"{e['kind']} {'↑' if e['dir'] == 1 else '↓'} @{e['level']:.2f}" if e else "-"
        L.append(f"  {tf:>3}: {tname(r['trend']):<6} | ล่าสุด {last:<20} | {r['zone'] or '-'}")
    L.append("")
    L.append(f"แผน{plan['mode']}: Bias {tname(plan['bias'])} ({plan['conf']})")
    if "entry" in plan:
        L += [f"  Fibonacci จาก {plan['src_tf']}: {plan['fib_leg'][0]:.2f} → {plan['fib_leg'][1]:.2f}",
              f"  โซน OTE: {plan['zone'][0]:.2f} – {plan['zone'][1]:.2f}",
              f"  Entry {plan['side']}: {plan['entry']:.2f} | SL: {plan['sl']:.2f}",
              f"  TP1 {plan['tp'][0]:.2f} (RR {plan['rr'][0]:.1f}) | TP2 {plan['tp'][1]:.2f} (RR {plan['rr'][1]:.1f}) | TP3 {plan['tp'][2]:.2f} (RR {plan['rr'][2]:.1f})"]
        if plan["confluence"]: L.append("  Confluence: " + ", ".join(plan["confluence"]))
    L.append(f"สถานะ: {plan['status']}")
    return "\n".join(L)


# ---------------- รายงาน HTML ----------------
def chart_payload(r, bars=300):
    df = r["df"].iloc[-bars:]
    off = len(r["df"]) - len(df)
    ts = (df.index.tz_convert("Asia/Bangkok").tz_localize(None).astype("int64") // 10**9).tolist() \
        if df.index.tz is not None else (df.index.astype("int64") // 10**9).tolist()
    candles = [{"time": int(t), "open": round(o, 2), "high": round(h, 2), "low": round(l, 2), "close": round(c, 2)}
               for t, o, h, l, c in zip(ts, df.Open, df.High, df.Low, df.Close)]
    marks = []
    for e in r["events"]:
        k = e["i"] - off
        if k >= 0:
            marks.append({"time": ts[k], "position": "belowBar" if e["dir"] == 1 else "aboveBar",
                          "color": "#16a34a" if e["dir"] == 1 else "#dc2626",
                          "shape": "arrowUp" if e["dir"] == 1 else "arrowDown", "text": e["kind"]})
    lines = []
    if r["fib"]:
        for k, v in r["fib"]["levels"].items():
            lines.append({"price": round(v, 2), "title": f"Fib {k}", "color": "#c8a24a" if k in ("0.618", "0.705", "0.786") else "#8a8f98"})
    for nm, z, col in (("OB", r["ob"], "#7c3aed"), ("FVG", r["fvg"], "#0891b2")):
        if z:
            lines += [{"price": round(z["high"], 2), "title": f"{nm} hi", "color": col},
                      {"price": round(z["low"], 2), "title": f"{nm} lo", "color": col}]
    return {"candles": candles, "markers": marks, "lines": lines}


def write_report(R, plan, symbol, path, thai=None, demo=False, nav=""):
    rows = ""
    for tf, r in R.items():
        e = r["events"][-1] if r["events"] else None
        f = r["fib"]
        last = f"{e['kind']} {'↑' if e['dir'] == 1 else '↓'} {e['level']:.2f}" if e else "-"
        ret = f"{f['retrace']:.2f}" if f else "-"
        ote = f"{min(f['levels']['0.618'], f['levels']['0.786']):.2f} – {max(f['levels']['0.618'], f['levels']['0.786']):.2f}" if f else "-"
        rows += (f"<tr><td>{tf}</td><td class='t{r['trend']}'>{tname(r['trend'])}</td><td>{last}</td>"
                 f"<td>{r['zone'] or '-'}</td><td class='n'>{ret}</td><td class='n'>{ote}</td>"
                 f"<td class='n'>{r['atr']:.2f}</td></tr>")
    if "entry" in plan:
        p = plan
        planhtml = f"""<div class=grid>
<div><b>Entry {p['side']}</b><span>{p['entry']:.2f}</span></div>
<div><b>Stop Loss</b><span>{p['sl']:.2f}</span></div>
<div><b>TP1 · RR {p['rr'][0]:.1f}</b><span>{p['tp'][0]:.2f}</span></div>
<div><b>TP2 · RR {p['rr'][1]:.1f}</b><span>{p['tp'][1]:.2f}</span></div>
<div><b>TP3 · RR {p['rr'][2]:.1f}</b><span>{p['tp'][2]:.2f}</span></div>
<div><b>โซน OTE ({p['src_tf']})</b><span>{p['zone'][0]:.2f}–{p['zone'][1]:.2f}</span></div></div>
<p class=small>Confluence: {', '.join(p['confluence']) or 'ไม่มี OB/FVG ซ้อนในโซน'} · Trigger: {p['trigger'] or 'ยังไม่เกิด'}</p>"""
    else:
        planhtml = ""
    data = {tf: chart_payload(r) for tf, r in R.items()}
    tabs = "".join(f"<button data-tf='{tf}'>{tf}</button>" for tf in R)
    demo_note = "<p class=demo>ข้อมูลจำลองเพื่อทดสอบระบบ ไม่ใช่ราคาจริง</p>" if demo else ""
    html = f"""<!DOCTYPE html><html lang=th><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<meta http-equiv=refresh content=300><title>Gold Structure Report</title>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Thai:wght@400;600;700&display=swap" rel=stylesheet>
<style>
:root{{--bg:#111214;--panel:#1a1c1f;--ink:#e8e6e1;--mute:#9a9ca1;--gold:#c8a24a;--up:#22c55e;--dn:#ef4444;--line:#2a2d31}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 'IBM Plex Sans Thai',system-ui,sans-serif}}
.wrap{{max-width:1240px;margin:auto;padding:24px 16px}}h1{{font-size:30px;margin:0 0 4px;line-height:1.1}}
.sub{{color:var(--mute)}}.act{{display:inline-block;margin:14px 0 6px;padding:6px 14px;border-radius:6px;font-weight:700;background:var(--gold);color:#111}}
.status{{font-size:17px;margin:6px 0 16px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}}
.grid div{{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:12px}}.grid b{{display:block;color:var(--mute);font-weight:400;font-size:13px}}
.grid span{{font-size:20px;font-weight:700;white-space:nowrap}}.small{{color:var(--mute);font-size:13px}}
table{{width:100%;border-collapse:collapse;margin:18px 0;font-size:14px}}th,td{{padding:8px;border-bottom:1px solid var(--line);text-align:left}}
th{{color:var(--mute);font-weight:400}}.n{{text-align:right;white-space:nowrap}}.t1{{color:var(--up)}}.t-1{{color:var(--dn)}}.t0{{color:var(--mute)}}
.tabs{{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}}.tabs button{{min-height:40px;padding:0 16px;border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:6px;cursor:pointer;font:inherit}}
.tabs button.on{{background:var(--gold);color:#111;border-color:var(--gold)}}#chart{{height:520px;border:1px solid var(--line);border-radius:8px}}
.scroll{{overflow-x:auto}}.nav{{margin-bottom:10px}}.nav a{{color:var(--gold)}}.demo{{color:#f59e0b}}footer{{color:var(--mute);font-size:12px;margin-top:20px}}
</style></head><body><div class=wrap>
<div class=nav>{nav}</div><h1>ทองคำ {symbol}: Bias {tname(plan['bias'])} ({plan['conf']})</h1>
<div class=sub>แผน{plan['mode']} · Bias {' / '.join(plan['bias_tfs'])} · Setup {plan['setup_tf']} · Trigger {' / '.join(plan['trigger_tfs'])} · อัปเดต {now_bkk():%d/%m/%Y %H:%M}
{f' · ทองแท่ง 96.5% ~{thai:,.0f} บาท (ประมาณจาก Spot)' if thai else ''}</div>{demo_note}
<div class=act>{plan['action']}</div><div class=status>{plan['status']}</div>
{planhtml}
<div class=scroll><table><thead><tr><th>TF</th><th>เทรนด์</th><th>โครงสร้างล่าสุด</th><th>โซน</th><th class=n>Retrace</th><th class=n>OTE 0.618–0.786</th><th class=n>ATR</th></tr></thead><tbody>{rows}</tbody></table></div>
<div class=tabs>{tabs}</div><div id=chart></div>
<footer>เส้นทอง = Fib 0.618/0.705/0.786 · ม่วง = Order Block · ฟ้า = FVG · ลูกศร = BOS/ChoCH · เวลาไทย · เครื่องมือช่วยวิเคราะห์ ไม่รับประกันผล ควรจำกัดความเสี่ยงต่อไม้ 1–2% ของพอร์ต</footer></div>
<script src="https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"></script>
<script>{{
const D={json.dumps(data)};const el=document.getElementById('chart');let chart;
function show(tf){{if(chart)chart.remove();
chart=LightweightCharts.createChart(el,{{layout:{{background:{{color:'#1a1c1f'}},textColor:'#c9c7c2'}},grid:{{vertLines:{{color:'#24272b'}},horzLines:{{color:'#24272b'}}}},timeScale:{{timeVisible:true}},autoSize:true}});
const s=chart.addCandlestickSeries({{upColor:'#22c55e',downColor:'#ef4444',wickUpColor:'#22c55e',wickDownColor:'#ef4444',borderVisible:false}});
s.setData(D[tf].candles);s.setMarkers(D[tf].markers);
D[tf].lines.forEach(l=>s.createPriceLine({{price:l.price,color:l.color,lineWidth:1,lineStyle:2,axisLabelVisible:true,title:l.title}}));
document.querySelectorAll('.tabs button').forEach(b=>b.classList.toggle('on',b.dataset.tf===tf));}}
document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>show(b.dataset.tf));show('{plan['setup_tf']}');
}}</script></body></html>"""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(html)


# ---------------- LINE แจ้งเตือน (ไม่บังคับ) ----------------
def line_push(text):
    """มี LINE_USER_ID = ส่งตรงหาคนนั้น (push) | ไม่มี = ส่งถึงทุกคนที่แอดบอทเป็นเพื่อน (broadcast)"""
    tok, uid = os.getenv("LINE_TOKEN"), (os.getenv("LINE_USER_ID") or "").strip()
    if not tok:
        return False
    msg = {"messages": [{"type": "text", "text": text[:4900]}]}
    if uid:
        msg["to"] = uid
    body = json.dumps(msg).encode()
    api = "push" if uid else "broadcast"
    req = urllib.request.Request(f"https://api.line.me/v2/bot/message/{api}", data=body,
                                 headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=15)
        return True
    except Exception as ex:
        print("ส่ง LINE ไม่สำเร็จ:", ex)
        return False


# ---------------- main ----------------
def run(args, feed=None):
    R = {}
    for tf in TFS:
        if args.demo:
            df = demo_data(tf)
        elif feed:
            df = feed.bars(tf)
        else:
            df = fetch(args.symbol, tf)
        R[tf] = analyze(df, tf)
    thb = None
    if feed:
        live = feed.price()
        if live:
            R["5m"]["price"] = live          # ราคาล่าสุด
        thb = feed.usdthb()
    if thb is None and not args.demo and not feed:
        try:
            import yfinance as yf
            thb = float(yf.Ticker("USDTHB=X").history(period="5d")["Close"].iloc[-1])
        except Exception:
            pass
    thai = R["5m"]["price"] * thb * THAI_FACTOR if thb else None
    sym = feed.symbol if feed else args.symbol
    modes = ["day", "week"] if args.mode == "both" else [args.mode]
    folder = os.path.dirname(args.out) or "."
    os.makedirs(folder, exist_ok=True)
    nav = ("<a href='index.html'>แผนรายวัน</a> · <a href='week.html'>แผนรายสัปดาห์</a>") if len(modes) == 2 else ""
    out = []
    for i, m in enumerate(modes):
        plan = build_plan(R, m)
        txt = summary_text(R, plan, sym, thai)
        path = args.out if i == 0 else os.path.join(folder, f"{m}.html")
        write_report(R, plan, sym, path, thai, args.demo, nav)
        out.append((m, plan, txt))
    return out


def load_state(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser(description="Gold multi-timeframe structure bot")
    ap.add_argument("--source", choices=["mt5", "twelvedata", "yahoo"], default="mt5",
                    help="mt5 = ราคาสดจากโบรกเกอร์, twelvedata = XAU/USD ผ่าน API (ใช้บนคลาวด์), yahoo = GC=F ล่าช้า ~30 นาที")
    ap.add_argument("--symbol", default="auto", help="mt5: ชื่อสัญลักษณ์ (auto = ค้นหาเอง) | twelvedata: XAU/USD | yahoo: GC=F")
    ap.add_argument("--mode", choices=["day", "week", "both"], default="day", help="day = รายวัน, week = รายสัปดาห์, both = ทั้งสองแผน")
    ap.add_argument("--out", default="gold_report.html")
    ap.add_argument("--cache", default="cache", help="โฟลเดอร์เก็บข้อมูลและสถานะ (twelvedata)")
    ap.add_argument("--state", default=None, help="ไฟล์จำสถานะล่าสุด เพื่อแจ้ง LINE เฉพาะตอนเปลี่ยน")
    ap.add_argument("--terminal", default=None, help="path ของ terminal64.exe ถ้ามี MT5 หลายตัว")
    ap.add_argument("--server-gmt", type=int, default=None, help="เวลาเซิร์ฟเวอร์โบรกเกอร์ GMT+? (ปกติคำนวณเอง)")
    ap.add_argument("--watch", type=int, default=0, help="รันซ้ำทุก N นาที (0 = รันครั้งเดียว)")
    ap.add_argument("--no-open", action="store_true", help="ไม่เปิดรายงานในเบราว์เซอร์")
    ap.add_argument("--demo", action="store_true", help="ใช้ข้อมูลจำลองทดสอบระบบ")
    args = ap.parse_args()

    feed = None
    if not args.demo:
        if args.source == "mt5":
            feed = MT5Feed(args.symbol, args.terminal, args.server_gmt)
            print(f"เชื่อม MT5 แล้ว: {feed.symbol} | เวลาเซิร์ฟเวอร์ GMT{feed.offset // 3600:+d}")
        elif args.source == "twelvedata":
            sym = "XAU/USD" if args.symbol == "auto" else args.symbol
            feed = TwelveFeed(os.getenv("TWELVE_API_KEY"), sym, args.cache)
        elif args.symbol == "auto":
            args.symbol = "GC=F"
    state_path = args.state or (os.path.join(args.cache, "state.json") if args.source == "twelvedata" else None)
    state = load_state(state_path) if state_path else {}
    url = os.getenv("REPORT_URL", "")
    opened = False
    while True:
        try:
            for m, plan, txt in run(args, feed):
                print("\n" + txt + "\n")
                if state.get(m) != plan["action"]:
                    line_push(txt + (f"\n\nรายงาน: {url}" if url else ""))
                    state[m] = plan["action"]
            if state_path:
                os.makedirs(os.path.dirname(state_path) or ".", exist_ok=True)
                json.dump(state, open(state_path, "w", encoding="utf-8"), ensure_ascii=False)
            if not opened and not args.no_open:
                webbrowser.open("file://" + os.path.abspath(args.out)); opened = True
        except Exception as ex:
            print("ผิดพลาด:", ex)
            if not args.watch:
                sys.exit(1)
        if not args.watch:
            break
        time.sleep(args.watch * 60)
    if feed and hasattr(feed, "mt5"):
        feed.mt5.shutdown()


if __name__ == "__main__":
    main()
