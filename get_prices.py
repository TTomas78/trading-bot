import requests
from datetime import datetime

def get_binance_candles(symbol="BTCUSDT", interval="1h", limit=100, offset=0):
    """
    Obtiene velas de Binance con soporte para offset (desplazamiento).
    El máximo permitido por Binance es 1000 velas por solicitud.
    El offset se implementa usando el parámetro 'endTime'.
    """
    if limit > 1000:
        raise ValueError("El máximo de velas por solicitud es 1000.")

    url = "https://api.binance.com/api/v3/klines"
    params = {
        "symbol": symbol,
        "interval": interval,
        "limit": limit
    }

    # Si offset > 0, calculamos endTime para saltar las primeras 'offset' velas
    if offset > 0:
        # Primero obtenemos la vela más reciente para saber el último close_time
        latest_params = params.copy()
        latest_params["limit"] = 1
        latest_response = requests.get(url, params=latest_params, timeout=10)
        latest_response.raise_for_status()
        latest_close_time = latest_response.json()[0][6]

        # Calculamos el tamaño de cada vela en milisegundos
        interval_map = {
            "1m": 60_000, "3m": 180_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
            "1h": 3_600_000, "2h": 7_200_000, "4h": 14_400_000, "6h": 21_600_000, "8h": 28_800_000, "12h": 43_200_000,
            "1d": 86_400_000, "3d": 259_200_000, "1w": 604_800_000, "1M": 2_592_000_000
        }
        ms_per_candle = interval_map[interval]
        # Calculamos el endTime para obtener las velas anteriores al offset
        params["endTime"] = int(latest_close_time) - (offset * ms_per_candle)

    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()
    candles = []
    for item in response.json():
        candles.append({
            "open_time": datetime.fromtimestamp(item[0] / 1000),
            "open": float(item[1]),
            "high": float(item[2]),
            "low": float(item[3]),
            "close": float(item[4]),
            "volume": float(item[5]),
            "close_time": datetime.fromtimestamp(item[6] / 1000)
        })
    return candles

def get_binance_candles_bulk(symbol="BTCUSDT", interval="1h", total=1000):
    """
    Descarga todas las velas necesarias haciendo múltiples requests hasta completar 'total'.
    """
    all_candles = []
    limit_per_request = 1000
    offset = 0

    while len(all_candles) < total:
        remaining = total - len(all_candles)
        limit = min(limit_per_request, remaining)
        candles = get_binance_candles(symbol=symbol, interval=interval, limit=limit, offset=offset)
        if not candles:
            break
        all_candles.extend(list(reversed(candles)))  # Agrega los datos al final, manteniendo el orden cronológico
        offset += limit
    return all_candles