import os
import pandas as pd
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

def round_down_to_1h(dt_str):
    dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
    rounded_dt = dt.replace(minute=0, second=0)
    return rounded_dt.strftime("%Y-%m-%d %H:%M:%S")

def backtest_ema_strategy(
    main_csv,
    higher_csv,
    lower_csv,
    take_profit=0.5,
    stop_loss=0.25,
    require_retest=True,
    debug=False,
    years=('2025'),
    scan_minutes_total=15,
    max_fill_minutes=15,
    ambiguous_priority='sl',  # 'sl' (conservador) o 'tp'
    second_touch_only=False,
    exclude_touch_minute=False
):
    """
    Estrategia con validación de fill usando velas 1m.

    Flujo de entrada:
      1. Señal en timeframe principal (main_df).
      2. Se intenta "llenar" la orden al precio ema20 (limit) buscando en los
         primeros 'max_fill_minutes' velas del lower timeframe a partir del open_time de la vela principal.
         Condición de fill: low <= entry_price <= high.
      3. Si no ocurre en esos minutos, se descarta la señal (no se crea Operation).
      4. (scan_minutes_total) se deja por si quieres en el futuro analizar más amplio; actualmente
         solo usamos los primeros max_fill_minutes para decidir.

    Cierre:
      Igual que antes (TP / SL evaluados en velas del main timeframe).

    Ahora registra también órdenes canceladas en operations_cancelled.csv.

    Ahora también cierra usando velas 1m para determinar qué nivel (TP/SL) se alcanza primero.
    Regla ambigua (mismo minuto toca ambos): por defecto prioriza SL (conservador).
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

    higher_index = higher_df.set_index('open_time')
    lower_index = lower_df.set_index('open_time')

    operation = None
    total_trades = 0
    wins = 0
    losses = 0

    print("Backtest: entradas y cierres validados en 1m.")

    for i in range(1, len(main_df)):
        row = main_df.iloc[i]
        prev_row = main_df.iloc[i - 1]

        ema20 = row['EMA_20']
        ema50 = row['EMA_50']
        prev_ema20 = prev_row['EMA_20']

        # Validar NaN
        if any(pd.isna(x) for x in (ema20, ema50, prev_ema20, row['MA_200'], row['high'], row['low'])):
            continue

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
            long_base = (ema20 > ema50) and touched
            short_base = (ema20 < ema50) and touched
            if debug:
                print(f"[{row['open_time']}] Señal base -> long={long_base} short={short_base} touched={touched}")

            if long_base or short_base:
                rounded_time = round_down_to_1h(row['open_time'].strftime("%Y-%m-%d %H:%M:%S"))
                h_time_dt = datetime.strptime(rounded_time, "%Y-%m-%d %H:%M:%S")
                if h_time_dt in higher_index.index:
                    h = higher_index.loc[h_time_dt]
                    h_close = h['close']
                    h_ema20 = h['EMA_20']
                    h_ema50 = h['EMA_50']
                    h_ema200 = h['MA_200']
                    
                    prev_row_close = prev_row['close']
                    cond_htf_long = (h_ema20 > h_ema50) and (h_close > prev_row_close)
                    cond_htf_short = (h_ema20 < h_ema50) and (h_close < prev_row_close)
                    proceed = (long_base and cond_htf_long) or (short_base and cond_htf_short)

                    if debug:
                        print(f"  HTF long_ok={cond_htf_long} short_ok={cond_htf_short} proceed={proceed}")

                    if proceed:
                        signal_time = row['open_time']
                        entry_price = ema20

                        touch_ts = None
                        if require_retest:
                            # Duración aproximada del TF principal (asumimos regularidad)
                            main_tf_delta = row['open_time'] - prev_row['open_time']
                            main_open = signal_time
                            main_close_est = main_open + main_tf_delta

                            touch_slice = lower_index.loc[
                                (lower_index.index >= main_open) &
                                (lower_index.index < main_close_est)
                            ]

                            for ts_touch, mrow_touch in touch_slice.iterrows():
                                m_low = mrow_touch.get('low'); m_high = mrow_touch.get('high')
                                if pd.isna(m_low) or pd.isna(m_high):
                                    continue
                                if m_low <= entry_price <= m_high:
                                    touch_ts = ts_touch
                                    break

                            if touch_ts is None:
                                # No hubo retest dentro de la vela principal
                                if debug:
                                    print(f"  -> Señal descartada: sin retest intra {main_open} - {main_close_est}")
                                continue
                        else:
                            # Sin retest requerido: punto de inicio = apertura de la vela principal
                            touch_ts = signal_time

                        # Definir inicio ventana de fill
                        if second_touch_only or exclude_touch_minute:
                            fill_start = touch_ts + timedelta(minutes=1)
                        else:
                            fill_start = touch_ts

                        fill_deadline = fill_start + timedelta(minutes=max_fill_minutes)

                        minute_slice = lower_index.loc[
                            (lower_index.index >= fill_start) &
                            (lower_index.index < fill_deadline)
                        ]

                        fill_timestamp = None
                        if not minute_slice.empty:
                            for ts, mrow in minute_slice.iterrows():
                                m_low = mrow.get('low'); m_high = mrow.get('high')
                                if pd.isna(m_low) or pd.isna(m_high):
                                    continue
                                if m_low <= entry_price <= m_high:
                                    fill_timestamp = ts
                                    break

                        side = 'long' if long_base else 'short'

                        if fill_timestamp:
                            operation = Operation(
                                type=side,
                                price=entry_price,
                                take_profit=take_profit,
                                stop_loss=stop_loss,
                                timestamp=fill_timestamp
                            )
                            operation.signal_timestamp = signal_time
                            if debug:
                                print(f"  -> Orden {side} FILL {fill_timestamp} @ {entry_price} (touch {touch_ts})")
                        else:
                            reason = 'no_second_touch' if require_retest else 'no_fill'
                            save_record_cancel(
                                signal_timestamp=signal_time,
                                side=side,
                                entry_price=entry_price,
                                max_fill_minutes=max_fill_minutes,
                                fill_deadline=fill_deadline,
                                reason=reason
                            )
                            if debug:
                                print(f"  -> Orden {side} CANCELADA ({reason}) ventana [{fill_start}, {fill_deadline})")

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