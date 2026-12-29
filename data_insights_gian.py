import pandas as pd
import numpy as np


# Reporte de operaciones + simulación de billetera/apalancamiento.
# Ahora:
# - Usa los precios 'take_profit' y 'stop_loss' guardados en CSV (variables por trade).
# - Calcula el retorno % real de cada trade según (exit_price vs entry_price).
# - Permite tamaño fijo (base_notional) o position sizing por riesgo (risk_based_sizing).
# - Incluye fees opcionales por lado (maker/taker) y métricas en R-multiples.


def _to_bool_series(s):
    # Convierte columnas con 'True'/'False'/1/0 a booleano robusto
    return s.map(lambda x: True if str(x).lower() in ("true", "1", "t") else False)


def _sort_df_chronologically(df):
    # Ordena por el mejor timestamp disponible para simular equity
    for col in ("fill_timestamp", "signal_timestamp", "timestamp", "timestamp_closed"):
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    sort_col = "fill_timestamp" if "fill_timestamp" in df.columns else (
        "signal_timestamp" if "signal_timestamp" in df.columns else (
            "timestamp" if "timestamp" in df.columns else None
        )
    )
    if sort_col:
        df = df.sort_values(sort_col).reset_index(drop=True)
    return df


def generate_report(csv_file,
                    initial_balance: float = 100.0,
                    leverage: float = 50.0,
                    base_notional: float = 120.0,
                    # --- NUEVO: position sizing por riesgo (opcional) ---
                    risk_based_sizing: bool = False,
                    risk_pct: float = 0.1,        # 10% del balance por trade
                    cap_by_margin: bool = True,    # limita notional por margen disponible
                    # --- Fees (por lado) ---
                    fee_rate_one_side: float = 0.000235,  # 0.0006 ~ 6 bps por lado
                    ):
    df = pd.read_csv(csv_file)

    # Limpieza de tipos
    if 'successfully' in df.columns:
        df['successfully'] = _to_bool_series(df['successfully'])
    for c in ('price', 'take_profit', 'stop_loss'):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce')

    df = _sort_df_chronologically(df)

    # Métricas básicas
    total_ops = len(df)
    successful_ops = df[df['successfully'] == True]
    failed_ops = df[df['successfully'] == False]

    print("=== Operations Report ===")
    print(f"Total operations: {total_ops}")
    if total_ops > 0:
        win_ratio = len(successful_ops) / total_ops
        lose_ratio = len(failed_ops) / total_ops
        print(f"Successful operations: {len(successful_ops)}, {win_ratio:.2%}")
        print(f"Failed operations:     {len(failed_ops)}, {lose_ratio:.2%}")
    else:
        print("No operations to calculate ratios.")

    # Short
    print("=== Short Operations Report ===")
    if 'type' in df.columns:
        total_short_ops = (df['type'] == 'short').sum()
        print(f"Total short operations: {total_short_ops}")
        if total_short_ops > 0:
            short_wins = successful_ops[successful_ops['type'] == 'short']
            short_losses = failed_ops[failed_ops['type'] == 'short']
            print(f"Successful short operations: {len(short_wins)}, {(len(short_wins)/total_short_ops):.2%}")
            print(f"Failed short operations:     {len(short_losses)}, {(len(short_losses)/total_short_ops):.2%}")
        else:
            print("No short operations to calculate ratios.")
    else:
        print("Column 'type' not found.")

    # Long
    print("=== Long Operations Report ===")
    if 'type' in df.columns:
        total_long_ops = (df['type'] == 'long').sum()
        print(f"Total long operations: {total_long_ops}")
        if total_long_ops > 0:
            long_wins = successful_ops[successful_ops['type'] == 'long']
            long_losses = failed_ops[failed_ops['type'] == 'long']
            print(f"Successful long operations: {len(long_wins)}, {(len(long_wins)/total_long_ops):.2%}")
            print(f"Failed long operations:     {len(long_losses)}, {(len(long_losses)/total_long_ops):.2%}")
        else:
            print("No long operations to calculate ratios.")
    else:
        print("Column 'type' not found.")

    # Rachas
    if total_ops > 0 and 'successfully' in df.columns:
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
        print(f"Max win streak:  {max_win_streak}")

    # ================= Simulación de Billetera =================
    # Salida real por trade usando los niveles guardados en CSV
    # (si falta algún campo, se salta el trade)
    valid_mask = df[['price', 'take_profit', 'stop_loss', 'successfully']].notnull().all(axis=1) \
                 if {'price', 'take_profit', 'stop_loss', 'successfully'}.issubset(df.columns) else pd.Series([False]*len(df))
    sim_df = df[valid_mask].copy()

    if sim_df.empty:
        print("\n=== Wallet Simulation ===")
        print("No hay operaciones válidas (faltan columnas o valores).")
        return df

    # EXIT PRICE (desde CSV):
    exit_price = np.where(sim_df['successfully'],
                          sim_df['take_profit'],
                          sim_df['stop_loss'])
    sim_df['exit_price'] = exit_price

    # % movimiento realizado (positivo win, negativo loss)
    def _ret_pct(row):
        e = row['price']; x = row['exit_price']
        if row['type'] == 'long':
            return (x - e) / e
        else:
            return (e - x) / e

    sim_df['ret_pct'] = sim_df.apply(_ret_pct, axis=1)

    # % riesgo hasta SL (siempre positivo) según lado y niveles reales
    def _sl_pct(row):
        e = row['price']; sl = row['stop_loss']
        if row['type'] == 'long':
            return abs((sl - e) / e)
        else:
            return abs((e - sl) / e)

    sim_df['sl_pct_abs'] = sim_df.apply(_sl_pct, axis=1).replace(0, np.nan)

    # R-Multiple por trade: retorno en unidades de riesgo
    sim_df['R'] = sim_df['ret_pct'] / sim_df['sl_pct_abs']

    # Notional por trade
    notionals = []
    balances = []
    pnl_list = []
    fees_list = []
    balance = initial_balance
    peak = initial_balance
    drawdowns = []

    for idx, row in sim_df.iterrows():
        # Notional elegido
        if risk_based_sizing and pd.notnull(row['sl_pct_abs']) and row['sl_pct_abs'] > 0:
            risk_usd = balance * risk_pct
            notional = risk_usd / row['sl_pct_abs']  # riesgo USD = notional * sl_pct_abs
            if cap_by_margin:
                # margen requerido = notional / leverage  → no puede superar el balance
                max_notional_by_margin = balance * leverage
                notional = min(notional, max_notional_by_margin)
        else:
            notional = base_notional
            if cap_by_margin:
                max_notional_by_margin = balance * leverage
                notional = min(notional, max_notional_by_margin)

        # PnL bruto por movimiento del precio
        pnl_gross = notional * row['ret_pct']

        # Fees (por lado) → entrada + salida
        fees = notional * fee_rate_one_side * 2.0

        pnl_net = pnl_gross - fees

        balance += pnl_net
        peak = max(peak, balance)
        dd = (balance - peak) / peak

        notionals.append(notional)
        balances.append(balance)
        pnl_list.append(pnl_net)
        fees_list.append(fees)
        drawdowns.append(dd)

    sim_df['notional'] = notionals
    sim_df['pnl'] = pnl_list
    sim_df['fees'] = fees_list
    sim_df['balance'] = balances
    sim_df['drawdown'] = drawdowns

    final_balance = balances[-1] if balances else initial_balance
    total_pnl = final_balance - initial_balance
    max_drawdown = sim_df['drawdown'].min() if not sim_df.empty else 0.0

    # Promedios y factores
    wins_mask = sim_df['pnl'] > 0
    losses_mask = sim_df['pnl'] < 0
    avg_win = sim_df.loc[wins_mask, 'pnl'].mean() if wins_mask.any() else 0.0
    avg_loss = sim_df.loc[losses_mask, 'pnl'].mean() if losses_mask.any() else 0.0
    profit_factor = (-sim_df.loc[losses_mask, 'pnl'].sum() / sim_df.loc[wins_mask, 'pnl'].sum()) \
                    if (wins_mask.any() and losses_mask.any()) else (np.inf if wins_mask.any() else 0.0)

    # Win rate neta y expectancy coherente
    win_rate_gross = (sim_df['ret_pct'] > 0).mean()
    win_rate_net = (sim_df['pnl'] > 0).mean()
    expectancy_usd_net = win_rate_net * avg_win + (1 - win_rate_net) * avg_loss

    # R net (incluye fees)
    sim_df['R_net'] = (sim_df['pnl'] / sim_df['notional']) / sim_df['sl_pct_abs']
    avg_win_R_net = sim_df.loc[sim_df['pnl'] > 0, 'R_net'].mean()
    avg_loss_R_net = sim_df.loc[sim_df['pnl'] < 0, 'R_net'].mean()
    expectancy_R_net = win_rate_net * avg_win_R_net + (1 - win_rate_net) * avg_loss_R_net

    # Métricas gross (antes de fees)
    sim_df['pnl_gross'] = sim_df['pnl'] + sim_df['fees']  # restaura movimiento puro
    gross_win_sum = sim_df.loc[wins_mask, 'pnl_gross'].sum()
    gross_loss_sum = sim_df.loc[losses_mask, 'pnl_gross'].sum()
    gross_net_move = gross_win_sum + gross_loss_sum  # (positivo si edge bruto)
    fee_drag_pct = sim_df['fees'].sum() / gross_net_move if gross_net_move != 0 else np.nan

    # Re-clasificaciones
    sim_df['win_flag_gross'] = sim_df['ret_pct'] > 0
    sim_df['win_flag_net'] = sim_df['pnl'] > 0

    gross_pf = (gross_win_sum / -gross_loss_sum) if gross_loss_sum < 0 else np.inf
    net_pf = (-sim_df.loc[losses_mask, 'pnl'].sum() / sim_df.loc[wins_mask, 'pnl'].sum()) if (wins_mask.any() and losses_mask.any()) else np.inf



    # % medios y Expectancy
    win_rate = len(successful_ops) / total_ops if total_ops else 0.0
    avg_win_pct = sim_df.loc[wins_mask, 'ret_pct'].mean() if wins_mask.any() else 0.0
    avg_loss_pct = sim_df.loc[losses_mask, 'ret_pct'].mean() if losses_mask.any() else 0.0
    expectancy_usd = win_rate * avg_win + (1 - win_rate) * avg_loss
    expectancy_pct = win_rate * avg_win_pct + (1 - win_rate) * avg_loss_pct

    # Expectancy en R
    avg_win_R = sim_df.loc[wins_mask, 'R'].mean() if wins_mask.any() else 0.0
    avg_loss_R = sim_df.loc[losses_mask, 'R'].mean() if losses_mask.any() else 0.0
    expectancy_R = win_rate * avg_win_R + (1 - win_rate) * avg_loss_R

    print("\n=== Wallet Simulation ===")
    print(f"Initial balance: {initial_balance:.2f} USD")
    print(f"Final balance:   {final_balance:.2f} USD")
    print(f"Total PnL:       {total_pnl:.2f} USD ({(total_pnl/initial_balance):.2%})")
    print(f"Max drawdown:    {max_drawdown:.2%}")
    print(f"Profit factor:   {profit_factor:.2f}")

    print(f"\n--- Win Rates ---")
    print(f"Win rate gross (price move): {win_rate_gross:.2%}")
    print(f"Win rate net (after fees):   {win_rate_net:.2%}")
    print(f"Expectancy net (USD):        {expectancy_usd_net:.2f}")
    print(f"Expectancy net (R_net):      {expectancy_R_net:.2f} | Avg win R_net: {avg_win_R_net:.2f}  Avg loss R_net: {avg_loss_R_net:.2f}")

    print("\n--- Averages ---")
    print(f"Average win:     {avg_win:.2f} USD | {avg_win_pct:.2%}")
    print(f"Average loss:    {avg_loss:.2f} USD | {avg_loss_pct:.2%}")
    print(f"Expectancy/trade:{expectancy_usd:.2f} USD ({expectancy_pct:.2%})")
    print(f"Expectancy (R):  {expectancy_R:.2f} R  | Avg win R: {avg_win_R:.2f}  Avg loss R: {avg_loss_R:.2f}")

    # Info de sizing/fees
    print("\n--- Sizing & Fees ---")
    mode = "Risk-based" if risk_based_sizing else "Fixed notional"
    print(f"Mode: {mode} | base_notional={base_notional:.2f} USD | risk_pct={risk_pct:.2%}")
    print(f"Leverage: {leverage}x  | Cap by margin: {cap_by_margin}  | Fee/side: {fee_rate_one_side:.4f}")

    print("\n--- Fee Impact ---")
    print(f"Gross win sum: {gross_win_sum:.2f}  Gross loss sum: {gross_loss_sum:.2f}")
    print(f"Gross net move (before fees): {gross_net_move:.2f}")
    print(f"Total fees: {sim_df['fees'].sum():.2f}  Fee drag % of gross net: {fee_drag_pct:.2%}")
    print(f"Profit Factor gross: {gross_pf:.2f}  Profit Factor net: {net_pf:.2f}")
    print(f"Wins gross: {sim_df['win_flag_gross'].sum()}  Wins net: {sim_df['win_flag_net'].sum()}")

    # Devuelve df original con columnas enriquecidas (solo para trades válidos)
    # Si querés mergear con el df original con NaNs para no válidos:
    # return df.join(sim_df[['exit_price','ret_pct','sl_pct_abs','R','notional','pnl','fees','balance','drawdown']], how='left')
    # Diagnóstico
    print("\n=== DIAGNÓSTICO ===")
    print(f"Trades simulados (sim_df): {len(sim_df)}")
    print("Wins (sim):", wins_mask.sum(), "Losses (sim):", losses_mask.sum())
    print("Sum pnl (sim):", sim_df['pnl'].sum(), "Final balance check:", final_balance - initial_balance)
    print("Total fees:", sim_df['fees'].sum(), "Fee/trade media:", sim_df['fees'].mean())
    print("Notional stats -> min:{:.2f} max:{:.2f} mean:{:.2f}".format(sim_df['notional'].min(), sim_df['notional'].max(), sim_df['notional'].mean()))
    print("Ejemplo filas (primeras 3):")
    print(sim_df[['price','exit_price','ret_pct','notional','fees','pnl']].head(15))
    # show last 15
    print(sim_df[['price','exit_price','ret_pct','notional','fees','pnl']].tail(15))
    # hoChequeo PF bruto vs neto
    gross_win = (sim_df.loc[wins_mask, 'pnl'] + sim_df.loc[wins_mask, 'fees']).sum()
    gross_loss = (sim_df.loc[losses_mask, 'pnl'] + sim_df.loc[losses_mask, 'fees']).sum()
    print("Gross win sum:", gross_win, "Gross loss sum:", gross_loss)
    print("Net profit (calc):", sim_df['pnl'].sum())
    fee_round_trip = 2 * fee_rate_one_side
    ret_abs = sim_df['ret_pct'].abs()
    avg_abs_ret_pct = ret_abs.mean()
    gross_expectancy_ret_pct = (gross_net_move / (len(sim_df)*sim_df['notional'].iloc[0]))
    net_expectancy_ret_pct = gross_expectancy_ret_pct - fee_round_trip
    micro_threshold = fee_round_trip  # movimientos que no vencen al costo
    micro_trades = (ret_abs < micro_threshold).sum()
    print("\n--- Edge Quality ---")
    print(f"Fee round-trip pct: {fee_round_trip:.4%}")
    print(f"Avg abs move pct:   {avg_abs_ret_pct:.4%}")
    print(f"Gross expectancy pct/trade: {gross_expectancy_ret_pct:.4%}")
    print(f"Net expectancy pct/trade:   {net_expectancy_ret_pct:.4%}")
    print(f"Trades |ret_pct| < fee cost: {micro_trades} ({micro_trades/len(sim_df):.2%})")
    return sim_df


# Example usage:
# generate_report('operations1.csv')

if __name__ == "__main__":
    generate_report('operations1.csv')
