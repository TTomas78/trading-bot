import os
import pandas as pd
from datetime import datetime
from dataclasses import dataclass
from typing import Optional


@dataclass
class Operation:
    type: str
    price: float
    take_profit: float
    stop_loss: float
    timestamp: str
    signal_timestamp: Optional[str] = None
    timestamp_closed: Optional[str] = None
    successfully: Optional[bool] = None

    def __post_init__(self):
        if self.type == 'long':
            self.take_profit = self.price * (1 + self.take_profit / 100)
            self.stop_loss = self.price * (1 - self.stop_loss / 100)
        else:
            self.take_profit = self.price * (1 - self.take_profit / 100)
            self.stop_loss = self.price * (1 + self.stop_loss / 100)
        print(f"Operación {self.type} SIGNAL: {self.timestamp} @ {self.price:.2f} "
              f"TP={self.take_profit:.2f} SL={self.stop_loss:.2f}")

    def save_record(self, filepath: str = 'operations.csv'):
        row = [{
            'signal_timestamp': self.signal_timestamp or self.timestamp,
            'entry_timestamp': self.timestamp,
            'type': self.type,
            'price': self.price,
            'take_profit': self.take_profit,
            'stop_loss': self.stop_loss,
            'timestamp_closed': self.timestamp_closed,
            'successfully': self.successfully,
        }]
        df = pd.DataFrame(row)
        file_exists = os.path.exists(filepath)
        df.to_csv(filepath, mode='a', header=not file_exists, index=False)


def round_down_to_15min(dt_val):
    if isinstance(dt_val, (int, float)) or (isinstance(dt_val, str) and dt_val.isdigit()):
        dt_int = int(dt_val)
        dt = datetime.utcfromtimestamp(dt_int / 1000 if dt_int > 10**12 else dt_int)
    else:
        dt = datetime.strptime(str(dt_val), "%Y-%m-%d %H:%M:%S")
    minute = (dt.minute // 15) * 15
    dt = dt.replace(minute=minute, second=0, microsecond=0)
    return dt.strftime("%Y-%m-%d %H:%M:%S")

def round_down_to_1h(dt_val):
    if isinstance(dt_val, (int, float)) or (isinstance(dt_val, str) and dt_val.isdigit()):
        dt_int = int(dt_val)
        dt = datetime.utcfromtimestamp(dt_int / 1000 if dt_int > 10**12 else dt_int)
    else:
        dt = datetime.strptime(str(dt_val), "%Y-%m-%d %H:%M:%S")
    dt = dt.replace(minute=0, second=0, microsecond=0)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _normalize_time_columns(df: pd.DataFrame):
    for c in ('open_time', 'start_time'):
        if c in df.columns:
            df[c] = df[c].astype(str).str.strip()
    return df


def backtest_ema_strategy(
    main_df: pd.DataFrame,
    higher_df: pd.DataFrame,
    take_profit: float = 0.5,
    stop_loss: float = 0.25,
    require_retest: bool = True,
    debug: bool = False,
    mode: str = 'latest',           # 'latest' | 'recent' | 'historical' | 'latest_closed'
    recent_lookback: int = 5,       # usado si mode='recent'
    last_signal_time: Optional[str] = None  # para anti-duplicado
) -> Optional[Operation]:
    """
    mode:
      - latest: evalúa solo la última vela (vs la anterior).
      - recent: recorre desde la última hacia atrás hasta 'recent_lookback' velas y
                devuelve la señal MÁS RECIENTE hallada.
      - historical: comportamiento original (desde la más antigua a la más nueva).
    """
    for df in (main_df, higher_df):
        if 'EMA_50' not in df.columns and 'MA_50' in df.columns:
            df['EMA_50'] = df['MA_50']

    required_main = {'EMA_20', 'EMA_50', 'MA_200', 'high', 'low'}
    required_higher = {'EMA_50', 'MA_200', 'close'}
    if missing := (required_main - set(main_df.columns)):
        if debug: print(f"Faltan columnas main_df: {missing}")
        return None
    if missing := (required_higher - set(higher_df.columns)):
        if debug: print(f"Faltan columnas higher_df: {missing}")
        return None

    ts_col_main = 'open_time' if 'open_time' in main_df.columns else ('start_time' if 'start_time' in main_df.columns else None)
    ts_col_higher = 'open_time' if 'open_time' in higher_df.columns else ('start_time' if 'start_time' in higher_df.columns else None)
    if not ts_col_main or not ts_col_higher:
        if debug: print("No timestamps.")
        return None

    main_df = _normalize_time_columns(main_df).sort_values(ts_col_main).reset_index(drop=True)
    higher_df = _normalize_time_columns(higher_df).sort_values(ts_col_higher).reset_index(drop=True)

    higher_df['_rounded_15m'] = higher_df[ts_col_higher].apply(round_down_to_15min)
    higher_index = higher_df.set_index('_rounded_15m')

    # Selección del rango de índices según modo
    if mode == 'latest':
        # última vela (posible vela en formación)
        indices = [len(main_df) - 1] if len(main_df) >= 2 else []
    elif mode == 'latest_closed':
        # penúltima vela (ya cerrada)
        if len(main_df) >= 3:
            indices = [len(main_df) - 2]
        else:
            indices = []
    elif mode == 'recent':
        start = max(1, len(main_df) - recent_lookback)
        indices = list(range(len(main_df) - 1, start - 1, -1))
    else:
        indices = list(range(1, len(main_df)))

    for i in indices:
        if i <= 0:
            if debug: print(f"[{i}] índice no válido, continuando...")
            continue
        print(f"[{i}] procesando...")
        row = main_df.iloc[i]
        # print close price
        print(f"[{i}] close price: {row['close']}")
        prev_row = main_df.iloc[i - 1]

        vals_now = [row['EMA_20'], row['EMA_50'], row['MA_200'], row['high'], row['low']]
        vals_prev = [prev_row['EMA_20'], prev_row['EMA_50']]
        if any(pd.isna(v) for v in vals_now + vals_prev):
            if debug: print(f"[{i}] Valores NaN encontrados, continuando...")
            continue

        ema20 = row['EMA_20']
        ema50 = row['EMA_50']
        prev_ema20 = prev_row['EMA_20']
        
        # print (ema20 > ema50)
        print(f"[{i}] ema20 > ema50: {ema20 > ema50}")
        # print (prev_ema20 < ema20)
        print(f"[{i}] prev_ema20 < ema20: {prev_ema20 < ema20}")

        # print (ema20 < ema50)
        print(f"[{i}] ema20 < ema50: {ema20 < ema50}")
        # print (prev_ema20 > ema20)
        print(f"[{i}] prev_ema20 > ema20: {prev_ema20 > ema20}")

        touched = (row['low'] <= ema20 <= row['high']) if require_retest else True

        # ema 20
        print(f"[{i}] ema20: {ema20}")
        print(f"[{i}] touched: {touched}")
        long_base = (ema20 > ema50) and touched
        short_base = (ema20 < ema50) and touched
        if not (long_base or short_base):
            if debug: print(f"[{i}] No es base de señal (L={long_base}, S={short_base}), continuando...")
            continue

        signal_time = row[ts_col_main]
        if last_signal_time and signal_time <= last_signal_time:
            # ya vimos esta o es más antigua
            if debug: print(f"[{signal_time}] descartada por anti-duplicado (last={last_signal_time})")
            continue

        rounded_time = round_down_to_1h(signal_time)
        if rounded_time not in higher_index.index:
            if debug: print(f"[{signal_time}] sin HTF {rounded_time}")
            continue

        h = higher_index.loc[rounded_time]
        if isinstance(h, pd.DataFrame):
            h = h.iloc[0]
        h_close = h['close']
        h_ema50 = h['EMA_50']
        h_ema20 = h.get('EMA_20', h_ema50)
        h_ma200 = h['MA_200']

        prev_row_close = prev_row['close']

        cond_htf_long = (h_ema20 > h_ema50) and (h_close > prev_row_close)
        cond_htf_short = (h_ema20 < h_ema50) and (h_close < prev_row_close)
        proceed = (long_base and cond_htf_long) or (short_base and cond_htf_short)

        if debug:
            print(f"[{signal_time}] mode={mode} Lb={long_base} Sb={short_base} "
                  f"touched={touched} HTF_L={cond_htf_long} HTF_S={cond_htf_short} proceed={proceed}")

        if not proceed:
            continue

        side = 'long' if long_base else 'short'
        return Operation(
            type=side,
            price=float(ema20),
            take_profit=take_profit,
            stop_loss=stop_loss,
            timestamp=signal_time,
            signal_timestamp=signal_time
        )

    return None