import os
from pybit.unified_trading import HTTP
from backtesting_bybit import backtest_ema_strategy, Operation
import datetime
import pandas as pd
import time

# Configura tus claves de API aquí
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
    Abre una orden LIMIT en futuros con Take Profit (TP) y Stop Loss (SL).
    side: 'Buy' o 'Sell'
    price: precio de entrada de la orden limit
    tp_price: precio de take profit
    sl_price: precio de stop loss
    """
    # Orden principal LIMIT
    # Establece apalancamiento 50x antes de abrir la orden

    orden = session.place_order(
        category="linear",
        symbol=symbol,
        side=side,
        orderType="Limit",
        tpslMode="Partial",
        qty=qty,
        price=price,
        tpLimitPrice=str(tp_price),
        slLimitPrice=str(sl_price),
        slOrderType="Limit",
        tpOrderType="Limit",
        takeProfit=str(tp_price),
        stopLoss=str(sl_price)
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
    df = dataframe[::-1].reset_index(drop=True)
    df["EMA_20"] = df["close"].ewm(span=20, adjust=True).mean()
    df["MA_50"] = df["close"].rolling(window=50).mean()
    df["MA_200"] = df["close"].rolling(window=200).mean()
    return df

def initialize():
    hour_1_prices = get_prices("BTCUSDT", 60)
    min_15_prices = get_prices("BTCUSDT", 15)

    #5m
    df_1h = pd.DataFrame(hour_1_prices)
    df_1h = calculate_emas(df_1h)
    
    #15m
    df_15m = pd.DataFrame(min_15_prices)
    df_15m = calculate_emas(df_15m)


    return df_1h, df_15m
    

if __name__ == "__main__":
    print("Iniciando script bybit.py..")
    # Ejemplo: obtener precios
    operation = None
    
    while True:
        #revisar operaciones abiertas en bybit
        open_orders = session.get_open_orders(category="linear", symbol="BTCUSDT")
        open_orders = open_orders.get("result", {}).get("list", [])
        active_positions = session.get_positions(category="linear", symbol="BTCUSDT")
        active_positions = active_positions.get("result", {}).get("list", [])
        if open_orders:
            if active_positions:
                print(f"Posicion activa")
            else:
                print(f"Orden colocada")
                print(f"Aun no se lleno la orden")
                if operation is not None:
                    print(f"Operación en curso: {operation.timestamp}")
                    print(f"si no se filea en {operation.timestamp + datetime.timedelta(minutes=15)} la orden sera cancelada")
                    for open_order in open_orders:
                        session.cancel_order(category="linear", symbol="BTCUSDT", orderId=open_order['orderId'])
                        print("orden cancelada")
                    print("todas las ordenes han sido canceladas")     
            time.sleep(30)

        else:
            hour_1, min_15 = initialize()
            print(f'Processing {datetime.datetime.now()}')
            operation = backtest_ema_strategy(hour_1, min_15)
            if operation is not None:
                open_order_limit_tp_sl(
                    symbol="BTCUSDT",
                    side="Buy" if operation.type == "long" else "Sell",
                    qty=0.001,
                    price=operation.price,
                    tp_price=operation.take_profit,
                    sl_price=operation.stop_loss
                )
                operation.save_record()
                print(f"Operación abierta: {operation}")
                break
            else:
                print("No se abrió operación, esperando 1 segundos...")
                time.sleep(1)