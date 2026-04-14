# cortis-pointkatsu

マクロミル アンケート自動回答スクリプト（Playwright）

## セットアップ

1. `.env.example` をコピーして `.env` を作成、認証情報を記入
2. `run.bat` をダブルクリックで実行（初回は自動でvenv作成・依存インストール）

## タスクスケジューラ登録

- トリガー: 毎日 08:00
- 操作: `run.bat` を実行
- 条件: ネットワーク接続時のみ

## ファイル構成

| ファイル | 説明 |
|---|---|
| macromill_auto.py | メインスクリプト |
| run.bat | Windows実行用バッチ |
| .env | 認証情報（git管理外） |
| logs/ | 実行ログ |
