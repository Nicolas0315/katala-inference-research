# ローカル推論とLean 4による証明候補の検査

既存の stdio MCP ツール `local_infer` に Lean の命題と自然言語のヒントを送り、モデルに証明の方針を選ばせる。CLI が固定したタクティクを使って定理を生成し、ローカルの Lean が型検査する。基本の方針はLeanの初期環境で動作し、追加モジュールは `--import` で明示したときに読み込む。末尾で公理の一覧を調べ、標準の `propext`、`Classical.choice`、`Quot.sound` 以外に依存する候補は棄却する。利用できる方針は `rfl`（導入後の反射律）、`simp`、`omega`、`decide` および任意指定の既存定理の適用。モデルは番号か方針名を返す。自由記述の Lean コードを実行する機能はない。

Python 3.11以上、uv、Lean 4、設定済みの [Candle 推論MCP](https://github.com/Nicolas0315/katala-tooling/pull/186) を使う。プロジェクトのルートから起動する。

```sh
uv run --script lean_inference/prove.py --config /path/to/mcp.local.json \
  --goal '∀ n : Nat, n + 0 = n' --hint '定義による等式を試す'
```

`--goal` は利用者が形式化した1行のLean命題。`--hint` はモデルにだけ渡す自由文。Leanの入力、MCPの設定、ローカルのLakeプロジェクトは信頼できるものを指定する。このCLIは任意のLeanソースやLake設定を隔離実行するサンドボックスではない。モデルへの入力は合計2,048バイトまで。設定内でツール名 `local_infer` を提供するサーバーを使い、設定キーが `katala-infer` 以外なら `--server` で指定する。

既定ではモデルが選んだ1候補を検査する。`--search` は候補が通らなかったとき、残りの固定方針を順番に試す。JSON の `attempts[].origin` でモデルの選択（`model`）と列挙（`search`）を識別できる。終了コード0は検査済み、1は候補集合で未証明、2は命題・設定・環境・通信のエラー。候補の失敗から命題の偽は結論できない。

## 研究プロジェクトの補題を使う

[指定6リポの固定コミット・各上流CI・対象範囲](research.md)。アクセス可能な元リポの `lean/` をそのプロジェクト指定のツールチェーンでビルドしてから、`--project` に指定する。`lake env lean` で型検査するので、そのプロジェクトの依存関係と定理が使える。例えば Watson の既存定理を適用する場合は次のように実行する。

```sh
uv run --script lean_inference/prove.py --config /path/to/mcp.local.json \
  --project /path/to/watson-binary-rank/lean --import WatsonBinaryRank.Main \
  --premise WatsonBinaryRank.watson_conjecture_fails \
  --goal 'WatsonBinaryRank.binRank (WatsonBinaryRank.kronPow WatsonBinaryRank.watsonM 33) < 5 ^ 33' \
  --hint 'Apply the supplied theorem with reference.' --search
```

`reference` の成功は既存定理をこの命題へ適用できることを示す。このコマンドは入力論文の再発見やLakeプロジェクト全体の再ビルドを行わない。JSON に使用可能な定理、実際に採用した証明、検出した公理を記録する。Lean の起動パスは `--lean`、Lake の起動パスは `--lake` で指定できる。候補1件の時間上限は `--timeout` で変更できる（既定60秒）。初回の型検査には、低速ストレージからの読み込みを考慮して最低180秒を割り当てる。CI は固定のモデル応答と実際の Lean 4.34.1 で検証する。

Watson のビルドを含む統合CIは、PRに `test-watson-lean` ラベルを付けたときだけ実行する。固定コミットの元プロジェクトをビルドし、固定のモデル応答 `reference` を使って実際の定理適用と公理の監査まで確認する。
