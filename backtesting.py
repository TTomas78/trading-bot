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

    def close(self, successfully, timestamp):
        self.timestamp_closed = timestamp
        self.successfully = successfully
        print(f"Operación {self.type} cerrada: {self.timestamp_closed}, successfully: {self.successfully}")

    def save_record(self):
        #add row to a operations csv
        df = pd.DataFrame([{
            'timestamp': self.timestamp,
            'type': self.type,
            'price': self.price,
            'take_profit': self.take_profit,
            'stop_loss': self.stop_loss,
            'timestamp_closed': self.timestamp_closed,
            'successfully': self.successfully
        }])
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

def backtest_ema_strategy(main_csv, higher_csv, lower_csv, take_profit=0.4, stop_loss=0.2):
    # Cargar los CSV
    main_df = pd.read_csv(main_csv)
    higher_df = pd.read_csv(higher_csv)
    lower_df = pd.read_csv(lower_csv)

    #get values from 2024 and 2025 only
    main_df = main_df[main_df['open_time'].str.startswith(('2025'))]
    higher_df = higher_df[higher_df['open_time'].str.startswith(('2025'))]
    lower_df = lower_df[lower_df['open_time'].str.startswith(('2025'))]

    # Asegurar que las fechas estén en orden cronológico (ascendente)
    main_df = main_df[::-1].reset_index(drop=True)
    higher_df = higher_df[::-1].reset_index(drop=True)
    lower_df = lower_df[::-1].reset_index(drop=True)

    main_df['open_time'] = main_df['open_time'].astype(str).str.strip()
    higher_df['open_time'] = higher_df['open_time'].astype(str).str.strip()
    lower_df['open_time'] = lower_df['open_time'].astype(str).str.strip()

    operation = None
    print("comenzo el testing")

    for i, row in main_df.iterrows():
        
        if i > 0:
            prev_row = main_df.iloc[i - 1]
        else:
            prev_row = None
        
        if prev_row is not None:

            if operation is not None:
                # Si ya hay una operación abierta, verificar si se cumple el take profit o stop loss
                if operation.type == 'long':
                    if row['high'] >= operation.take_profit:
                        print(f"Operación cerrada: {operation}")
                        operation.close(successfully=True, timestamp=row['open_time'])
                        operation.save_record()
                        operation = None
                        continue
                    if row['low'] <= operation.stop_loss:
                        print(f"Operación cerrada: {operation}")
                        operation.close(successfully=False, timestamp=row['open_time'])
                        operation.save_record()
                        operation = None
                        continue

                if operation.type == 'short':
                    if row['low'] <= operation.take_profit:
                        print(f"Operación cerrada: {operation}")
                        operation.close(successfully=True, timestamp=row['open_time'])
                        operation.save_record()
                        operation = None
                        continue
                    if row['high'] >= operation.stop_loss:
                        print(f"Operación cerrada: {operation}")
                        operation.close(successfully=False, timestamp=row['open_time'])
                        operation.save_record()
                        operation = None
                        continue
            
            else:

                # Verificar alineación de EMAs (ejemplo: EMA20 > EMA50 > EMA200 para tendencia alcista)
                if row['EMA_20'] > row['MA_50'] > row['MA_200'] and prev_row['EMA_20'] <= row['EMA_20']:
                    # Verificar si el precio toca la EMA20
                    if row['low'] <= row['EMA_20'] <= row['high']:

                        # Buscar el mismo timestamp en el dataframe de mayor temporalidad
                        rounded_open_time = round_down_to_15min(row['open_time'])

                        higher_row = higher_df[higher_df['open_time'] == rounded_open_time]
                        higher_price = higher_row.iloc[0]['close']
                        if not higher_row.empty:
                            higher_ema20 = higher_row.iloc[0]['EMA_20']
                            higher_ema50 = higher_row.iloc[0]['MA_50']
                            higher_ema200 = higher_row.iloc[0]['MA_200']
                            # Puedes agregar aquí la lógica para revisar la tendencia en la temporalidad superior
                            # Por ejemplo:  EMA20 > EMA50 > EMA200
                            if (higher_ema50 > higher_ema200) and (higher_price > higher_ema20):

                                lower_row = lower_df[lower_df['open_time'] == row['open_time']]
                                lower_row_minus_1 = lower_df[lower_df['open_time'] == round_down_to_prev_minute(row['open_time'])]
                                lower_price = lower_row.iloc[0]['open']
                                if not lower_row.empty and not lower_row_minus_1.empty:
                                    lower_row_minus_1_ema_20 = lower_row_minus_1.iloc[0]['EMA_20']
                                    lower_ema20 = lower_row.iloc[0]['EMA_20']
                                    lower_ema50 = lower_row.iloc[0]['MA_50']
                                    lower_ema200 = lower_row.iloc[0]['MA_200']
                                    # Puedes agregar aquí la lógica para revisar la tendencia en la temporalidad inferior
                                    # Por ejemplo:  EMA20 < EMA50 < EMA200
                                    if (lower_ema50 > lower_ema200) and (lower_row_minus_1_ema_20 < lower_ema20):
                                        # Si hay tendencia bajista en la temporalidad inferior, abrir operación
                                        operation = Operation(price=row['EMA_20'], take_profit=take_profit, stop_loss=stop_loss, type='long', timestamp=row['open_time'])

                # Puedes agregar lógica para tendencia bajista si lo deseas
                if row['EMA_20'] < row['MA_50'] < row['MA_200'] and prev_row['EMA_20'] >= row['EMA_20']:
                    # Verificar si el precio toca la EMA20
                    if row['low'] <= row['EMA_20'] <= row['high']:
                        # Guardar la operación (puedes agregar más lógica aquí)
                        
                        # Ajustar el open_time al múltiplo de 15 minutos más cercano hacia abajo



                        rounded_open_time = round_down_to_15min(row['open_time'])

                        higher_row = higher_df[higher_df['open_time'] == rounded_open_time]
                        higher_price = higher_row.iloc[0]['close']
                        if not higher_row.empty:
                            higher_ema20 = higher_row.iloc[0]['EMA_20']
                            higher_ema50 = higher_row.iloc[0]['MA_50']
                            higher_ema200 = higher_row.iloc[0]['MA_200']
                            # Puedes agregar aquí la lógica para revisar la tendencia en la temporalidad superior
                            # Por ejemplo:  EMA20 > EMA50 > EMA200
                            if (higher_ema50 < higher_ema200) and (higher_price < higher_ema20):

                                lower_row = lower_df[lower_df['open_time'] == row['open_time']]
                                lower_row_minus_1 = lower_df[lower_df['open_time'] == round_down_to_prev_minute(row['open_time'])]
                                lower_price = lower_row.iloc[0]['open']
                                if not lower_row.empty and not lower_row_minus_1.empty:
                                    lower_row_minus_1_ema_20 = lower_row_minus_1.iloc[0]['EMA_20']
                                    lower_ema20 = lower_row.iloc[0]['EMA_20']
                                    lower_ema50 = lower_row.iloc[0]['MA_50']
                                    lower_ema200 = lower_row.iloc[0]['MA_200']
                                    # Puedes agregar aquí la lógica para revisar la tendencia en la temporalidad inferior
                                    # Por ejemplo:  EMA20 < EMA50 < EMA200
                                    if (lower_ema50 < lower_ema200) and (lower_row_minus_1_ema_20 > lower_ema20):
                                        operation = Operation(price=row['EMA_20'], take_profit=take_profit, stop_loss=stop_loss, type='short', timestamp=row['open_time'])
