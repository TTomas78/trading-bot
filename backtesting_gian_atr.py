import os
import pandas as pd
import numpy as np
from datetime import datetime, timedelta


class Operation:
    def __init__(self, type, price, take_profit, stop_loss, timestamp):
        print(f"Operación {type} INICIADA (filled): {timestamp} @ {price}")
        self.type = type
        self.price = price
        self.timestamp = timestamp              # timestamp de fill (1m)
        self.signal_timestamp = None            # timestamp de la señal (TF principal)
        self.timestamp_closed = None
        self.successfully = None
        self.last_checked_timestamp = timestamp  # para escaneo incremental en 1m
        if self.type == 'long':
            self.take_profit = price + ((price * take_profit) / 100)
            self.stop_loss = price - ((price * stop_loss) / 100)
        else:
            self.take_profit = price - ((price * take_profit) / 100)
            self.stop_loss = price + ((price * stop_loss) / 100)

    def close(self, successfully, timestamp):
        self.timestamp_closed = timestamp
        self.successfully = successfully
        print(f"Operación {self.type} CERRADA: {self.timestamp_closed}, success={self.successfully}")

    def save_record(self, filepath='operations1.csv'):
        header_exists = os.path.exists(filepath)
        df = pd.DataFrame([{
            'signal_timestamp': self.signal_timestamp,
            'fill_timestamp': self.timestamp,
            'type': self.type,
            'price': self.price,
            'take_profit': self.take_profit,
            'stop_loss': self.stop_loss,
            'timestamp_closed': self.timestamp_closed,
            'successfully': self.successfully
        }])
        df.to_csv(filepath, mode='a', header=not header_exists, index=False)


def save_record_cancel(
    signal_timestamp,
    side,
    entry_price,
    max_fill_minutes,
    fill_deadline,
    reason='no_fill',
    filepath='operations_cancelled.csv'
):
    if not os.path.exists(filepath):
        pd.DataFrame(columns=[
            'signal_timestamp','side','entry_price','max_fill_minutes','fill_deadline','reason'
        ]).to_csv(filepath, index=False)
    header_exists = os.path.exists(filepath)
    df = pd.DataFrame([{
        'signal_timestamp': signal_timestamp,
        'side': side,
        'entry_price': entry_price,
        'max_fill_minutes': max_fill_minutes,
        'fill_deadline': fill_deadline,
        'reason': reason
    }])
    df.to_csv(filepath, mode='a', header=not header_exists, index=False)


def round_down_to_15min(dt_str):
    dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
    minute = (dt.minute // 15) * 15
    rounded_dt = dt.replace(minute=minute, second=0)
    return rounded_dt.strftime("%Y-%m-%d %H:%M:%S")


# ---------- NUEVO: ATR (Wilder) en LTF ----------
def _add_atr(df: pd.DataFrame, period: int = 14, colname: str = None):
    """
    Calcula ATR de Welles Wilder (EMA con alpha=1/period) y lo agrega al df.
    Requiere columnas: high, low, close.
    """
    if not {'high', 'low', 'close'}.issubset(df.columns):
        return df  # no rompe, simplemente no agrega

    prev_close = df['close'].shift(1)
    tr = pd.concat([
        (df['high'] - df['low']).abs(),
        (df['high'] - prev_close).abs(),
        (df['low'] - prev_close).abs()
    ], axis=1).max(axis=1)

    atr = tr.ewm(alpha=1/period, adjust=False).mean()
    df[colname or f'ATR_{period}'] = atr
    return df


def backtest_ema_strategy(
    main_csv,
    higher_csv,
    lower_csv,
    take_profit=0.2,
    stop_loss=0.2,
    require_retest=True,
    debug=False,
    years=('2025',),
    scan_minutes_total=15,
    max_fill_minutes=5,
    ambiguous_priority='tp',  # 'sl' (conservador) o 'tp'

    # --------- NUEVOS PARÁMETROS ATR ----------
    use_atr_targets=True,       # TP/SL en múltiplos de ATR, convertidos a %
    use_atr_filters=True,       # filtros de entrada basados en ATR
    atr_period=14,
    tp_atr_mult=2.0,            # TP = 2*ATR
    sl_atr_mult=1.0,            # SL = 1*ATR
    eps_atr_mult=0.10,          # buffer de confirmación cierre vs EMA20 (ε = 0.10 * ATR)
    ema_spread_atr_mult=0.10,   # separación mínima EMA20-EMA50 en ATR (abs)
    slope20_min_atr_mult=0.02,  # pendiente mínima de EMA20 vs vela previa en ATR
    max_extension_atr_mult=1.00,# |close-EMA20| ≤ 1*ATR
    atr_floor=None,             # si querés filtrar mercados muertos: ATR ≥ atr_floor
    atr_cap=None                # si querés filtrar hiper-volatilidad: ATR ≤ atr_cap
):
    """
    Estrategia con validación de fill usando velas 1m.
    Mejoras: ATR para TP/SL adaptativos y filtros de entrada (opcionales).
    """

    # Leer datos
    main_df = pd.read_csv(main_csv)
    higher_df = pd.read_csv(higher_csv)
    lower_df = pd.read_csv(lower_csv)

    # Filtrar años si se especifican
    if years:
        years_tuple = tuple(years) if isinstance(years, (list, tuple)) else (years,)
        main_df = main_df[main_df['open_time'].astype(str).str.startswith(years_tuple)]
        higher_df = higher_df[higher_df['open_time'].astype(str).str.startswith(years_tuple)]
        lower_df = lower_df[lower_df['open_time'].astype(str).str.startswith(years_tuple)]

    # Orden cronológico ascendente
    main_df = main_df.iloc[::-1].reset_index(drop=True)
    higher_df = higher_df.iloc[::-1].reset_index(drop=True)
    lower_df = lower_df.iloc[::-1].reset_index(drop=True)

    # Convertir tiempos
    for df in (main_df, higher_df, lower_df):
        df['open_time'] = pd.to_datetime(df['open_time'].astype(str).str.strip(), format="%Y-%m-%d %H:%M:%S")

    required_main = {'open_time', 'EMA_20', 'EMA_50', 'MA_200', 'high', 'low', 'close'}
    required_higher = {'open_time', 'EMA_20', 'EMA_50', 'MA_200', 'close'}
    if miss := (required_main - set(main_df.columns)):
        print(f"Faltan columnas en main_df: {miss}. Abortando.")
        return
    if miss := (required_higher - set(higher_df.columns)):
        print(f"Faltan columnas en higher_df: {miss}. Abortando.")
        return

    # ---------- NUEVO: calcular ATR en LTF ----------
    atr_col = f'ATR_{atr_period}'
    _add_atr(main_df, period=atr_period, colname=atr_col)
    # (Opcional) Si quisieras ATR en HTF para otras lógicas, podrías calcularlo aquí si tiene high/low.

    higher_index = higher_df.set_index('open_time')
    lower_index = lower_df.set_index('open_time')

    operation = None
    total_trades = 0
    wins = 0
    losses = 0

    print("Backtest: entradas y cierres validados en 1m. (ATR activo)" if (use_atr_targets or use_atr_filters) else "Backtest: entradas y cierres validados en 1m.")

    for i in range(1, len(main_df)):
        row = main_df.iloc[i]
        prev_row = main_df.iloc[i - 1]

        ema20 = row['EMA_20']
        ema50 = row['EMA_50']
        prev_ema20 = prev_row['EMA_20']
        close_price = row['close']

        # Validar NaN
        if any(pd.isna(x) for x in (ema20, ema50, prev_ema20, row['MA_200'], row['high'], row['low'], close_price)):
            continue

        # ---------- Filtros ATR (soft, opcionales) ----------
        atr_val = row.get(atr_col, np.nan)
        atr_ok = True
        eps_ok_long = True
        eps_ok_short = True
        spread_ok_long = True
        spread_ok_short = True
        slope_ok_long = True
        slope_ok_short = True
        extension_ok = True

        if use_atr_filters and not pd.isna(atr_val):
            # rango de volatilidad aceptable
            if atr_floor is not None and atr_val < atr_floor:
                atr_ok = False
            if atr_cap is not None and atr_val > atr_cap:
                atr_ok = False

            # buffer de confirmación de cierre respecto a EMA20
            eps = eps_atr_mult * atr_val
            eps_ok_long = (close_price >= ema20 + eps)
            eps_ok_short = (close_price <= ema20 - eps)

            # separación mínima entre EMAs en términos de ATR
            spread = abs(ema20 - ema50)
            spread_min = ema_spread_atr_mult * atr_val
            spread_ok_long = (ema20 > ema50) and (spread >= spread_min)
            spread_ok_short = (ema20 < ema50) and (spread >= spread_min)

            # pendiente mínima de EMA20 vs vela previa (en ATR)
            slope = ema20 - prev_ema20
            slope_min = slope20_min_atr_mult * atr_val
            slope_ok_long = slope >= slope_min
            slope_ok_short = (-slope) >= slope_min  # equivalente a slope <= -slope_min

            # evitar entradas hiper-extendidas (lejos de EMA20)
            extension_ok = (abs(close_price - ema20) <= (max_extension_atr_mult * atr_val))

        touched = (row['low'] <= ema20 <= row['high']) if require_retest else True

        # --- CIERRE usando velas 1m (segmento desde último chequeo hasta esta apertura de vela main) ---
        if operation:
            segment_end = row['open_time']
            minute_slice = lower_index.loc[
                (lower_index.index > operation.last_checked_timestamp) &
                (lower_index.index <= segment_end)
            ]
            closed = False
            for ts, mrow in minute_slice.iterrows():
                m_low = mrow.get('low'); m_high = mrow.get('high')
                if pd.isna(m_low) or pd.isna(m_high):
                    continue

                if operation.type == 'long':
                    hit_sl = m_low <= operation.stop_loss
                    hit_tp = m_high >= operation.take_profit
                else:  # short
                    hit_sl = m_high >= operation.stop_loss
                    hit_tp = m_low <= operation.take_profit

                if hit_sl and hit_tp:
                    # Ambiguo: mismo minuto toca ambos
                    if ambiguous_priority == 'sl':
                        hit_tp = False
                    else:
                        hit_sl = False

                if hit_tp or hit_sl:
                    operation.close(successfully=hit_tp, timestamp=ts)
                    operation.save_record()
                    total_trades += 1
                    if hit_tp:
                        wins += 1
                    else:
                        losses += 1
                    operation = None
                    closed = True
                    if debug:
                        print(f"  -> Cierre 1m {('TP' if hit_tp else 'SL')} en {ts}")
                    break

            if operation and not closed:
                operation.last_checked_timestamp = segment_end  # avanzamos frontera

            if closed:
                # no abrir nueva en el mismo main candle tras cierre
                continue

        # --- Entrada si no hay operación ---
        if operation is None:
            # Señales base (como antes)
            long_base = (ema20 > ema50) and (prev_ema20 <= ema20) and touched
            short_base = (ema20 < ema50) and (prev_ema20 >= ema20) and touched

            # Refuerzo por ATR (si está activo y disponible)
            if use_atr_filters and not pd.isna(atr_val) and atr_ok:
                long_base = long_base and eps_ok_long and spread_ok_long and slope_ok_long and extension_ok
                short_base = short_base and eps_ok_short and spread_ok_short and slope_ok_short and extension_ok
            elif use_atr_filters and pd.isna(atr_val):
                # si pediste filtros y no hay ATR todavía (periodo insuficiente), salteá
                long_base = False
                short_base = False

            if debug:
                if use_atr_filters:
                    print(f"[{row['open_time']}] Base LTF -> long={long_base} short={short_base} "
                          f"touched={touched} atr_ok={atr_ok} "
                          f"epsL={eps_ok_long} epsS={eps_ok_short} "
                          f"sprL={spread_ok_long} sprS={spread_ok_short} "
                          f"slopeL={slope_ok_long} slopeS={slope_ok_short} "
                          f"ext={extension_ok}")
                else:
                    print(f"[{row['open_time']}] Señal base -> long={long_base} short={short_base} touched={touched}")

            if long_base or short_base:
                rounded_time = round_down_to_15min(row['open_time'].strftime("%Y-%m-%d %H:%M:%S"))
                h_time_dt = datetime.strptime(rounded_time, "%Y-%m-%d %H:%M:%S")
                if h_time_dt in higher_index.index:
                    h = higher_index.loc[h_time_dt]
                    h_close = h['close']
                    h_ema20 = h['EMA_20']
                    h_ema50 = h['EMA_50']
                    h_ema200 = h['MA_200']

                    cond_htf_long = (h_ema50 > h_ema200) and (h_close > ema20)
                    cond_htf_short = (h_ema50 < h_ema200) and (h_close < ema20)
                    proceed = (long_base and cond_htf_long) or (short_base and cond_htf_short)

                    if debug:
                        print(f"  HTF long_ok={cond_htf_long} short_ok={cond_htf_short} proceed={proceed}")

                    if proceed:
                        # -------- VALIDACIÓN DE FILL EN 1m --------
                        signal_time = row['open_time']
                        entry_price = float(ema20)  # precio objetivo (limit)
                        fill_deadline = signal_time + timedelta(minutes=max_fill_minutes)

                        # Extraer solo los minutos necesarios
                        minute_slice = lower_index.loc[
                            (lower_index.index >= signal_time) &
                            (lower_index.index < fill_deadline)
                        ]

                        fill_timestamp = None
                        if not minute_slice.empty:
                            # Buscar primer minuto donde se “toca” el precio
                            for ts, mrow in minute_slice.iterrows():
                                m_low = mrow.get('low')
                                m_high = mrow.get('high')
                                if pd.isna(m_low) or pd.isna(m_high):
                                    continue
                                if m_low <= entry_price <= m_high:
                                    fill_timestamp = ts
                                    break

                        side = 'long' if long_base else 'short'
                        if fill_timestamp:
                            # -------- NUEVO: TP/SL por ATR a % --------
                            tp_pct = take_profit
                            sl_pct = stop_loss
                            if use_atr_targets and not pd.isna(atr_val) and atr_val > 0:
                                tp_pct = (tp_atr_mult * atr_val) / entry_price * 100.0
                                sl_pct = (sl_atr_mult * atr_val) / entry_price * 100.0

                            operation = Operation(
                                type=side,
                                price=entry_price,
                                take_profit=tp_pct,
                                stop_loss=sl_pct,
                                timestamp=fill_timestamp
                            )
                            operation.signal_timestamp = signal_time
                            if debug:
                                print(f"  -> Orden {side} FILL {fill_timestamp} @ {entry_price} | TP%={tp_pct:.4f} SL%={sl_pct:.4f}")
                        else:
                            # Registrar cancelación
                            save_record_cancel(
                                signal_timestamp=signal_time,
                                side=side,
                                entry_price=entry_price,
                                max_fill_minutes=max_fill_minutes,
                                fill_deadline=fill_deadline,
                                reason='no_fill'
                            )
                            if debug:
                                print(f"  -> Orden {side} CANCELADA (no fill <= {max_fill_minutes}m)")

                elif debug:
                    print(f"[{row['open_time']}] Sin fila HTF para {rounded_time}")

    # Procesar tramo final (posible cierre después de última vela main)
    if operation:
        # Escanear minutos restantes después de la última vela main hasta fin de datos 1m
        final_slice = lower_index.loc[lower_index.index > operation.last_checked_timestamp]
        for ts, mrow in final_slice.iterrows():
            m_low = mrow.get('low'); m_high = mrow.get('high')
            if pd.isna(m_low) or pd.isna(m_high):
                continue
            if operation.type == 'long':
                hit_sl = m_low <= operation.stop_loss
                hit_tp = m_high >= operation.take_profit
            else:
                hit_sl = m_high >= operation.stop_loss
                hit_tp = m_low <= operation.take_profit
            if hit_sl and hit_tp:
                if ambiguous_priority == 'sl':
                    hit_tp = False
                else:
                    hit_sl = False
            if hit_tp or hit_sl:
                operation.close(successfully=hit_tp, timestamp=ts)
                operation.save_record()
                total_trades += 1
                if hit_tp: wins += 1
                else: losses += 1
                operation = None
                if debug:
                    print(f"  -> Cierre final fuera de loop ({'TP' if hit_tp else 'SL'}) en {ts}")
                break
        if operation and debug:
            print("Operación queda abierta al final (sin cierre 1m encontrado).")

    winrate = (wins / total_trades * 100) if total_trades else 0.0
    print(f"Resumen: trades={total_trades} wins={wins} losses={losses} winrate={winrate:.2f}%")
