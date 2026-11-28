# Pet Converter from Codex to Antigravity

[English](README.md) · [GitHub Releasesからダウンロード](https://github.com/880032/pet-converter-from-codex-to-antigravity/releases/latest)

Codex PetsをWlaeg版Antigravity Pet用に変換する、Windows 11 x64向けの無料アプリです。OpenAI、Google、Wlaegの公式製品ではなく、独立したサードパーティー製ツールです。

![公開用のオリジナルPetをプレビューしている英語GUI](docs/screenshot.png)

## 機能と対応形式

- 初回はWindowsの表示言語から英語・日本語を選びます。画面右上の言語欄で切り替えると設定を保存します。
- `%USERPROFILE%\.codex\pets` と `%CODEX_HOME%\pets` から自動検出します。フォルダ・ZIPを選択するかウィンドウにドロップして追加できます。
- アニメーションプレビュー、検索、個別・一括導入、Wlaeg用ZIPの保存、自ツールで導入したPetの削除に対応します。同じ内容はスキップし、IDが重複する場合は別ID保存やバックアップ付き上書きを選べます。
- 入力は `pet.json` とWebP・PNGなどのスプライト画像を含むCodex v1（1536 × 1872、8 × 9）またはv2（1536 × 2288、8 × 11）です。出力は1536 × 2288のRGBA PNGを含むWlaeg v3パックです。v1で不足する視線行はWlaeg側のフォールバックを使います。作者・ライセンス情報を引き継ぎます。

## Windows 11 x64へのインストール

1. [GitHub Releases](https://github.com/880032/pet-converter-from-codex-to-antigravity/releases/latest)からWindows x64用ZIPをダウンロードします。
2. ドキュメントなど、書き込めるフォルダへZIPをすべて展開します。
3. `Pet Converter from Codex to Antigravity.exe` をダブルクリックします。Pythonは同梱しています。デスクトップショートカットを作る場合は、展開先の `install.ps1` をPowerShellで実行します。

Petを表示するPCには[Wlaeg版Antigravity Pet](https://github.com/Wlaeg/antigravity-pet)を導入してください。変換とZIP出力だけならWlaeg本体がないPCでも使えます。起動中のオーバーレイや標準のプラグインフォルダを自動検出します。独自の保存先を使う場合は、**設定** で指定できます。

## 基本操作

1. Petを選び、アニメーションを切り替えてプレビューします。
2. **選択した Pet を導入**、**チェックした Pet を一括導入**、**全 Pet を導入**のいずれかを押します。標準の導入先は `%USERPROFILE%\.antigravity-pet\pets` です。
3. Wlaeg側の設定でPetを選びます。一覧の更新が必要なら **Antigravity Pet を再読み込み** を押します。
4. 別のPCへ持ち運ぶ場合は **Antigravity 用 ZIP を保存** を使い、移行先のWlaeg設定画面からZIPを読み込みます。

## アップデートとアンインストール

新しいリリースのZIPを新規フォルダに展開します。ショートカットを使う場合は、新しいフォルダの `install.ps1` を実行し直します。設定は `%LOCALAPPDATA%\PetConverterFromCodexToAntigravity\settings.json` から引き継がれます。

アンインストールする場合はアプリを閉じ、展開フォルダとデスクトップショートカットを削除します。設定を消す場合は上記の設定フォルダも削除してください。導入したPetをバックアップに移すには、アプリを削除する前に **導入済み Pet を削除** を使います。標準のバックアップ先は `%USERPROFILE%\.antigravity-pet\converter-backups` です。

## ソースからのセットアップとビルド

Windows 11 x64でクローンまたはソースZIPを展開し、ルートでPowerShellを開きます。

```powershell
.\install.ps1
.\build.ps1
```

`install.ps1` は固定バージョンのPython 3.13 x64、仮想環境、Pillowを準備し、デスクトップショートカットを更新します。`build.ps1` は固定バージョンのビルド依存関係を使い、ポータブルZIPとSHA-256ファイルを `dist/` に生成します。既存のTk付きWindows x64版CPython 3.13を使う場合は `-Python` に実行ファイルのパスを指定します。再実行時は構築済み環境を再利用します。Pythonのダウンロード時は配布アーカイブのSHA-256を照合します。

変換・GUIテストを実行するには、セットアップ後に次を実行します。

```powershell
$env:VERIFY_WINDOWS_GUI = '1'
& .\.build\venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

## トラブルシューティング

- **Codex Petsが見つからない**。**設定**で各Petフォルダを含む親フォルダを指定します。1件だけ追加する場合は `pet.json` を含むフォルダかZIPを指定します。
- **Wlaeg本体が見つからない**。**設定**から `AntigravityPet.exe` を選びます。カスタムPetフォルダを手動指定する場合は、Wlaegが実際に読む場所を指定してください。標準は `%USERPROFILE%\.antigravity-pet\pets` です。
- **導入したPetが表示されない**。**処理履歴**を確認し、Wlaegを再読み込みして、その設定画面でPetを選びます。PC間で移行する場合は、出力したZIPをWlaeg側から読み込みます。
- **ショートカットが古い場所を指す**。現在のフォルダで `install.ps1` を実行し直します。展開フォルダの実行ファイルからも起動できます。
- **ZIPの整合性を確認したい**。`Get-FileHash -Algorithm SHA256 <ダウンロードしたZIP>` の結果を公開された `.sha256` ファイルと照合します。

## ライセンスと関連プロジェクト

変換ツールのコードと自作素材はMITです。詳細は [LICENSE](LICENSE) と [第三者ライブラリの表記](THIRD_PARTY_NOTICES.md) を参照してください。

- [Wlaeg版Antigravity Pet](https://github.com/Wlaeg/antigravity-pet)
- [Codex Petsギャラリー](https://codex-pets.net/)
