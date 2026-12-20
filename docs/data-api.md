# データ契約と再生成

## JPX ETF データ API v1

JPXの公式新規上場スナップショットを配布する。期間・件数・取得日時・出典・配布物のSHA-256は [manifest.json](../data/jpx_etf_listings/v1/manifest.json) が正本。

| 配布物 | 内容 |
| --- | --- |
| [listings.json](../data/jpx_etf_listings/v1/listings.json)・[listings.csv](../data/jpx_etf_listings/v1/listings.csv) | 上場日、コード、名称、連動対象指標、管理会社、売買単位、信託報酬、iNAV、アクティブ区分 |
| [facets.json](../data/jpx_etf_listings/v1/facets.json) | 管理会社、上場月、アクティブ区分、iNAVの集計 |

- 出典：[JPX公式一覧](https://www.jpx.co.jp/english/equities/products/etfs/issues/index.html)・[利用条件](https://www.jpx.co.jp/english/terms-of-use/index.html)
- 原本：[公式スナップショット](../data/official/jpx-etf-new-listings-2026.json)。`index_name = null` は公式一覧の「-」を表す。
- 同期：manifestの `distributions.*.sha256` が変化した配布物だけ取得し、SHA-256を照合する。
- 互換性：v1のファイル名・内容・Actions成果物名を維持する。正本のGitパスは `data/jpx_etf_listings/v1/`、Pages配布先は `/api/v1/`。旧Gitパスの固定版は[移行前コミット](https://github.com/KAFKA2306/etf/tree/2883f04c1e3281043fc3e6533d1b0eea8039c26e/api/v1)から取得できる。破壊的なスキーマ変更はv2へ分離する。

```sh
python src/build_jpx_api.py
python src/jpx_listing_brief.py BEFORE.json AFTER.json --out build/jpx-brief
```

### JPX ETF上場情報の差分

銘柄コードと公式上場項目で比較し、出典・取得日時・スナップショットSHA-256付きの `brief.json`・`brief.md` を生成する。監視条件は [実行設定](../src/pyproject.toml) または `--watchlist` のJSON。`values` は完全一致、`contains` は大文字小文字を区別しない部分一致、空の `rules` は全件。必須項目の欠損は失敗とする。

状態は `ADDED`、`CHANGED`、`UNCHANGED`、`REMOVED_FROM_CURRENT_SNAPSHOT`（後のスナップショットに存在しない。上場廃止を意味しない）。UIで差分・出典を開くイベントは `jpx_brief_open`・`jpx_brief_source_open`、必須属性は `schema_version: 1`、`watchlist_id`、`synthetic`。テストは `synthetic: true` とし、実利用から除く。

## ARK保有銘柄・Parquet

- 出典：[ARK公式ETF一覧](https://www.ark-funds.com/our-etfs)・[CSV取得](https://helpcenter.ark-funds.com/where-can-i-download-the-latest-etf-holdings)・[観測日の定義](https://helpcenter.ark-funds.com/can-you-explain-the-date-listed-on-the-ark-etf-holdings-documents)
- 原本：[観測履歴](../data/ark-holdings/) の日付・fingerprint別JSON。6ファンドの観測日を一致させ、同一内容は重複保存せず訂正は追記する。
- 変換：[単一dbtプロジェクト](../src/dbt/)・プロファイル `etf`・一時DuckDB。1回の `dbt build` で派生データを生成する。
- 配布：[最新Parquet](../data/ark-views/holdings-latest.parquet)（ZSTD）・[manifest](../data/ark-views/holdings-latest.manifest.json)。1行は1観測日×1ファンド×1銘柄。最新6ファンドを収録する。

```sh
uv pip install --group src/pyproject.toml:ark
python src/build_ark_views.py
```

| 派生データ | 定義 |
| --- | --- |
| [前回比](../src/dbt/models/marts/ark_holding_changes.sql) | ファンド・銘柄IDの完全外部結合。初回は追加、欠損はゼロにしない。比率変化だけでは売買を特定できない。 |
| [共有銘柄](../src/dbt/models/marts/ark_shared_holdings.sql) | 複数ファンドに共通する銘柄につき1行。 |
| [重なり行列](../src/dbt/models/marts/ark_overlap_matrix.sql) | ファンドの組につき1行。共通銘柄数、対角は保有銘柄数。 |

### 配布と検証

manifestに観測日・原本SHA-256・変換コードSHA-256・出典・件数・Parquet SHA-256を記録する。原本と変換版が同じなら再生成後の置換を省略する。1MB超の生成ファイルはコミットせず、一時DuckDB・ログ・targetも保存しない。ブラウザはCSV/JSONの表示契約を使う。

[CI](../.github/workflows/ci.yml) は原本・派生物のハッシュ・容量を検証し、取得差分があるとき同じワークフローからPagesへ公開する。公開後は [Parquet](https://kafka2306.github.io/etf/data/holdings-latest.parquet) と manifest のHTTP取得・SHA-256照合で確認する。[GITHUB_TOKENの実行仕様](https://docs.github.com/en/actions/concepts/security/github_token)。

```python
import hashlib, json, duckdb
from pathlib import Path
p = Path("data/ark-views/holdings-latest.parquet")
m = json.loads(Path("data/ark-views/holdings-latest.manifest.json").read_text())
assert hashlib.sha256(p.read_bytes()).hexdigest() == m["parquet_sha256"]
print(duckdb.connect().execute("select fund, count(*), sum(weight_pct) from read_parquet(?) group by fund order by fund", [str(p)]).fetchall())
```

参照：[dbt-duckdb](https://github.com/duckdb/dbt-duckdb#reading-and-writing-external-files)・[DuckDB Parquet](https://duckdb.org/docs/stable/data/parquet/overview)・[GitHub容量制約](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits)。

## 日次価格

[取得対象](../data/ticker-universe.json) → [取得実装](../src/fetch.py) → [日次価格](../data/prices/current.json) → [日次市場観測mart](../src/dbt/models/marts/etf_daily_market_observations.sql)。終値に加えてyfinanceの調整済み終値・出来高を取得する。調整済み終値は提供元の調整系列であり、公式の分配金再投資基準価額とは区別する。旧版にない項目はnull。収集は米国東部18時以降の取引日までを対象にし、全要求銘柄の終値が取得できた場合だけ原本を置換する。

martは銘柄・観測日ごとに調整済み1・5・20観測日の収益と20日の日次収益の標本標準偏差、SPYと通貨・開始日・終了日が一致する場合の収益差を出力する。起点日・原本ハッシュ・取得時刻を保持する。取引所の欠損日を補完しない。出来高は流動性の観測材料であり資金流入を示さない。取得時点の履歴であるため、過去の判断時点で利用可能だったデータを証明するものではない。既存の価格更新CIがParquetを生成・配布する。

```sh
uv pip install --group src/pyproject.toml:ark
export ARK_DB=/tmp/etf-market.duckdb
export ETF_PRICE_OUT=/tmp/etf_daily_market_observations.parquet
dbt build --project-dir src/dbt --profiles-dir src/dbt --select +etf_daily_market_observations --vars '{daily_prices_enabled: true}'
```

## 将来価値と生存条件

[シナリオ評価mart](../src/dbt/models/marts/fund_scenario_valuations.sql)は判断日時点の全保有・会社別FCFE・競争優位の残存年数・シナリオ定義から、5年後の円建て資産倍率、割引済み現金回収力、最悪終点損失、損失確率、元本回復に必要な収益率、最大保有比率、実効保有数を計算する。元本全損時の回復率はnull。確率の欠損・合計不一致は期待値と損失確率をnullにし、保有や将来情報が不整合なら該当する評価を拒否する。`discounted_cash_recovery_year_2` は最初の2年間の割引FCFEを初期株価で割り、保有比率で加重した企業の回収力。株主への実際の支払額とは区別する。`net_distribution_only_multiple` は5年後の残余株価をゼロとし、入力された分配金終価を維持する条件での費用控除後資産倍率。2年回収力は1〜2年目の有効なFCFEのみで算出する。5年回収力、分配金終価、終点資産倍率は共通の時点・価格・版の検証を経て、それぞれ必要な指標が揃う場合に限り算出する。終点損失は途中の最大ドローダウンではない。期中評価には独立した価格経路が必要。

入力は[ソース契約](../src/dbt/models/staging/fund_scenarios__sources.yml)の3表に統一する。借入・空売り・オプションを含む実効エクスポージャーを静的現物バスケットとして扱わない。公式指数の入替を反映しない比較は固定バスケットの感度分析とする。既存CIの `python src/verify_fund_scenario_valuations.py` は既知解と入力拒否を検証する。実データのFCFE・確率・保有が揃わない段階では実際の投信評価として公開しない。

入力不足の範囲は、有効な全保有を分母とする `fcfe_2y_covered_weight`、`fcfe_5y_covered_weight`、`distribution_covered_weight`、終点資産倍率の `covered_weight` で別々に確認する。比率は0〜1で、保有・シナリオ定義が不正な場合はnull。`scenario_count` と `valid_probability_count` は確率の欠損件数を示すが、確率合計が1である証明にはならない。

[半導体研究API v2](https://kafka2306.github.io/semiconductor-earnings-model/api/v2/semiconductor-research/index.json)の2026-12-20 06:28 JST生成版（`content_hash` 608e1bf5f61e722c6e6bb81eff6b51c7517d55183072a567e186ce1d341ede42）では、50社×3シナリオ150行のうち2031年の会社全体FCFが120行にあり、シナリオ確率と公式SOX比率は未収録。これは年次・1株・円建てFCFEや投信の実保有ではないため、3表の入力に代用しない。

[現金配分mart](../src/dbt/models/marts/fund_cash_frontier.sql)は同じシナリオ評価を参照し、5年後の損失許容度0〜100%（5ポイント刻み）ごとに、現金の名目倍率1・借入なしのもとで最大投信比率を厳密に計算する。確率が揃えば期待資産額を最大にする投信・現金比率を求め、確率が欠ければ最適比率を出さず最大許容比率と上下の資産倍率を返す。2シナリオが元本を挟む場合は現金を上回るために必要な上振れシナリオの確率も返す。実際の期中資金枯渇・税・NISA残枠は別の観測入力が必要。合成検証結果を公開しない。
