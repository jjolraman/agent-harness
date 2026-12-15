# agent-harness

**人間がルールを設計し、エージェントはその中で動く。**

> 한국어 버전: [README.ko.md](README.ko.md)

自律型AIエージェントに実作業を任せるとき、怖いのは「賢さ」ではなく「歯止めのなさ」です。
agent-harness は、エージェントが行動する**前に**人間がルールを設計し、
すべての行動をそのルールの内側に閉じ込めるための、軽量なガードレイヤーです。

エージェントは行動を「提案」するだけです。実行可否を決めるのは、
事前に設計された決定的なルール（ハーネス）であり、エージェント自身の判断ではありません。

## 概念

```
[エージェント] --提案--> [RiskGuard] --許可--> [実行]
                            |
                            +-- 拒否（理由つき） / 監査ログへ記録
```

- ルールはコードとして固定され、実行時にエージェントが書き換えることはできません。
- すべての判定は `allow / deny + 理由` で返り、監査ログ（JSONL）に追記されます。
- 損失が閾値に達したら「キルスイッチ」が発動し、新規の行動は恒久的に拒否されます。
  エージェントに「止まるかどうか」を判断させないことが要点です。

## ディレクトリ構成

```
agent-harness/
├── README.md
├── LICENSE
├── docs/
│   └── design-principles.md   # 設計原則の詳細
├── harness/
│   ├── __init__.py
│   └── guard.py               # RiskGuard 本体（標準ライブラリのみ）
├── examples/
│   ├── config.example.json    # 設定サンプル（すべて架空の例示値）
│   └── demo.py                # 架空シナリオでの実行デモ
└── tests/
    └── test_guard.py          # unittest による単体テスト
```

## デモの実行

Python 3.10+ があれば動きます。外部依存はありません。

```bash
# 架空シナリオ: 正常な許可 → 上限超過の拒否 → 損失蓄積 → キルスイッチ発動
python examples/demo.py

# 単体テスト
python -m unittest discover -s tests -v
```

デモでは以下の流れを確認できます。

1. 上限内の行動が許可される
2. 1回あたりのリスク上限を超えた行動が、理由つきで拒否される
3. 損失が積み上がるとキルスイッチが発動する
4. キルスイッチ発動後は、どれだけ小さな行動でも拒否される

判定ログは `logs/decisions.jsonl` に JSON Lines 形式で追記されます。

## 設定

`examples/config.example.json` がパラメータのサンプルです（数値はすべて例示）。

| パラメータ | 意味 |
|---|---|
| `initial_balance` | 初期残高 |
| `max_risk_per_trade_pct` | 1回の行動で許容するリスク上限（現在残高に対する %） |
| `max_total_exposure_pct` | 同時に抱えるエクスポージャーの総量上限（初期残高に対する %） |
| `kill_switch_loss_pct` | 累計実現損失がこの割合に達したら全停止（初期残高に対する %） |
| `balance_floor_pct` | 残高がこの割合以下になったら自動停止（初期残高に対する %） |

## 設計原則（要約）

詳細は [docs/design-principles.md](docs/design-principles.md) を参照してください。

1. **ルール先行設計** — エージェントを動かす前に、人間が予算・上限・禁止事項・停止条件を決める
2. **ハードストップ** — 停止はエージェントの判断ではなく、機械的な条件で発動する
3. **予算上限** — 1回・総量の両面で上限を設け、片方の突破でもう片方に逃げられないようにする
4. **禁止行動リスト** — 許可リストではなく禁止リストを明示し、想定外の行動をデフォルト拒否に寄せる
5. **監査ログ** — すべての判定を理由つきで記録し、後から検証できるようにする
6. **キル基準** — 「どこまで負けたら全部止めるか」を、運用開始前に数値で固定する
7. **人間の承認ゲート** — ルール自体の変更と再開は、必ず人間が行う

## ライセンス

MIT License — 詳細は [LICENSE](LICENSE) を参照してください。

---

## English summary

**agent-harness** — *Humans design the rules; the agent moves only inside them.*

A lightweight, dependency-free guard layer for autonomous agents. Before an
agent's proposed action is executed, a deterministic `RiskGuard` evaluates it
against rules a human designed in advance:

- per-action risk cap and total exposure cap,
- a kill switch that permanently blocks new entries once cumulative realized
  losses reach a fixed threshold,
- an automatic stop when the balance falls to a floor,
- allow/deny decisions with reasons, appended to a JSONL audit log.

Run the fictional end-to-end demo with `python examples/demo.py` and the test
suite with `python -m unittest discover -s tests -v`. Design rationale is
documented in `docs/design-principles.md` (Japanese). MIT licensed.
