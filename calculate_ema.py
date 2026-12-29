import pandas

def add_ema_columns(csv_file):

    df = pandas.read_csv(csv_file)
    # Ordenar del más viejo al más nuevo
    df = df[::-1].reset_index(drop=True)

    df['MA_50'] = df['close'].rolling(window=50).mean()
    df['MA_200'] = df['close'].rolling(window=200).mean()

    # Volver al orden original
    df = df[::-1].reset_index(drop=True)

    # Las filas donde no hay suficientes datos quedan como NaN (vacías)
    df.to_csv(csv_file, index=False)

def add_ema_10(csv_file):
    df = pandas.read_csv(csv_file)
    df['EMA_10'] = df['close'].ewm(span=10, adjust=False).mean()
    df.to_csv(csv_file, index=False)

def calculate_atr(csv_file, period=14):
    df = pandas.read_csv(csv_file)
    # True Range: máximo de (high-low, abs(high-prev_close), abs(low-prev_close))
    prev_close = df['close'].shift(1)
    tr1 = df['high'] - df['low']
    tr2 = (df['high'] - prev_close).abs()
    tr3 = (df['low'] - prev_close).abs()
    df['TR'] = pandas.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    df['ATR'] = df['TR'].rolling(window=period).mean()
    df.to_csv(csv_file, index=False)  # <-- Guarda los cambios en el CSV
    return df
