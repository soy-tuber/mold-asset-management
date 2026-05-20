# 金型資産管理システム (Mold Asset Management)

商社向け金型資産管理のStreamlitモックアップ。SQLiteで金型・取引先・点検履歴を一元管理します。

## 機能

- 金型台帳 (取得価額・帳簿価額・耐用年数・保管期限)
- 取引先マスタ
- 点検履歴・ショット数記録
- 保管先移動履歴
- 変更履歴スナップショット

## ローカル実行

```bash
pip install -r requirements.txt
streamlit run app.py
```

DBが無い場合は `python init_db.py` で初期化。

## 公開デモ

Streamlit Community Cloud で公開予定。

## データについて

同梱の `mold.db` は**全てダミーデータ**です。実在の企業・個人とは無関係。
