# ETF

世界中のETFを、上場情報・価格・分配・経費率・保有銘柄から比較し、根拠を自分で確認できるようにする。

[比較画面](https://kafka2306.github.io/etf/) · [データ取得状況](https://github.com/KAFKA2306/etf/actions) · [全ETFへの拡張](https://github.com/KAFKA2306/etf/issues/24)

## 何が分かるか

| 問い | 現在のデータと出典 |
| --- | --- |
| どのETFが新規上場したか | [JPX上場情報](api/v1/listings.json)・[公式原本](data/official/jpx-etf-new-listings-2026.json) |
| 価格はどう動いたか | [日次価格](data/prices/current.json)・[取得対象](data/ticker-universe.json) |
| ARKの各ETFは何を持つか | [最新保有銘柄](data/ark-views/latest.json)・[前回との差分](data/ark-views/changes.json) |
| ファンド同士でどの銘柄が重なるか | [共有銘柄・重複行列](data/ark-views/overlap.json) |
| データを検証して分析するには | [Parquet](data/ark-views/holdings-latest.parquet)・[来歴とSHA-256](data/ark-views/holdings-latest.manifest.json) |

対象は全世界の全ETF。取引所・運用会社・資産クラス・運用方式・レバレッジ・上場状態で除外しない。ETN等は区別し、公式上場一覧からファンドと取引所上場単位を識別する。取得不能な銘柄も母集団に残し、出典・市場別の収集範囲と欠損を示す。現行データはJPX新規上場、価格取得対象リスト、ARK 6ファンドの部分集合である。

## データの出典と更新

- JPX：[公式ETF一覧](https://www.jpx.co.jp/english/equities/products/etfs/issues/index.html)・[利用条件](https://www.jpx.co.jp/english/terms-of-use/index.html)。
- ARK：[公式ETF一覧](https://www.ark-funds.com/our-etfs)・[保有銘柄の取得方法](https://helpcenter.ark-funds.com/where-can-i-download-the-latest-etf-holdings)・[日付の定義](https://helpcenter.ark-funds.com/can-you-explain-the-date-listed-on-the-ark-etf-holdings-documents)。
- [ARK取得](https://github.com/KAFKA2306/etf/actions/workflows/ark-holdings-source.yml)：火曜〜土曜10:30 UTC。[価格取得](https://github.com/KAFKA2306/etf/actions/workflows/daily-prices.yml)・[JPX検証](https://github.com/KAFKA2306/etf/actions/workflows/jpx-data.yml)・[Pages配布](https://github.com/KAFKA2306/etf/actions/workflows/pages.yml)。

ARKK・ARKQ・ARKW・ARKG・ARKF・ARKXの取引終了時点の公式CSVを、`data/ark-holdings/YYYY-MM-DD/<fingerprint>.json` に追記する。文書日付は次の取引日を示すため `as_of` と `retrieved_at` を分け、ファンド・出典URL・CSV SHA-256・保有明細を保持する。同一日付・同一内容は追加せず、訂正は別fingerprintで保存する。6ファンドの日付がそろわなければ更新を停止し、ファンド別日付を示す。ARKWの取得先は `ARK_NEXT_GENERATION_TECHNOLOGY_ETF_ARKW_HOLDINGS.csv`。旧INTERNET名称のCSV、取引通知、推定値は保有明細の原本にしない。

## 保有銘柄を再現する

```sh
python -m pip install -r requirements-ark-views.txt
python -m unittest -v test_ark_holdings.py tests.test_ark_parquet
python build_ark_views.py
python scripts/build_ark_parquet.py
```

[重複集計のdbtモデル](analytics/ark_overlap/models)は正規化済みファンド×銘柄IDを入力とし、共有銘柄は2ファンド以上に保有される銘柄につき1行、行列はファンドの組につき1行を出す。値は共通銘柄数で、共通なしは0、対角セルは当該ファンドの保有銘柄数。集計は一時DuckDBで実行する。

[Parquetのdbtモデル](analytics/ark_parquet/models)は最新の6ファンドを1観測日×1ファンド×1保有銘柄の粒度で検証し、ZSTD圧縮した1ファイルにまとめる。manifestに観測日・原本SHA-256・変換コードSHA-256・出典・件数・バイナリSHA-256を保存する。原本または変換版が変わったときだけ再生成し、1MB超の生成ファイルはコミットしない。DuckDBの一時DB・ログ・targetは保存しない。

```python
import hashlib, json, duckdb
from pathlib import Path
p = Path("data/ark-views/holdings-latest.parquet")
m = json.loads(Path("data/ark-views/holdings-latest.manifest.json").read_text())
assert hashlib.sha256(p.read_bytes()).hexdigest() == m["parquet_sha256"]
print(duckdb.connect().execute(
    "select fund, count(*), sum(weight_pct) from read_parquet(?) group by fund",
    [str(p)]).fetchall())
```

[公開Parquet](https://kafka2306.github.io/etf/data/holdings-latest.parquet)・[公開manifest](https://kafka2306.github.io/etf/data/holdings-latest.manifest.json)を取得して同じハッシュを検証できる。Pagesは配布前に原本・容量・ハッシュを検証し、配布後のHTTP応答も照合する。ARK更新のコミット時のみ既存Pagesを明示起動する（[GITHUB_TOKENの公式仕様](https://docs.github.com/en/actions/concepts/security/github_token)）。

[dbt-duckdb](https://github.com/duckdb/dbt-duckdb#reading-and-writing-external-files)・[DuckDB Parquet仕様](https://duckdb.org/docs/stable/data/parquet/overview)・[GitHub容量制限](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits)。

## JPXデータAPI

[manifest.json](api/v1/manifest.json)は件数・対象期間・出典・利用条件・配布物のバイト数とSHA-256を提供する。[listings.json](api/v1/listings.json)・[CSV](api/v1/listings.csv)は上場日、コード、名称、連動対象指標、管理会社、売買単位、信託報酬、iNAV、アクティブETF区分を提供し、[facets.json](api/v1/facets.json)は管理会社・上場月・アクティブETF・iNAVの集計を提供する。公式一覧が「-」とするアクティブETFの `index_name` はnullとする。

最初にmanifestを取得し、`distributions.*.sha256` の差分で再取得対象を選ぶ。取得したファイルのSHA-256を照合する。配布基点は https://raw.githubusercontent.com/KAFKA2306/etf/main/api/v1/ 。v1の既存フィールドは削除せず、破壊的変更はv2に分離する。

```sh
python scripts/build_jpx_api.py
python scripts/jpx_listing_brief.py BEFORE.json AFTER.json --watchlist scripts/jpx-watchlist.json --out build/jpx-brief
```

上場差分はコードと正準項目で比較し、出典・取得時刻・原本SHA-256付きのbrief.jsonとbrief.mdを生成する。[watchlist](scripts/jpx-watchlist.json)は完全一致 `values` または大文字小文字を区別しない `contains` を使い、空のrulesは全件を選ぶ。必須項目が欠ければ失敗する。状態はADDED、CHANGED、UNCHANGED、REMOVED_FROM_CURRENT_SNAPSHOT。最後は後のスナップショットにないことを示し、上場廃止とは同義でない。UIにCTAを設ける場合は `jpx_brief_open` / `jpx_brief_source_open` に `schema_version: 1`、`watchlist_id`、`synthetic: false` を付け、テストは `synthetic: true` とする。

## 開発

```sh
python -m unittest discover -s tests -v
python collect_ark_holdings.py --output-dir /tmp/ark-holdings
```

後者は公式CSVを実取得する。保有明細の監査は6ファンドの整合、来歴、weightとidentityを検証する（[Issue #9](https://github.com/KAFKA2306/etf/issues/9)）。日数の経過ではなく観測データと検証結果で判断する。

[運用規約](AGENTS.md) · [ドメイン定義](ontology/project.yaml) · [共通因果・証拠モデル](https://github.com/KAFKA2306/know/blob/main/ontology/causal-evidence-core.yaml)
