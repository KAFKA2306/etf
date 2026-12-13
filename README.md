# etf：ARK ETF保有銘柄

[![ARK ETF holdings](https://github.com/KAFKA2306/etf/actions/workflows/ark-holdings-source.yml/badge.svg)](https://github.com/KAFKA2306/etf/actions/workflows/ark-holdings-source.yml)
[![ETF daily prices](https://github.com/KAFKA2306/etf/actions/workflows/daily-prices.yml/badge.svg)](https://github.com/KAFKA2306/etf/actions/workflows/daily-prices.yml)
[![JPX ETF data integrity](https://github.com/KAFKA2306/etf/actions/workflows/jpx-data.yml/badge.svg)](https://github.com/KAFKA2306/etf/actions/workflows/jpx-data.yml)

ARKの公開保有銘柄を観測時点付きで保存し、銘柄の追加・削除、組入比率の変化、ファンド間の保有銘柄の重なりを再生成できるリポジトリです。

正本の責務は `ark-etf-holdings` への名称変更後も同じです。ARK Big Ideasのテーマ分類は保有銘柄の原本に混ぜず、派生データとして扱います。

## ARK公式保有銘柄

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

ARK公式は保有銘柄を各取引日の終了時に更新し、保有銘柄文書の日付は次の取引日を示すと説明しています。そのため `as_of` と `retrieved_at` を分離して保持します。

## 正準データ

日次スナップショット:

```text
data/ark-holdings/YYYY-MM-DD/<source-fingerprint>.json
```

各スナップショットは次を保持します。

- ファンドのティッカー
- 観測日（`as_of`）
- 取得日時（`retrieved_at`）
- 公式CSVのURL
- 公式CSVのSHA-256
- 保有銘柄のレコード

保存先は内容のハッシュで識別します。同じ観測日で公式CSVの内容が同じ場合は重複保存せず、改訂された場合は別の識別子で追加します。既存のスナップショットは上書きしません。

## 派生データ

- [`data/ark-views/latest.json`](data/ark-views/latest.json): 最新スナップショットと出典情報
- [`data/ark-views/changes.json`](data/ark-views/changes.json): 前回比の追加・削除・組入比率の変化
- [`data/ark-views/overlap.json`](data/ark-views/overlap.json): 複数ファンドに共通する保有銘柄
- [Parquet + dbt](docs/parquet-dbt.md): 同じ観測原本の最新6ファンドをZSTD圧縮し、dbtのSQLで再現する（`data/ark-views/holdings-latest.parquet`）。取得できない属性を補完しない

再生成:

```bash
uv pip install --group scripts/pyproject.toml:ark
python scripts/build_ark_views.py
```

観測原本から決定論的に再生成します。保有銘柄の重なりは[集計の定義とdbtモデル](docs/parquet-dbt.md#保有銘柄の重なり)を参照してください。文書は `docs/` に集約しています。

## 設定

独自の実行設定とPython依存関係は [`scripts/pyproject.toml`](scripts/pyproject.toml) のみを編集します。ARK公式CSVの対象・JPX監視条件・価格取得開始日を管理します。dbtとGitHub Actionsの必須設定、出典付きデータは別に保持します。

## 自動取得

[`ARK ETF holdings`](https://github.com/KAFKA2306/etf/actions/workflows/ark-holdings-source.yml) は米国取引日の終了後を狙って火曜〜土曜 10:30 UTCに実行します。

処理:

```text
ARK公式CSV
  -> ファンド識別子・観測日の検証
  -> スナップショットの追記保存
  -> 変更・重なりの再生成
  -> 変更ファイルのみコミット
```

同じ公式CSVを再取得しただけならコミットしません。6ファンドの観測日が一致しない場合は保存せず失敗します。

## 検証

上記の依存パッケージをインストールしてから実行します。

```bash
python scripts/collect_ark_holdings.py --output-dir /tmp/ark-holdings
```

PRでは6ファンドの公式CSVを実取得し、派生データを再生成します。

## 取得日付の不一致と完了判定

ARKWの公式CSVは、名称変更後の `ARK_NEXT_GENERATION_TECHNOLOGY_ETF_ARKW_HOLDINGS.csv` を正準取得先にします。旧 `ARK_NEXT_GENERATION_INTERNET_ETF_ARKW_HOLDINGS.csv` は更新停止を確認したため利用しません。

6ファンドの公式CSVが異なる日付を返した場合は、異なる時点の保有銘柄を混ぜずに保存を拒否します。失敗ログにはファンド別の観測日を表示します。公式CSVの更新遅延や出典変更を確認し、第三者の保存データや推測値で穴埋めしません。正常な取得と再実行が確認できるまで新しいスナップショットと公開データは更新されません。

[データ品質の監査結果](data/ark-views/readiness.json)には、保存済みの日次セットの6ファンドの充足、出典、組入比率・識別子の監査、観測日数を記録します。取得・保存・公開の実運用成功は別に確認します。

## 既存ETF比較データ

ARK保有銘柄とは別系統として、既存のETF価格スナップショットとJPX公式上場スナップショットも現在のリポジトリに残っています。

- [`data/prices/current.json`](data/prices/current.json)
- [`api/v1/manifest.json`](api/v1/manifest.json)
- [`api/v1/listings.json`](api/v1/listings.json)

リポジトリの名称変更・責務整理は `KAFKA2306/investor2#110` で扱います。ARK保有銘柄の事実データ生成ではこれらを参照しません。

## 注意

本リポジトリは観測データと再現可能な派生データを提供します。ARKの投資テーマ・将来予測・推奨を保有銘柄の事実として保存しません。

## 運用オントロジー

[プロジェクトのオントロジー](ontology/project.yaml)は、[共通の因果・証拠モデル](https://github.com/KAFKA2306/know/blob/main/ontology/causal-evidence-core.yaml)に基づいて、対象の概念、根拠付きの関係、制約付き操作、成果指標を定義します。この契約は実世界での実行能力を追加せず、リポジトリの正本も置き換えません。
