import os
from pybit.unified_trading import HTTP
from backtesting_bybit_gpt5 import backtest_ema_strategy, Operation
import datetime
import pandas as pd
import time

# Configura tus claves de API aquí
# testing key 1
#testing key 2
API_KEY = os.environ["BYBIT_API_KEY"]
API_SECRET = os.environ["BYBIT_API_SECRET"]

# Conexión a Bybit
session = HTTP(
    testnet=False,  # Cambia a False para producción
    api_key=API_KEY,
    api_secret=API_SECRET
)

def get_prices(symbol="BTCUSDT", interval=5, limit=201):
    """
    Obtiene los precios de velas de 5 minutos para el símbolo dado.
    """
    res = session.get_kline(
        category="linear",
        symbol=symbol,
        interval=interval,
        limit=limit
    )
    # Extrae y acomoda los datos de las velas
    if "result" in res and "list" in res["result"]:
        velas = []
        for item in res["result"]["list"]:
            vela = {
                "start_time": int(item[0]),
                "open": float(item[1]),
                "high": float(item[2]),
                "low": float(item[3]),
                "close": float(item[4]),
                "volume": float(item[5]),
                "turnover": float(item[6])
            }
            velas.append(vela)
        return velas

def open_order_limit_tp_sl(symbol, side, qty, price, tp_price, sl_price):
    """
    Abre una orden LIMIT con TP/SL.
    Detecta hedge: side Buy -> positionIdx=1, side Sell -> positionIdx=2.
    Redondea a tick size y step size básicos (asumidos) si quieres mayor robustez.
    """
    # Convertir a float nativo (por si vienen numpy.float64)
    price = float(price)
    tp_price = float(tp_price)
    sl_price = float(sl_price)

    # (Opcional) redondeo simple; ideal: consultar /v5/market/instruments-info
    def r(v): return f"{v:.2f}"

    position_idx = 1 if side == "Buy" else 2  # hedge
    # Si estás en one-way, usa 0 u omite este campo.

    orden = session.place_order(
        category="linear",
        symbol=symbol,
        side=side,
        orderType="Limit",
        qty=str(qty),
        price=r(price),
        takeProfit=r(tp_price),
        stopLoss=r(sl_price),
        positionIdx=position_idx,
        slOrderType="Limit",
        tpOrderType="Limit",
        timeInForce="PostOnly",  # o "GTC"
        tpslMode="Partial",
        tpLimitPrice=str(tp_price),
        slLimitPrice=str(sl_price)

    )
    return orden

def abrir_orden_futuros(symbol, side, qty, order_type="Market", reduce_only=False):
    """
    Abre una orden en futuros.
    side: 'Buy' o 'Sell'
    order_type: 'Market' o 'Limit'
    """
    order = session.place_order(
        category="linear",
        symbol=symbol,
        side=side,
        orderType=order_type,
        qty=qty,
        reduceOnly=reduce_only
    )
    return order

def calculate_emas(dataframe):
    """
    Recibe un DataFrame con columna start_time (epoch ms) y genera:
    - open_time: string '%Y-%m-%d %H:%M:%S' (UTC)
    - EMAs / MAs requeridas por el backtest
    - Alias EMA_50 si el motor espera ese nombre
    Asegura orden cronológico ascendente antes de cálculos.
    """
    df = dataframe.copy()

    # Convertir epoch ms -> datetime str
    if 'start_time' in df.columns:
        dt_series = pd.to_datetime(df['start_time'], unit='ms', utc=True).dt.tz_localize(None)
        df['open_time'] = dt_series.dt.strftime('%Y-%m-%d %H:%M:%S')
    elif 'open_time' in df.columns:
        # Normalizar por si llega como int/string numérica
        df['open_time'] = pd.to_datetime(df['open_time'], errors='coerce', unit='ms', utc=True)\
            .fillna(pd.to_datetime(df['open_time'], errors='coerce', utc=True))\
            .dt.tz_localize(None).dt.strftime('%Y-%m-%d %H:%M:%S')

    # Orden ascendente por tiempo para que los cálculos de medias tengan sentido
    if 'open_time' in df.columns:
        df = df.sort_values('open_time').reset_index(drop=True)

    # Calcular indicadores sobre cierre
    df["EMA_20"] = df["close"].ewm(span=20, adjust=True).mean()
    df["MA_50"] = df["close"].rolling(window=50).mean()
    df["MA_200"] = df["close"].rolling(window=200).mean()

    # Alias si el backtest busca EMA_50 (como en backtesting_gian_gpt5)
    if 'EMA_50' not in df.columns:
        df['EMA_50'] = df['MA_50']

    return df

def initialize():
    min_5_prices = get_prices("BTCUSDT", 5)
    min_1_prices = get_prices("BTCUSDT", 1)
    min_15_prices = get_prices("BTCUSDT", 15)

    df_5m = calculate_emas(pd.DataFrame(min_5_prices))
    df_15m = calculate_emas(pd.DataFrame(min_15_prices))
    df_1m = calculate_emas(pd.DataFrame(min_1_prices))

    return df_5m, df_15m, df_1m

if __name__ == "__main__":
    print("Iniciando script bybit.py..")
    # Ejemplo: obtener precios

    while True:
        #revisar operaciones abiertas en bybit
        open_orders = session.get_open_orders(category="linear", symbol="BTCUSDT")
        open_orders = open_orders.get("result", {}).get("list", [])
        if open_orders:
            print(f"Orden abierta")
            time.sleep(30)
        else:
            min_5, min_15, min_1 = initialize()
            print(f'Processing {datetime.datetime.now()}')
            operation = backtest_ema_strategy(min_5, min_15, min_1, debug=True, require_retest=True)
            if operation is not None:
                operation.save_record()
                print(f"Operación abierta: {operation}")
                open_order_limit_tp_sl(
                    symbol="BTCUSDT",
                    side="Buy" if operation.type == "long" else "Sell",
                    qty=0.001,
                    price=operation.price,
                    tp_price=operation.take_profit,
                    sl_price=operation.stop_loss
                )
            else:
                print("No se abrió operación, esperando 1 segundo...")
                time.sleep(1)