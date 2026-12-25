# 将来価値と資産配分の研究

技術進歩、供給制約、利益の帰属、競争優位の寿命から企業価値を積み上げ、国内公募インデックス投信の5年後の円建て資産額と下落耐性を比較する。ETFの価格・上場・保有銘柄、公式再投資基準価額は観測と検証の基盤とする。

[公開サイト](https://kafka2306.github.io/etf/) · [将来価値の研究手法](AGENTS.md#ai超知能の将来シナリオの準拠資料) · [配分・検証基準](AGENTS.md#ポートフォリオ最適化の準拠基準) · [データ契約・再生成](docs/data-api.md)

## データ

| 対象 | 成果物 |
| --- | --- |
| ARK 6ファンドの保有銘柄 | [最新](data/ark-views/latest.json)・[差分](data/ark-views/changes.json)・[重なり](data/ark-views/overlap.json)・[取得品質](data/ark-views/readiness.json) |
| JPX新規上場ETF | [CSV](data/jpx_etf_listings/v1/listings.csv)・[期間・出典](data/jpx_etf_listings/v1/manifest.json) |
| ETF日次価格 | [価格原本](data/prices/current.json)・[対象銘柄](data/ticker-universe.json)・[日次市場観測mart](src/dbt/models/marts/etf_daily_market_observations.sql) |

## 研究

[Situational Awareness](https://situational-awareness.ai/) を起点に、[半導体研究基盤](https://github.com/KAFKA2306/semiconductor-earnings-model) の企業別の証拠とシナリオを公式指数・投信情報へ接続する。根拠ある確率が揃えば期待資産額を比較し、揃わなければシナリオ感度を比較する。[Palomarの配分最適化](https://portfoliooptimizationbook.com/book/index.html) と単一投信・等配分・固定配分は期間外評価の基準とする。

## 開発・構成

| 場所 | 役割 |
| --- | --- |
| `src/dbt/` | 変換・評価の正本（`staging/`・`marts/`・`tests/`） |
| `src/` | 取得・公開境界スクリプトと依存設定（`pyproject.toml`） |
| `data/ark-holdings/` | ARK保有銘柄の月次JSONL履歴（`YYYY-MM.jsonl`）と最新スナップショット |
| `data/ark-views/` | ARK派生ビューとParquet・マニフェスト |
| `data/jpx_etf_listings/v1/` | JPX新規上場ETFの版付き配布物 |
| `docs/data-api.md` | データ契約・再生成手順 |
| `ontology/project.yaml` | 概念・制約 |

[CI・公開](https://github.com/KAFKA2306/etf/actions/workflows/ci.yml) · [研究Issue #64](https://github.com/KAFKA2306/etf/issues/64) · [整理Issue #67](https://github.com/KAFKA2306/etf/issues/67)
