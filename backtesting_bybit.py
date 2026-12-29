import pandas as pd
from datetime import datetime, timedelta

class Operation():
    def __init__(self, type, price, take_profit, stop_loss, timestamp):
        print(f"Operación {type} iniciada: {timestamp}")
        self.type = type
        self.price = price
        self.timestamp = timestamp
        self.timestamp_closed = None
        self.successfully = None
        if self.type == 'long':
            self.take_profit = price + ((price * take_profit)/100)
            self.stop_loss = price - ((price * stop_loss)/100)
        else:
            self.take_profit = price - ((price * take_profit)/100)
            self.stop_loss = price + ((price * stop_loss)/100)

    def save_record(self):
        #add row to a operations csv
        df = pd.DataFrame([{
            'timestamp': self.timestamp,
            'type': self.type,
            'price': self.price,
            'take_profit': self.take_profit,
            'stop_loss': self.stop_loss
        }])
        df.to_csv('operations.csv', mode='a', header=False, index=False)

def backtest_ema_strategy(main_df, higher_df, take_profit=0.6, stop_loss=0.3):

    row = main_df.iloc[-1]
    prev_row = main_df.iloc[-2]

    # Verificar alineación de EMAs (ejemplo: EMA20 > EMA50 > EMA200 para tendencia alcista)
    if row['EMA_20'] > row['MA_50'] > row['MA_200'] and prev_row['EMA_20'] <= row['EMA_20']:
        print("Tendencia alcista detectada")
        # Verificar si el precio toca la EMA20
        if row['low'] <= row['EMA_20'] <= row['high']:
            print("El precio ha tocado la EMA20")
            higher_row = higher_df.iloc[-1]
            higher_price = higher_row['close']
            if not higher_row.empty:
                higher_ema20 = higher_row['EMA_20']
                higher_ema50 = higher_row['MA_50']
                higher_ema200 = higher_row['MA_200']
                # Puedes agregar aquí la lógica para revisar la tendencia en la temporalidad superior
                # Por ejemplo:  EMA20 > EMA50 > EMA200
                if (higher_ema50 > higher_ema200) and (higher_price > higher_ema20):
                    print("Tendencia alcista confirmada en temporalidad superior")
                    operation = Operation(price=row['EMA_20'], take_profit=take_profit, stop_loss=stop_loss, type='long', timestamp=datetime.now())
                    return operation
    # Puedes agregar lógica para tendencia bajista si lo deseas
    if row['EMA_20'] < row['MA_50'] < row['MA_200'] and prev_row['EMA_20'] >= row['EMA_20']:
        print("Tendencia bajista detectada")
        # Verificar si el precio toca la EMA20
        if row['low'] <= row['EMA_20'] <= row['high']:
            print("El precio ha tocado la EMA20")
            # Guardar la operación (puedes agregar más lógica aquí)
            
            # Ajustar el start_time al múltiplo de 15 minutos más cercano hacia abajo


            higher_row = higher_df.iloc[-1]
            higher_price = higher_row['close']
            if not higher_row.empty:
                higher_ema20 = higher_row['EMA_20']
                higher_ema50 = higher_row['MA_50']
                higher_ema200 = higher_row['MA_200']
                # Puedes agregar aquí la lógica para revisar la tendencia en la temporalidad superior
                # Por ejemplo:  EMA20 > EMA50 > EMA200
                if (higher_ema50 < higher_ema200) and (higher_price < higher_ema20):
                    print("Tendencia bajista confirmada en temporalidad superior")
                    operation = Operation(price=row['EMA_20'], take_profit=take_profit, stop_loss=stop_loss, type='short', timestamp=datetime.now())
                    return operation
    return None