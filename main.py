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

def main():
    #add_ema_columns("1m.csv")
    #add_ema_columns("5m.csv")
    #add_ema_columns("15m.csv")
    #backtest_ema_strategy("5m.csv", "15m.csv", "1m.csv")
    open_orders = session.get_open_orders(category="linear", symbol="BTCUSDT")
    open_orders = open_orders.get("result", {}).get("list", [])
    print(open_orders)
    active_positions = session.get_positions(category="linear", symbol="BTCUSDT")
    active_positions = active_positions.get("result", {}).get("list", [])
    print(active_positions)
if __name__ == "__main__":
    main()