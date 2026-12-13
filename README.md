# ポートフォリオ最適化研究

国内公募インデックス投信の配分を、円建て分配金再投資基準価額と期間外評価で比較する。ETFの価格・上場・保有銘柄の観測を比較の基盤とする。

[公開サイト](https://kafka2306.github.io/etf/) · [研究手法・検証基準](AGENTS.md#ポートフォリオ最適化の準拠基準) · [データ契約・再生成](docs/data-api.md)

## データ

| 対象 | 成果物 |
| --- | --- |
| ARK 6ファンドの保有銘柄 | [最新](data/ark-views/latest.json)・[差分](data/ark-views/changes.json)・[重なり](data/ark-views/overlap.json)・[取得品質](data/ark-views/readiness.json) |
| JPX新規上場ETF | [CSV](data/jpx_etf_listings/v1/listings.csv)・[期間・出典](data/jpx_etf_listings/v1/manifest.json) |
| ETF日次価格 | [未調整終値](data/prices/current.json)・[対象銘柄](data/ticker-universe.json) |

## 研究

[Palomar, Portfolio Optimization: Theory and Application](https://portfoliooptimizationbook.com/book/index.html) に従い、最適化と単一投信・等配分・固定配分を同条件で比較する。推定フロンティアと期間外の実現成績を区別する。

## 開発

[実装](src/) · [dbt](src/dbt/) · [実行設定](src/pyproject.toml) · [CI・公開](https://github.com/KAFKA2306/etf/actions/workflows/ci.yml) · [概念・制約](ontology/project.yaml) · [研究Issue #64](https://github.com/KAFKA2306/etf/issues/64)
