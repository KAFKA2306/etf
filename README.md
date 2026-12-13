# ETFデータ

世界のETFについて、何に投資しているか、価格がどう動いたか、どの商品が新たに上場したかを、出典と観測時点に戻って確かめられるデータ基盤です。

**[ETFの保有銘柄・変化を見る](https://kafka2306.github.io/etf/)**

## 知りたいことから探す

| 知りたいこと | 現在使えるデータ |
| --- | --- |
| ARKのETFは何を保有しているか | [最新の保有銘柄](data/ark-views/latest.json)・[取得品質の監査](data/ark-views/readiness.json) |
| 前回から何が変わったか | [追加・削除・組入比率の差分](data/ark-views/changes.json) |
| 複数のETFで保有銘柄が重複しているか | [重なりの集計](data/ark-views/overlap.json) |
| どのETFが日本で新規上場したか | [上場情報CSV](api/v1/listings.csv)・[対象期間と出典](api/v1/manifest.json) |
| ETFの価格はどう動いたか | [日次の未調整終値](data/prices/current.json) |

## 収集範囲

目標は世界中の全ETF。現行の収集範囲はARKの6ファンド（ARKK、ARKQ、ARKW、ARKG、ARKF、ARKX）、JPXの新規上場スナップショット、[暫定の価格取得銘柄リスト](data/ticker-universe.json)です。全世界の網羅率は未確認です。

価格はyfinanceの未調整終値であり、配当再投資リターンではありません。通貨・取引所などの未確認属性は補完しません。組入比率の変化だけでは売買を特定できません。全市場の比較・配分判断に必要な条件は [データ基盤 #24](https://github.com/KAFKA2306/etf/issues/24) と [比較画面 #5](https://github.com/KAFKA2306/etf/issues/5) に記録しています。

## データを再現する

| データ | 出典・原本 | 再生成・利用方法 |
| --- | --- | --- |
| ARK保有銘柄 | [ARK公式ETF一覧](https://www.ark-funds.com/our-etfs)・[観測原本](data/ark-holdings/) | [Parquet・dbt](docs/parquet-dbt.md) |
| JPX新規上場 | [JPX公式一覧](https://www.jpx.co.jp/english/equities/products/etfs/issues/index.html)・[観測原本](data/official/jpx-etf-new-listings-2026.json) | [API仕様](docs/data-api.md)・[上場差分](docs/jpx-listing-brief.md) |
| 日次価格 | [取得対象](data/ticker-universe.json)・[取得実装](scripts/fetch.py) | [実行設定](scripts/pyproject.toml) |

ARKの[公式CSV取得方法](https://helpcenter.ark-funds.com/where-can-i-download-the-latest-etf-holdings)と[日付の定義](https://helpcenter.ark-funds.com/can-you-explain-the-date-listed-on-the-ark-etf-holdings-documents)に従い、観測日と取得日時を区別します。同一内容は重複保存せず、訂正は追記し、6ファンドの観測日が一致しない場合は保存を拒否します。観測原本とテーマ分類・推定・比較結果を分離します。

保存済みARK原本から比較データを再生成するには、リポジトリのルートで実行します。

```sh
uv pip install --group scripts/pyproject.toml:ark
python scripts/build_ark_views.py
python scripts/build_ark_parquet.py
```

## 開発・運用

- [分析モデル](analytics/)：単一のdbtプロジェクト
- [取得・配布処理と設定](scripts/)：外部データの取得、成果物の生成・配布
- [自動更新と検証](https://github.com/KAFKA2306/etf/actions)：実際の実行結果
- [開発規約](AGENTS.md)・[データの概念と制約](ontology/project.yaml)
