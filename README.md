# ETF・投資信託のポートフォリオ研究

ETFと国内公募の非上場インデックス投資信託について、保有銘柄・価格・配分を出典と観測時点に戻って比較し、資産配分のリスクとリターンを検証するデータ基盤です。

**[ETFの保有銘柄・変化を見る](https://kafka2306.github.io/etf/)**

ポートフォリオ最適化は Daniel P. Palomar 著 [Portfolio Optimization: Theory and Application](https://portfoliooptimizationbook.com/book/index.html)（2025年）を主教材とし、平均分散法、均等配分との比較、期間外検証、推定誤差の検証を[実装契約](AGENTS.md#ポートフォリオ最適化の原典と実装契約)に従って進めます。投信の公式再投資基準価額による最適化は [#64](https://github.com/KAFKA2306/etf/issues/64)・[#65](https://github.com/KAFKA2306/etf/pull/65) で開発中であり、実データで検証した配分はまだ公開していません。

## ポートフォリオ最適化

[Palomarの教科書（2025年）](https://portfoliooptimizationbook.com/book/index.html)に従い、国内非上場インデックス投信の組み合わせを、同じ条件で単一商品・等配分・最適化手法と比較する設計です。[数理・検証の規約](AGENTS.md#ポートフォリオ最適化の設計原典)と[実装状況・未達条件（#64）](https://github.com/KAFKA2306/etf/issues/64)を参照してください。現時点では実データで検証済みの最適配分は公開していません。

## 知りたいことから探す

| 知りたいこと | 現在使えるデータ |
| --- | --- |
| ARKのETFは何を保有しているか | [最新の保有銘柄](data/ark-views/latest.json)・[取得品質の監査](data/ark-views/readiness.json) |
| 前回から何が変わったか | [追加・削除・組入比率の差分](data/ark-views/changes.json) |
| 複数のETFで保有銘柄が重複しているか | [重なりの集計](data/ark-views/overlap.json) |
| どのETFが日本で新規上場したか | [上場情報CSV](api/v1/listings.csv)・[対象期間と出典](api/v1/manifest.json) |
| ETFの価格はどう動いたか | [日次の未調整終値](data/prices/current.json) |

## ETFを複数持てば分散できるか

本数ではなく、中身の銘柄と組入比率で判断します。2026年12月11日の[重なりの集計](https://github.com/KAFKA2306/etf/blob/914dc42434307cda4e6d1309dcbb723079b09189/data/ark-views/overlap.json)では、銘柄ID `03703U107` をARKの6ファンドすべてが保有しています。

例えば、同じ銘柄を4%と6%保有する2本のETFに半分ずつ配分すると、合成したポートフォリオのその銘柄への配分は5%（0.5 × 4% + 0.5 × 6%）です。本数が増えても、共通銘柄への集中は残ります。銘柄数の重なりと、組入比率で測る集中度は別の指標です。

同じ銘柄のARKKでの組入比率は、12月10日の3.52%から翌日の3.59%へ0.07ポイント上昇しました（[実際の差分](https://github.com/KAFKA2306/etf/blob/914dc42434307cda4e6d1309dcbb723079b09189/data/ark-views/changes.json)）。価格変動でも組入比率は変わるため、この数字だけでは買い増しと判断できません。

別のETFを比較するときも、観測日をそろえ、銘柄IDで照合し、配分比率を掛け合わせてください。欠損はゼロと見なさず、比較できる範囲を確認します。

## 収集範囲

目標は世界中の全ETF。現行の収集範囲はARKの6ファンド（ARKK、ARKQ、ARKW、ARKG、ARKF、ARKX）、JPXの新規上場スナップショット、[暫定の価格取得銘柄リスト](data/ticker-universe.json)です。全世界の網羅率は未確認です。

価格はyfinanceの未調整終値であり、配当再投資リターンではありません。通貨・取引所などの未確認属性は補完しません。組入比率の変化だけでは売買を特定できません。全市場の比較・配分判断に必要な条件は [データ基盤 #24](https://github.com/KAFKA2306/etf/issues/24) と [比較画面 #5](https://github.com/KAFKA2306/etf/issues/5) に記録しています。

## データを再現する

| データ | 出典・原本 | 再生成・利用方法 |
| --- | --- | --- |
| ARK保有銘柄 | [ARK公式ETF一覧](https://www.ark-funds.com/our-etfs)・[観測原本](data/ark-holdings/) | [Parquet・dbt](docs/parquet-dbt.md) |
| JPX新規上場 | [JPX公式一覧](https://www.jpx.co.jp/english/equities/products/etfs/issues/index.html)・[観測原本](data/official/jpx-etf-new-listings-2026.json) | [API仕様](docs/data-api.md)・[上場差分](docs/jpx-listing-brief.md) |
| 日次価格 | [取得対象](data/ticker-universe.json)・[取得実装](src/fetch.py) | [実行設定](src/pyproject.toml) |

ARKの[公式CSV取得方法](https://helpcenter.ark-funds.com/where-can-i-download-the-latest-etf-holdings)と[日付の定義](https://helpcenter.ark-funds.com/can-you-explain-the-date-listed-on-the-ark-etf-holdings-documents)に従い、観測日と取得日時を区別します。同一内容は重複保存せず、訂正は追記し、6ファンドの観測日が一致しない場合は保存を拒否します。観測原本とテーマ分類・推定・比較結果を分離します。

保存済みARK原本から比較データを再生成するには、リポジトリのルートで実行します。

```sh
uv pip install --group src/pyproject.toml:ark
python src/build_ark_views.py
python src/build_ark_parquet.py
```

## 開発・運用

- [ソースコード](src/)：取得・配布処理、画面、実行設定、[単一のdbtプロジェクト](src/dbt/)
- [自動更新と検証](https://github.com/KAFKA2306/etf/actions)：実際の実行結果
- [開発規約](AGENTS.md)・[データの概念と制約](ontology/project.yaml)
