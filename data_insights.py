import pandas as pd

# Reporte de operaciones + simulación de billetera/apalancamiento.
# Se mantiene la lógica original y se añade gestión de capital.
# Supuestos añadidos (pueden parametrizarse en futuro):
# - balance inicial: 1000 USD
# - apalancamiento: 50x
# - tamaño notional fijo: 10000 USD por operación (equivale a 200 USD de margen con 50x)
# - TP y SL representan +/-0.2% de movimiento del precio (ya viene en el CSV como precios alcanzados)
# - Ganancia/Pérdida por operación = notional * (salida - entrada)/entrada para LONG
#   Para SHORT = notional * (entrada - salida)/entrada
# - Si 'successfully' == True asumimos que llegó a take_profit; si False asumimos que pegó stop_loss.

def generate_report(csv_file,
                    initial_balance: float = 1000.0,
                    leverage: float = 50.0,
                    notional: float = 10000.0,
                    tp_pct: float = 0.002,
                    sl_pct: float = 0.002):
    df = pd.read_csv(csv_file)
    # Orden temporal por timestamp de apertura para simulación de equity.
    if 'timestamp' in df.columns:
        df = df.sort_values('timestamp').reset_index(drop=True)

    total_ops = len(df)
    successful_ops = df[df['successfully'] == True]
    failed_ops = df[df['successfully'] == False]

    print("=== Operations Report ===")
    print(f"Total operations: {total_ops}")
    if total_ops > 0:
        win_ratio = len(successful_ops) / total_ops
        lose_ratio = len(failed_ops) / total_ops
        print(f"Successful operations: {len(successful_ops)}, {win_ratio:.2%}")
        print(f"Failed operations: {len(failed_ops)}, {lose_ratio:.2%}")
    else:
        print("No operations to calculate ratios.")

    # Short
    print("=== Short Operations Report ===")
    total_short_ops = (df['type'] == 'short').sum()
    print(f"Total short operations: {total_short_ops}")
    if total_short_ops > 0:
        short_wins = successful_ops[successful_ops['type'] == 'short']
        short_losses = failed_ops[failed_ops['type'] == 'short']
        print(f"Successful short operations: {len(short_wins)}, {(len(short_wins)/total_short_ops):.2%}")
        print(f"Failed short operations: {len(short_losses)}, {(len(short_losses)/total_short_ops):.2%}")
    else:
        print("No short operations to calculate ratios.")

    # Long
    print("=== Long Operations Report ===")
    total_long_ops = (df['type'] == 'long').sum()
    print(f"Total long operations: {total_long_ops}")
    if total_long_ops > 0:
        long_wins = successful_ops[successful_ops['type'] == 'long']
        long_losses = failed_ops[failed_ops['type'] == 'long']
        print(f"Successful long operations: {len(long_wins)}, {(len(long_wins)/total_long_ops):.2%}")
        print(f"Failed long operations: {len(long_losses)}, {(len(long_losses)/total_long_ops):.2%}")
    else:
        print("No long operations to calculate ratios.")

    # Rachas
    if total_ops > 0:
        loss_streak = max_loss_streak = 0
        win_streak = max_win_streak = 0
        for ok in df['successfully']:
            if not ok:
                loss_streak += 1
                max_loss_streak = max(max_loss_streak, loss_streak)
                win_streak = 0
            else:
                win_streak += 1
                max_win_streak = max(max_win_streak, win_streak)
                loss_streak = 0
        print(f"Max loss streak: {max_loss_streak}")
        print(f"Max win streak: {max_win_streak}")

    # ================= Gestión de Billetera =================
    # Para cada operación calculamos el precio de salida esperado basado en TP/SL porcentual.
    # Si successfully True -> salida = take_profit (ya en CSV) o calculamos porcentaje +tp_pct.
    # Para robustez recalculamos usando porcentaje (prioriza consistencia numérica).
    entry = df['price']
    # Salida esperada por éxito / fallo usando porcentajes estándar.
    long_tp_price = entry * (1 + tp_pct)
    long_sl_price = entry * (1 - sl_pct)
    short_tp_price = entry * (1 - tp_pct)
    short_sl_price = entry * (1 + sl_pct)

    exit_price = []
    for idx, row in df.iterrows():
        if row['type'] == 'long':
            price = long_tp_price.iloc[idx] if row['successfully'] else long_sl_price.iloc[idx]
        else:  # short
            price = short_tp_price.iloc[idx] if row['successfully'] else short_sl_price.iloc[idx]
        exit_price.append(price)
    df['sim_exit_price'] = exit_price

    # PnL por operación.
    pnl = []
    ret_pct = []
    for idx, row in df.iterrows():
        e = row['price']
        x = row['sim_exit_price']
        if row['type'] == 'long':
            pct = (x - e) / e
        else:
            pct = (e - x) / e
        # Teórico debería ser +/- tp_pct o sl_pct
        ret_pct.append(pct)
        pnl.append(notional * pct)
    df['ret_pct'] = ret_pct
    df['pnl'] = pnl

    # Equity curve
    balance_list = []
    balance = initial_balance
    peak = initial_balance
    drawdowns = []
    for val in df['pnl']:
        balance += val  # PnL afecta balance (suponiendo sin fees y margen liberado tras cierre)
        balance_list.append(balance)
        peak = max(peak, balance)
        dd = (balance - peak) / peak
        drawdowns.append(dd)
    df['balance'] = balance_list
    df['drawdown'] = drawdowns

    final_balance = balance_list[-1] if balance_list else initial_balance
    total_pnl = final_balance - initial_balance
    max_drawdown = df['drawdown'].min() if not df.empty else 0.0
    avg_win = df[df['pnl'] > 0]['pnl'].mean() if (df['pnl'] > 0).any() else 0.0
    avg_loss = df[df['pnl'] < 0]['pnl'].mean() if (df['pnl'] < 0).any() else 0.0
    profit_factor = (-df[df['pnl'] > 0]['pnl'].sum() / df[df['pnl'] < 0]['pnl'].sum()) if (df['pnl'] < 0).any() else float('inf')

    # Métricas adicionales solicitadas: ganancia y pérdida promedio por operación (USD y %) y expectancy.
    win_rate = len(successful_ops)/total_ops if total_ops else 0
    avg_win_pct = df[df['ret_pct'] > 0]['ret_pct'].mean() if (df['ret_pct'] > 0).any() else 0.0
    avg_loss_pct = df[df['ret_pct'] < 0]['ret_pct'].mean() if (df['ret_pct'] < 0).any() else 0.0
    expectancy = win_rate * avg_win + (1 - win_rate) * avg_loss  # en USD por trade
    expectancy_pct = win_rate * avg_win_pct + (1 - win_rate) * avg_loss_pct

    print("\n=== Wallet Simulation ===")
    print(f"Initial balance: {initial_balance:.2f} USD")
    print(f"Final balance:   {final_balance:.2f} USD")
    print(f"Total PnL:       {total_pnl:.2f} USD ({(total_pnl/initial_balance):.2%})")
    print(f"Max drawdown:    {max_drawdown:.2%}")
    print(f"Average win:     {avg_win:.2f} USD")
    print(f"Average loss:    {avg_loss:.2f} USD")
    print(f"Profit factor:   {profit_factor:.2f}")
    # Añadido: mostrar el valor promedio en USD junto al porcentaje
    print(f"Avg win %:       {avg_win_pct:.2%} ({avg_win:.2f} USD)")
    print(f"Avg loss %:      {avg_loss_pct:.2%} ({avg_loss:.2f} USD)")
    print(f"Expectancy/trade:{expectancy:.2f} USD ({expectancy_pct:.2%})")
    print(f"Risk per trade (pct): {tp_pct:.2%} / {sl_pct:.2%} (TP/SL)")
    print(f"Leverage: {leverage}x  Notional por operación: {notional} USD  Margen usado aprox: {notional/leverage:.2f} USD")

    # ROI esperado teórico (simple) por relación simétrica
    roi = (tp_pct / sl_pct) if sl_pct != 0 else float('inf')
    print(f"Theoretical R:R ratio: {roi:.2f}")

    # Opcional: devolver df enriquecido
    return df


# Example usage:
# generate_report('operations.csv')

if __name__ == "__main__":
    generate_report('operations1.csv')