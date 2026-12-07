# Katala 推論研究の参照と検証

研究8リポと Candle 推論MCP の検証対象を [sources.lock.json](sources.lock.json) に記録する。各項目は元リポのURL、コミット、対象ディレクトリ、そのGitツリー、スモークテストのコマンドを持つ。ソースとアクセス権は各管理元に残る。

## 元のチェックアウトで実行する

Python 3 と Git を使う。各プロジェクトのテストには Node.js や Rust stable など [ロックファイル](sources.lock.json) 内のコマンドに応じたツールが必要。既存のチェックアウト、または指定コミットの専用worktreeのルートを渡す。Candle MCP の場合は katala-tooling のルートを指定する。

```sh
python3 verify.py --list
python3 verify.py --checkout Epistesys /path/to/Epistesys
python3 verify.py --checkout Epistesys /path/to/Epistesys \
                  --checkout candle-inference /path/to/katala-tooling --run
```

照合では全指定先の HEAD、対象ディレクトリのGitツリー、対象内の追跡ファイルの変更と未追跡ファイルを確認する。Gitのignore対象は検査対象外。コミットが一致していれば同じ内容を持つ別のcloneでも利用できる。固定コミットのworktreeは `git worktree add --detach <新しいパス> <commit>` で準備できる。

`--run` は照合が全部通った後、指定順に各ディレクトリでテストを起動する。最初の失敗で非ゼロ終了する。Cargoのビルド先は実行中だけ使う一時ディレクトリで、外付けディスクを使う場合は `TMPDIR` を指定できる。各プロジェクトの依存取得とテスト実行には、そのプロジェクトのアクセス権と実行環境を使う。

## 統合ツールの検証

`python3 -B -m unittest -v` は一時Gitリポを作り、ルートとサブディレクトリの照合、誤ったコミット・ツリー、作業中の変更、テストの失敗を確認する。GitHub Actionsではこのテストと出典一覧の読み込みを行う。外部の研究リポを使う実機試験は各リポにアクセスできる環境で実施する。
