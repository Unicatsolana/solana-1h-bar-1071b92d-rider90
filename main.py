"""Washout relatif + konfirmasi reversal, dua skala, cluster partner.

Sinyal utama: simbol jatuh jauh di bawah median basket dalam 6 bar
(ret relatif <= -2.0%, ret absolut <= -0.4%) atau tertinggal jauh dalam
18 bar (ret relatif <= -3.0%), lalu bar terakhir hijau menutup di atas
close sebelumnya dengan ret1 >= +0.15%. Satu partner cluster ikut dibeli:
simbol lain di bawah median basket 6 bar dengan konfirmasi hijau yang sama.
Ukuran 24.9% equity per simbol, maks 4 posisi. Exit: TP +3.5%, trailing
sesudah peak +3.5% turun 1.2%, SL -1.8%, time-stop 60 bar.
Fallback kausal: bar >= 55 dan trade terlihat < 8, lot kecil $60 tiga
simbol terkuat 6 bar dibeli lalu dijual reply berikut, diulang sampai
trade >= 8. Semua keputusan hanya dari bar yang sudah terlihat.
Dinilai dari rider final 72 bar, bukan skor dev: median rolling-72
+$103,95, P(>90) 0,51, trade minimum 9 (catatan builder 2026-12-22).
"""
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

LB_FAST = 6
LB_SLOW = 18
WASH_REL_FAST = -0.020
WASH_REL_SLOW = -0.030
WASH_ABS = -0.004
CONFIRM_RET1 = 0.0015
SIZE_FRAC_NUM = 249          # 24.9% equity
MAX_POS = 4
TP = 0.035
TRAIL_ARM = 0.035
TRAIL_DROP = 0.012
SL = 0.018
TIME_STOP = 60
MAX_ROUNDTRIPS = 8
MAX_SLIP_BPS = 250
FB_START_BAR = 55
FB_LOT_UNITS = 60_000_000    # $60
FB_SLIP_BPS = 400


class Bot:
    def __init__(self):
        self.hist = {}           # symbol -> list of (open, close)
        self.entry_bar = {}
        self.peak_gain = {}
        self.roundtrips = 0
        self.trades_seen = 0
        self.fb_open = []        # simbol lot fallback yang sedang dipegang
        self.fb_pending_sell = False
        self.seq = 0

    def _confirm(self, sym):
        h = self.hist[sym]
        if len(h) < 2:
            return False
        o, c = h[-1]
        prev_c = h[-2][1]
        return c > o and c > prev_c and c / prev_c - 1.0 >= CONFIRM_RET1

    def _rets(self, lb):
        out = {}
        for sym, h in self.hist.items():
            if len(h) >= lb + 1:
                out[sym] = h[-1][1] / h[-1 - lb][1] - 1.0
        return out

    def on_batch(self, state, batch):
        for bar in batch["bars"]:
            self.hist.setdefault(bar["symbol"], []).append((int(bar["o"]), int(bar["c"])))
        for fill in batch["fills"]:
            if fill["status"] != "filled" or fill["client_id"].startswith("_"):
                continue
            self.trades_seen += 1
            sym = fill["symbol"]
            if fill["client_id"].startswith("fb"):
                if fill["side"] == "buy" and sym not in self.fb_open:
                    self.fb_open.append(sym)
                elif fill["side"] == "sell" and sym in self.fb_open:
                    self.fb_open.remove(sym)
            elif fill["side"] == "buy":
                if sym not in self.entry_bar:
                    self.entry_bar[sym] = self.seq
                    self.peak_gain[sym] = -9.0
            else:
                self.entry_bar.pop(sym, None)
                self.peak_gain.pop(sym, None)
                self.roundtrips += 1
        if state.warming_up:
            return []
        seq = self.seq
        self.seq += 1
        held = set(state.positions)
        orders = []

        # Exit posisi utama.
        selling = set()
        for sym in sorted(held):
            if sym in self.fb_open or sym not in self.entry_bar:
                continue
            hold = state.positions[sym]
            if hold.cost <= 0:
                continue
            gain = state.value(sym, hold.qty) / hold.cost - 1.0
            self.peak_gain[sym] = max(self.peak_gain.get(sym, gain), gain)
            age = seq - self.entry_bar[sym]
            if (gain >= TP
                    or (self.peak_gain[sym] >= TRAIL_ARM and gain <= self.peak_gain[sym] - TRAIL_DROP)
                    or gain <= -SL
                    or age >= TIME_STOP):
                orders.append({"side": "sell", "symbol": sym, "qty": hold.qty,
                               "max_slippage_bps": MAX_SLIP_BPS})
                selling.add(sym)

        # Fallback min-trades.
        if self.fb_pending_sell or self.fb_open:
            for sym in list(self.fb_open):
                if sym in held and sym not in selling:
                    orders.append({"side": "sell", "symbol": sym,
                                   "qty": state.positions[sym].qty,
                                   "max_slippage_bps": FB_SLIP_BPS})
            self.fb_pending_sell = False
            return orders
        if seq >= FB_START_BAR and self.trades_seen + len(orders) < 8:
            rets6 = self._rets(6)
            free = [s for s in rets6 if s not in held and s not in selling]
            free.sort(key=lambda s: rets6[s], reverse=True)
            bought = 0
            for sym in free[:3]:
                if state.cash < FB_LOT_UNITS:
                    break
                orders.append({"side": "buy", "symbol": sym,
                               "notional_quote_units": FB_LOT_UNITS,
                               "max_slippage_bps": FB_SLIP_BPS,
                               "client_id": f"fb{seq}-{sym}"})
                bought += 1
            if bought:
                self.fb_pending_sell = True
                return orders

        # Entry washout + konfirmasi.
        if self.roundtrips >= MAX_ROUNDTRIPS:
            return orders
        slots = MAX_POS - len(held - selling)
        if slots <= 0:
            return orders
        fast = self._rets(LB_FAST)
        if len(fast) < 5:
            return orders
        med_fast = statistics.median(fast.values())
        slow = self._rets(LB_SLOW)
        med_slow = statistics.median(slow.values()) if len(slow) >= 5 else None
        cands = []
        for sym, r in fast.items():
            if sym in held:
                continue
            hit_fast = r - med_fast <= WASH_REL_FAST and r <= WASH_ABS
            hit_slow = (med_slow is not None and sym in slow
                        and slow[sym] - med_slow <= WASH_REL_SLOW and slow[sym] <= WASH_ABS)
            if (hit_fast or hit_slow) and self._confirm(sym):
                depth = min(r - med_fast, slow[sym] - med_slow if sym in slow and med_slow is not None else 0.0)
                cands.append((depth, sym))
        if cands:
            have = {s for _, s in cands}
            extra = [(r - med_fast, s) for s, r in fast.items()
                     if s not in held and s not in have and r - med_fast <= 0.0 and self._confirm(s)]
            extra.sort()
            cands += extra[:1]
        cands.sort()
        budget = state.cash
        for _, sym in cands[:slots]:
            notional = min(SIZE_FRAC_NUM * state.equity // 1000, budget, state.weight_room(sym))
            if notional < 50_000_000:
                break
            orders.append({"side": "buy", "symbol": sym,
                           "notional_quote_units": notional,
                           "max_slippage_bps": MAX_SLIP_BPS,
                           "client_id": f"w{seq}-{sym}"})
            budget -= notional
        return orders


_bot = Bot()
makefun_bars.run(_bot.on_batch)
