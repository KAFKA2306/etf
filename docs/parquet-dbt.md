---
okf_version: "0.3"
title: "ETFデータのParquetとdbt"
description: "ARKの正準スナップショットから検証済みの単一Parquetを生成し、GitHub上で効率的に配布する方法。"
tags:
  - etf/data
  - etf/analytics
---

# ETFデータのParquetとdbt

## データ処理をdbtに移行する方法

データの取得・保存、表の変換、公開の3つを分ける。取得は公式原本をそのまま残す。変換・集計はdbtのSQLモデルに一度だけ書き、公開側は結果をJSON・Parquet・APIに整形する。Pythonは入出力、外部通信、出典・ハッシュの検証と実行制御を担当する。

| 対象 | 変換の正本 | 出力 |
| --- | --- | --- |
| ARK保有銘柄の前回比 | [mart_ark_holding_changes.sql](../analytics/ark_overlap/models/marts/mart_ark_holding_changes.sql) | `changes.json` |
| ARKファンド間の重なり | [ark_overlap_matrix.sql](../analytics/ark_overlap/models/ark_overlap_matrix.sql)・[ark_shared_holdings.sql](../analytics/ark_overlap/models/ark_shared_holdings.sql) | `overlap.json` |
| ARK最新保有銘柄 | [ark_parquet](../analytics/ark_parquet/) | `holdings-latest.parquet` |

前回比では、同じファンドと銘柄IDをキーに前回・今回を完全外部結合する。今回だけ存在する銘柄は追加、前回だけなら削除、両方に存在しweightが違えば変化。欠損は0に置き換えず、前回が存在しない初回は全銘柄を追加として扱う。これらと重なりは同じ一時DuckDB・同じdbt実行で生成する。

次の移行では、残るPython集計（ARK監査・readiness、JPX APIのfacetsなど）の入力粒度・欠損・出力契約を確認し、既存dbtの `source()` / `ref()` で依存を明示する。同じ保存済み原本で旧出力との一致を確認してから呼び出し元を切り替え、旧集計を削除する。取得・公開処理をSQLへ無理に移さない。新規のスケジューラや重複する変換を作らない。

構成の根拠: [dbt公式のモデル構成](https://docs.getdbt.com/best-practices/how-we-structure/1-guide-overview)。

## 正本と派生データ

- 正本: `data/ark-holdings/YYYY-MM-DD/<fingerprint>.json`（訂正を含め追記保存）
- 変換: `analytics/ark_parquet/models/`（dbt-duckdbで列型を変換し、生成処理で入力と出力を検証）
- 派生: `data/ark-views/holdings-latest.parquet`（ZSTD圧縮、最新時点の1ファイル）
- 配布記録: `data/ark-views/holdings-latest.manifest.json`（観測日、原本SHA-256、変換コードSHA-256、出典URL、件数、バイナリSHA-256）
- 公開: `https://kafka2306.github.io/etf/data/holdings-latest.parquet`（Pagesに配布された場合）

Parquetの1行は「1観測日 × 1ファンド × 1保有銘柄」。最新の6ファンドだけを含む。過去の訂正・原本は既存のJSONに残す。

**実測（2026-11-20観測分）**: 6ファンド・232行・9,030バイト。対応する原本スナップショットは78,609バイト。Parquetは保有銘柄の表示用列へ絞っているため、これは圧縮率ではなく配布バイト数の比較。GitHubへの反映は [Parquet派生データ](../data/ark-views/holdings-latest.manifest.json) のSHA-256で確認する。元ファイルが変わらなければ生成・コミットを省略する。

## 実行

```sh
python -m pip install -r scripts/requirements-ark-views.txt
python scripts/build_ark_views.py
python scripts/build_ark_parquet.py
```

新しい依存パッケージや日次ジョブは作らない。既存の「ARK ETF holdings」ワークフローが取得・検証・Parquet化・変更分のみコミットを一度に実行する。

## データを検証して読む

```python
import hashlib, json, duckdb
from pathlib import Path
p = Path("data/ark-views/holdings-latest.parquet")
m = json.loads(Path("data/ark-views/holdings-latest.manifest.json").read_text())
assert hashlib.sha256(p.read_bytes()).hexdigest() == m["parquet_sha256"]
db = duckdb.connect()
print(db.execute("select fund, count(*), sum(weight_pct) from read_parquet(?) group by fund order by fund", [str(p)]).fetchall())
```

データはレコメンドやETF全市場の網羅データではない。利用者が持つ別のETFスクリーニングCSV、第三者の契約対象データ、非公開の口座情報はここにアップロードしない。

## GitHub保管効率

- 数百行を日付ごとに細分割すると小さいParquetが乱立するので、最新を1つにまとめる。
- 1MB超の生成ファイルはこのパイプラインでコミットを拒否する。巨大な履歴はGitHub Releasesやオブジェクトストレージへ移す。
- dbtのSQLと設定のみGitで履歴管理し、一時的なDuckDBファイル、dbtログ、`target/`は保存しない。
- バイナリの配布とブラウザ表示は別物。finBIは軽いCSV/JSON等の表示契約を介して参照し、ブラウザのParquetデコードを前提にしない。

## 参照仕様

- [dbt-duckdb external materialization](https://github.com/duckdb/dbt-duckdb#reading-and-writing-external-files)
- [DuckDB Parquet](https://duckdb.org/docs/stable/data/parquet/overview)
- [GitHub repository limits](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits)

## 配布の合否

PagesのビルドはParquetとmanifestの両方を必須として、配布前にSHA-256・容量・原本SHAを検証する。1つでも欠ければデプロイしない。ファイルがGitHub mainにあることと公開URLでHTTP取得できることは別の事象なので、リリース確認では公開先も別途照合する。

変換スクリプト・dbt SQL/YAMLのいずれかが変更された場合は、原本に変更がなくても新しい変換版として生成・検証する。原本と変換版が同一なら不要な再変換を避ける。

### 日次更新と公開の連動

GitHub Actionsの`GITHUB_TOKEN`でコミットした更新は、別ワークフローの`push`を起動しない。ARK取得ジョブで原本またはParquetの変更がコミットされた場合だけ、同じ既存Pagesワークフローを`workflow_dispatch`で明示起動する。変更がない日は起動しない。

出典: [GitHub公式 GITHUB_TOKENとworkflow実行](https://docs.github.com/en/actions/concepts/security/github_token)。本番の合否はPagesがアップロードしたという記録ではなく、デプロイ後のHTTPでParquetとmanifestを再取得してSHA-256を比較する。

## 保有銘柄の重なり

ARK公式の保有銘柄データを保存した最新スナップショットから、複数のファンドが保有する銘柄と、ファンド同士で重なる銘柄数を集計します。入力はファンドと銘柄IDの組につき1行です。[^ark-funds][^holdings-source]

- [共有銘柄一覧](../analytics/ark_overlap/models/ark_shared_holdings.sql)は、複数ファンドに共通する銘柄につき1行を返します。[^shared-model]
- [重なり行列](../analytics/ark_overlap/models/ark_overlap_matrix.sql)は、6本の対象ファンドの組につき1行を返します。重なりは銘柄数で表し、共通銘柄がなければ0、対角セルはそのファンドの銘柄数です。[^matrix-model]

リポジトリのルートで `python scripts/build_ark_views.py` を実行すると、一時DuckDBで `dbt run` が走り、集計結果を `data/ark-views/overlap.json` に出力します。

[^ark-funds]: [ARK公式のETF一覧](https://www.ark-funds.com/our-etfs)。
[^holdings-source]: [dbtが参照する正規化済み入力](../analytics/ark_overlap/models/sources.yml)。
[^shared-model]: 銘柄ごとにファンドを数え、2本以上の行を残します。
[^matrix-model]: 共通の銘柄IDでファンドの組を数えます。
