# JPX ETF上場情報の差分

`scripts/jpx_listing_brief.py` は保存済みのJPX ETF上場スナップショット2件を、銘柄コードと正本の上場項目で比較する。出典URL、取得日時、決定論的なスナップショットのSHA-256を含む `brief.json` と `brief.md` を生成する。

実行:

```text
python scripts/jpx_listing_brief.py BEFORE.json AFTER.json --out build/jpx-brief
```

既定の監視条件は `scripts/pyproject.toml` にある。任意の `--watchlist` で版管理済みJSONを指定できる。レコードの項目に対し `values` は完全一致、`contains` は大文字・小文字を区別しない部分一致とする。空の `rules` は全レコードを対象とする。正本の必須項目が欠損している場合は推定せず失敗する。

状態は `ADDED`（追加）、`CHANGED`（変更）、`UNCHANGED`（変更なし）、`REMOVED_FROM_CURRENT_SNAPSHOT`（最新スナップショットから消失）。最後の状態は後の保存済みスナップショットにコードがないことだけを示し、上場廃止の証拠として表示してはならない。

生成した差分は既存の公開経路を使ってリポジトリ・Pagesに公開する想定とする。UIに操作ボタンがある場合のイベントは `jpx_brief_open` または `jpx_brief_source_open` とし、`schema_version: 1`、`watchlist_id`、`synthetic: false` を必須とする。テスト・フィクスチャでは `synthetic: true` を設定し、実際の利用として集計しない。
