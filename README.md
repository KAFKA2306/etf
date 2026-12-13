# etf — Global ETF evidence

[![ARK ETF holdings](https://github.com/KAFKA2306/etf/actions/workflows/ark-holdings-source.yml/badge.svg)](https://github.com/KAFKA2306/etf/actions/workflows/ark-holdings-source.yml)
[![ETF daily prices](https://github.com/KAFKA2306/etf/actions/workflows/daily-prices.yml/badge.svg)](https://github.com/KAFKA2306/etf/actions/workflows/daily-prices.yml)
[![JPX ETF data integrity](https://github.com/KAFKA2306/etf/actions/workflows/jpx-data.yml/badge.svg)](https://github.com/KAFKA2306/etf/actions/workflows/jpx-data.yml)

世界中のETFの上場情報・価格・分配・経費率・保有銘柄を収集し、再現可能な比較データを提供するrepositoryです。

## 対象範囲

全世界の全ETFを対象とします。取引所・地域・運用会社・資産クラス・運用方式・レバレッジ・上場状態で除外しません。ETN等はETFと区別します。公式上場一覧を基準にファンドと上場単位を識別し、取得不能な銘柄も母集団に残します。収集済み範囲と欠損は出典付きで公開します。

現行実装はARK 6銘柄のholdings、16銘柄の価格リスト、JPX新規上場情報に限られます。全ETFの収集は [Issue #24](https://github.com/KAFKA2306/etf/issues/24) で進めます。ARK Big Ideasのtheme mappingはholdings原本へ混ぜず、derived viewとして扱います。

## ARK公式holdings

対象:

- ARKK
- ARKQ
- ARKW
- ARKG
- ARKF
- ARKX

一次情報:

- https://www.ark-funds.com/our-etfs
- https://helpcenter.ark-funds.com/where-can-i-download-the-latest-etf-holdings
- https://helpcenter.ark-funds.com/can-you-explain-the-date-listed-on-the-ark-etf-holdings-documents

ARK公式はholdingsを各取引日の終了時に更新し、holdings文書の日付は次の取引日を示すと説明しています。そのため `as_of` と `retrieved_at` を分離して保持します。

## 正準データ

日次snapshot:

```text
data/ark-holdings/YYYY-MM-DD/<source-fingerprint>.json
```

各snapshotは次を保持します。

- fund ticker
- as-of
- retrieved_at
- official CSV URL
- official CSV SHA-256
- holdings rows

保存先はcontent-addressedです。同一as-ofで公式CSVの内容が同じ場合は重複snapshotを作らず、同一as-ofでも公式CSVが改訂された場合は別fingerprintとして追加します。既存snapshotは上書きしません。

## Derived views

- [`data/ark-views/latest.json`](data/ark-views/latest.json): 最新snapshotとsource metadata
- [`data/ark-views/changes.json`](data/ark-views/changes.json): 前回比の追加・削除・weight変化
- [`data/ark-views/overlap.json`](data/ark-views/overlap.json): 複数fundに共通するholding
- [Parquet + dbt](docs/parquet-dbt.md): 同じraw snapshotの最新6ファンドをZSTD圧縮し、dbtのSQL/テストで再現・検証する（`data/ark-views/holdings-latest.parquet`）。取得できない属性を補完しない

再生成:

```bash
python -m pip install -r requirements-ark-views.txt
python build_ark_views.py
```

raw snapshotから決定的に再生成します。Overlapの集計は[ARK overlapの定義とdbtモデル](analytics/ark_overlap/index.md)を参照してください。このフォルダはObsidianでVaultとして開けます。

## 自動取得

[`ARK ETF holdings`](https://github.com/KAFKA2306/etf/actions/workflows/ark-holdings-source.yml) は米国取引日の終了後を狙って火曜〜土曜 10:30 UTCに実行します。

処理:

```text
official ARK CSV
  -> fund identity / as-of validation
  -> append-only snapshot
  -> changes / overlap rebuild
  -> changed files only commit
```

同じ公式CSVを再取得しただけならcommitしません。6 fundのas-ofが一致しない場合は保存せず失敗します。

## 検証

上記の依存パッケージをインストールしてから実行します。

```bash
python -m unittest -v test_ark_holdings.py
python collect_ark_holdings.py --output-dir /tmp/ark-holdings
```

unit testsはparser、現行ARKX file名、append-only保存、changes/overlap再生成を検証します。Pull Requestではさらに6 fundの公式CSVを実取得してsource driftを検出します。

## 取得日付の不一致と完了判定

ARKWの公式CSVは、名称変更後の `ARK_NEXT_GENERATION_TECHNOLOGY_ETF_ARKW_HOLDINGS.csv` を正準取得先にします。旧 `ARK_NEXT_GENERATION_INTERNET_ETF_ARKW_HOLDINGS.csv` は更新停止を確認したため利用しません。

6 fundの公式CSVが異なる日付を返した場合は、異なる時点のholdingsを混ぜずに保存を拒否します。失敗ログにはfund別のas-of日付を表示します。公式CSVの更新遅延やsource変更を確認し、第三者archiveや推測値で穴埋めしません。正常な取得と再実行が確認できるまで新しいsnapshotと公開viewは更新されません。

Issue #9のrepository側の完了判定は、保存済みの日次セットに6 fundがそろい、provenanceとweight/identity監査が通ることです。60取引日の自然な経過は完了条件ではなく、観測日数は参考情報です。取得・保存・公開の実運用成功は、このrepository側の判定とは別に確認します。

## 既存ETF比較データ

ARK holdingsとは別系統として、既存のETF価格snapshotとJPX公式listing snapshotも現在のrepositoryに残っています。

- [`data/prices/current.json`](data/prices/current.json)
- [`api/v1/manifest.json`](api/v1/manifest.json)
- [`api/v1/listings.json`](api/v1/listings.json)

ARK holdingsのfact生成では価格・JPX上場情報を参照しません。

## 注意

本repositoryは観測データと再現可能なderived viewを提供します。ARKの投資テーマ・将来予測・推奨をholdings factとして保存しません。

## Operational ontology

[Project ontology](ontology/project.yaml) defines domain objects, evidence-bearing relations, guarded actions and outcome metrics under the [shared Causal–Evidence Core](https://github.com/KAFKA2306/know/blob/main/ontology/causal-evidence-core.yaml). This contract does not add real-world execution capability or replace this repository's canonical source.
