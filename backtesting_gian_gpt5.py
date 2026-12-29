import pandas as pd
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import Optional


@dataclass
class Operation:
    """Representa una operación abierta.

    Mantiene mismo contrato de inicialización (parámetros nombrados usados en el código original)
    y mismos efectos laterales (prints y guardado en CSV) para no romper integración.
    """
    type: str
    price: float
    take_profit: float  # porcentaje (ej: 0.2 -> 0.2%) recibido
    stop_loss: float    # porcentaje
    timestamp: str

    # Campos derivados / de estado
    timestamp_closed: Optional[str] = None
    successfully: Optional[bool] = None

    def __post_init__(self):
        # Calcula niveles absolutos; preserva la lógica original.
        if self.type == 'long':
            self.take_profit = self.price * (1 + self.take_profit / 100)
            self.stop_loss = self.price * (1 - self.stop_loss / 100)
        else:
            self.take_profit = self.price * (1 - self.take_profit / 100)
            self.stop_loss = self.price * (1 + self.stop_loss / 100)
        print(f"Operación {self.type} iniciada: {self.timestamp} @ {self.price:.2f} TP={self.take_profit:.2f} SL={self.stop_loss:.2f}")

    def check_close(self, high: float, low: float) -> Optional[bool]:
        """Devuelve True si TP, False si SL, None si sigue abierta."""
        if self.type == 'long':
            if high >= self.take_profit:
                return True
            if low <= self.stop_loss:
                return False
        else:  # short
            if low <= self.take_profit:
                return True
            if high >= self.stop_loss:
                return False
        return None

    def close(self, successfully: bool, timestamp: str):
        self.timestamp_closed = timestamp
        self.successfully = successfully
        print(f"Operación {self.type} cerrada: {self.timestamp_closed}, successfully: {self.successfully}")
        self.save_record()

    def save_record(self):
        # Añade fila al CSV de operaciones (misma ruta y formato que el original)
        df = pd.DataFrame([
            {
                'timestamp': self.timestamp,
                'type': self.type,
                'price': self.price,
                'take_profit': self.take_profit,
                'stop_loss': self.stop_loss,
                'timestamp_closed': self.timestamp_closed,
                'successfully': self.successfully,
            }
        ])
        df.to_csv('operations1.csv', mode='a', header=False, index=False)

def round_down_to_15min(dt_str):
    dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
    minute = (dt.minute // 15) * 15
    rounded_dt = dt.replace(minute=minute, second=0)
    return rounded_dt.strftime("%Y-%m-%d %H:%M:%S")

def round_down_to_prev_minute(dt_str):
    dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
    rounded_dt = dt - timedelta(minutes=1)
    return rounded_dt.strftime("%Y-%m-%d %H:%M:%S")

def backtest_ema_strategy(main_csv, higher_csv, lower_csv, take_profit=0.2, stop_loss=0.2):
    """Backtest de estrategia EMA.

    Firma preservada: recibe mismas rutas y parámetros y no retorna (side-effects / CSV / prints).
    Mejora: menos duplicación, validaciones y manejo seguro de índices.
    """
    # Cargar CSVs
    main_df = pd.read_csv(main_csv)
    higher_df = pd.read_csv(higher_csv)
    lower_df = pd.read_csv(lower_csv)  # Actualmente no se usa; se conserva para mantener la firma original.

    # Filtrar años (original solo 2025; respetamos esa lógica exacta)
    main_df = main_df[main_df['open_time'].astype(str).str.startswith(('2025'))]
    higher_df = higher_df[higher_df['open_time'].astype(str).str.startswith(('2025'))]
    lower_df = lower_df[lower_df['open_time'].astype(str).str.startswith(('2025'))]

    # Orden cronológico ascendente
    main_df = main_df[::-1].reset_index(drop=True)
    higher_df = higher_df[::-1].reset_index(drop=True)
    lower_df = lower_df[::-1].reset_index(drop=True)

    for df in (main_df, higher_df, lower_df):
        df['open_time'] = df['open_time'].astype(str).str.strip()

    # Índice para acceso O(1) a temporalidad superior
    higher_index = higher_df.set_index('open_time')

    required_cols = {'EMA_20', 'EMA_50', 'MA_200', 'high', 'low', 'close'}
    missing = required_cols - set(main_df.columns)
    if missing:
        print(f"Columnas faltantes en main_df: {missing}. Abortando backtest.")
        return None  # Mantener retorno None

    operation: Optional[Operation] = None
    print("Comenzó el testing (optimizado)")

    # Iterar comenzando desde 1 para tener prev_row directo
    for i in range(1, len(main_df)):
        row = main_df.iloc[i]
        prev_row = main_df.iloc[i - 1]

        # 1. Gestión de operación abierta
        if operation:
            result = operation.check_close(high=row['high'], low=row['low'])
            if result is not None:
                operation.close(successfully=result, timestamp=row['open_time'])
                operation = None
                continue  # Pasar a la siguiente vela tras cerrar

        # 2. Intentar abrir nueva operación si no hay una abierta
        if operation is None:
            ema20 = row['EMA_20']
            ema50 = row['EMA_50']
            # Condición LONG: cruce/confirmación alcista simple preservando la intención original
            if ema20 > ema50 and prev_row['EMA_20'] <= ema20 and row['low'] <= ema20 <= row['high']:
                rounded_time = round_down_to_15min(row['open_time'])
                if rounded_time in higher_index.index:
                    h = higher_index.loc[rounded_time]
                    # Confirmación superior: ema50 > ema200 y precio superior a la EMA20 local
                    if h['EMA_50'] > h['MA_200'] and h['close'] > ema20:
                        operation = Operation(type='long', price=ema20, take_profit=take_profit, stop_loss=stop_loss, timestamp=row['open_time'])

            # Condición SHORT
            elif ema20 < ema50 and prev_row['EMA_20'] >= ema20 and row['low'] <= ema20 <= row['high']:
                rounded_time = round_down_to_15min(row['open_time'])
                if rounded_time in higher_index.index:
                    h = higher_index.loc[rounded_time]
                    if h['EMA_50'] < h['MA_200'] and h['close'] < ema20:
                        operation = Operation(type='short', price=ema20, take_profit=take_profit, stop_loss=stop_loss, timestamp=row['open_time'])

    # Si al final queda una operación abierta no se cierra (mismo comportamiento que antes).
    return None  # Explícito para claridad; mantiene contrato original.
