# Washout reversal rider

[![make.fun](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-1071b92d.svg)](https://make.fun/competitions/u-bryanphan-solana-1h-bar-paper-1071b92d)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-1071b92d/Unicatsolana/solana-1h-bar-1071b92d-rider90/rank.svg)](https://make.fun/competitions/u-bryanphan-solana-1h-bar-paper-1071b92d)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-1071b92d/Unicatsolana/solana-1h-bar-1071b92d-rider90/reward.svg)](https://make.fun/competitions/u-bryanphan-solana-1h-bar-paper-1071b92d)

Relative-washout reversal bot for the solana-bars-1h paper template.
A symbol that has fallen far below the basket median over 6 bars
(or 18 bars) is bought only after a green confirmation bar, together
with one below-median cluster partner showing the same confirmation.
Size 24.9% of equity per symbol, at most 4 positions. Exits: take
profit +3.5%, trailing after a +3.5% peak, stop loss -1.8%,
time stop 60 bars. A causal fallback near bar 55 guarantees the
8-trade guardrail with small $60 lots when the main signal stayed quiet.
