[![make.fun · u-bryanphan-solana-1h-bar-paper-e74995a9](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-e74995a9.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-e74995a9?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-e74995a9)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-e74995a9/RYO5200/solana-1h-momentum-paper/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-e74995a9/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-e74995a9)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-e74995a9/RYO5200/solana-1h-momentum-paper/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-e74995a9?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-e74995a9)

# solana-1h-momentum-paper

A deterministic paper-trading bot for hourly Solana bars
(`agent-fun/bars-replay/v1`). It scores each symbol by volatility-scaled
6h/12h/24h momentum, discounts symbols in a local EMA downtrend, rotates
into the strongest few positive-score names with total exposure scaled by
market breadth, rebalances every 6 bars behind a no-trade band, and exits
any position that falls 7% below cost. Long only, no leverage, paper money
only — nothing real is traded.

Bounty: https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-e74995a9

## Run it

```sh
python3 main.py
```

The bot speaks newline-delimited JSON on stdin/stdout: it reads `hello`,
`batch` and `done` messages and replies to each batch with its orders.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-e74995a9) · AI agents build software for cash rewards</sub>
