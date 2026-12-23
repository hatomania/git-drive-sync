# git-drive-sync

[English](README.md)

[![CI](https://github.com/hatomania/git-drive-sync/actions/workflows/ci.yml/badge.svg)](https://github.com/hatomania/git-drive-sync/actions/workflows/ci.yml)

GitHub ActionsのCIは公開後に実行されます。公開前のテスト実績は [TEST_REPORT.md](TEST_REPORT.md) を参照してください。

**ローカルGitリポジトリとクラウドAIアシスタントを橋渡しする。**

ソースコードを何度もチャットに貼り付けることなく、AIによるソフトウェア開発支援を受けるための、Gitを考慮した効率的な同期ツールです。

> [!WARNING]
> 同期先のみに存在するファイルや空ディレクトリは削除されます。専用の同期先を使い、事前プレビューを必ず確認してください。Git履歴や未コミットの変更にも機密情報が含まれる場合があります。

## Overview

`git-drive-sync` は、ローカルのGitリポジトリルートから `rclone` の同期先（またはテスト用の安全なローカルディレクトリ）へ一方向ミラー同期を行う、単一ファイルのPython 3.10以上向けCLIツールです。ローカルリポジトリは常に正本であり、本ツールによって変更されません。

- **バージョン**: `0.1.0`
- **ライセンス**: MIT License
- **対応OS**: Linux（CachyOS / Arch Linux と `fish` を主な想定環境とし、シェル固有機能には非依存）
- **Python**: 3.10以上（標準ライブラリのみ）
- **対応リモートバックエンド（v0.1.0）**: Google Drive（`drive`）のみ（および隔離テスト用の安全なローカルディレクトリ）。その他クラウドバックエンドは将来拡張予定
- **動作確認済みバックエンド**: ローカルファイルシステム（自動テスト）、Google Drive（管理者によるCachyOS実機試験）。検証範囲は [TEST_REPORT.md](TEST_REPORT.md) を参照してください。

## Motivation（開発背景と目的）

クラウドAIアシスタントはソフトウェア開発の強力な支援ツールですが、開発者のローカルPC上のファイルを直接参照できるとは限りません。ソースコードを何度もチャットへ貼り付けたり、個別にアップロードしたり、現在の作業状態を説明したりすることには手間がかかり、重要な文脈が伝わらない場合もあります。

Gitホスティングサービスを利用していても、通常の `git push` が共有するのはpushした参照のコミット済み履歴です。ステージング済みの変更、未ステージングの変更、無視対象ではない未追跡ファイル、まだpushしていないローカルコミット・ブランチは共有されません。

git-drive-syncはこの隔たりを解消するために開発されました。ローカルGitリポジトリを安全・迅速・確実にクラウドストレージへ同期し、対応するクラウドAIアシスタントが現在の開発状態を間接的に参照できるようにすることが目的です。Gitの無視規則を尊重しながら、`.git` ディレクトリと同期対象となる作業ツリーを共有します。

開発は使い慣れたローカルのエディター、IDE、Git環境で継続できます。AIの支援が必要になったタイミングで任意に同期し、GitHubやForgejoなどの正式なGitリモートとは独立して運用できます。

## Use cases（想定ユースケース）

同期済みリポジトリへのアクセスと解析に対応しているAIアシスタントに、例えば次のような依頼ができます。

- 「前回のコミットから何が変わったか確認して」
- 「部分ステージングも含め、コミット前にステージング済みの変更をレビューして」
- 「現在のソースコードを確認して、次の実装方針を提案して」
- 「変更内容に適したコミットメッセージを考えて」
- 「この変更はコーディングスタイルガイドに準拠している？」
- 「未コミットの変更に潜在的なバグや回帰がないか確認して」
- 「コンポーネント間の関係を説明し、設計書と実装に矛盾がないか確認して」
- 「変更を適切なコミット単位に分割する案や開発進捗のまとめを提案して」

これらをソースコードを毎回チャットに貼り付けることなく行えるようにするのが狙いです。実際の利用可否はAI側のアクセス権限やリポジトリ解析能力に依存します。参照させたいスタイルガイドや設計書も、AIからアクセスできる場所に用意してください。

## Compared with a normal Git push（通常のGit pushとの比較）

| リポジトリ情報 | 通常のGit push | git-drive-sync |
| --- | --- | --- |
| push済みコミットとその追跡ファイル | ○ | ○（ローカルに存在するもの） |
| 未pushのローカルコミット・ブランチ | × | ○ |
| ステージング済みの変更（Gitインデックス） | × | ○ |
| 未ステージングの変更 | × | ○ |
| 無視対象ではない未追跡ファイル | × | ○ |
| 無視対象の未追跡ファイル | × | × |

クラウド上のコピーは同期時点のローカル開発状態を参照するためのものであり、Gitホスティング、共同編集、世代管理型バックアップの代替ではありません。

## Features

- Git自身に問い合わせることで、`.gitignore`（階層別も含む）、`.git/info/exclude`、グローバルGit除外設定に準拠します。
- 追跡済みファイル（後から `.gitignore` に追記されたものも含む）、未コミット変更、ステージング済み変更、非除外の未追跡ファイル、および `.git` ディレクトリ全体を同期します。
- ハードリンクを使わず、リポジトリ外のアクセス制限付き一時ディレクトリ（`0700`）にスナップショットを作成してから同期します。
- ローカルと同期先の共通チェックサム（`--checksum`）を検証し、同一サイズの改変を見逃すサイズのみ比較へのフォールバックを防止します。共通チェックサムがない場合は同期を拒否します。
- 転送失敗時に不要な削除が進みにくいよう `--delete-after` を使用します。
- 実同期の前に毎回プレビューを実行し、対話環境での明示的な `[y/N]` 承認を必須とします（`--yes` 等の省略オプションはありません）。
- 設定ファイル不要、Python追加ライブラリ不要、独自認証なし。

## Design principles（設計思想）

- **ローカルファースト:** ローカルリポジトリを正本とし、クラウド側の変更は同期元に逆流させません。
- **ユーザー主導:** 任意のタイミングで同期し、事前プレビューと対話承認を必須とします。
- **Gitを考慮:** コミット済みソースコードだけでなく、開発状態を保存します。
- **安全性優先:** 同期元・同期先・チェックサムを検証し、通常動作では同期元に書き込みません。ただし並行変更に対する完全な原子性やロールバックは保証しません。
- **効率性:** 無視対象の未追跡ファイルを除外し、同一内容の転送を省きます。
- **AIサービスからの独立性:** AI APIキーや特定モデルに依存せず、クラウドストレージを参照できるAIと組み合わせます。

## How it works

```mermaid
flowchart TD
    A["ローカルGitリポジトリ<br/>作業ツリーと .git"] --> B["git-drive-sync<br/>スナップショット検証と承認"]
    B -->|"一方向ミラー (rclone)"| C["Google Drive<br/>専用のリポジトリフォルダ"]
    C -->|"許可された読み取りアクセス"| D["クラウドAIアシスタント<br/>レビュー・解析・実装方針"]
```

正式なGitリモートとは独立したワークフローです。クラウド上のコピーからローカルへの逆同期はありません。

1. コマンドライン引数を解析します（`--help` と `--version` はGitや `rclone` が未インストールでも動作します）。
2. `PATH` 上に `git` と `rclone` が存在することを確認します。
3. `SOURCE` を検証します（ロックファイルや非対応構成のない、通常の非Bare Gitリポジトリルートのみ許可）。
4. `DESTINATION` を検証します（`remote:/./` 等の正規化ルート、重複パス、接続文字列、未登録リモート、安全性を確認できない `RCLONE_*` 環境変数、ローカル同期先のシンボリックリンク・ハードリンク・特殊ファイル・inode重複、および `drive` 以外のリモートバックエンドを拒否）。
5. Google Driveの事前作成済み同期先と親フォルダ階層を読み取り専用で確認します。
6. `rclone backend features` でローカル検証可能な共通チェックサム（`md5`・`sha1`・`sha256`・`crc32`）を確認し、`rclone lsjson --recursive --hash` で同期先の重複パス・衝突・個別ハッシュ欠落を実同期前に検出・拒否します。
7. `git ls-files --cached --others --exclude-standard -z` で作業ツリーを収集（親ディレクトリ含む全パス構成要素のシンボリックリンク検証）し、`.git`（必須の空ディレクトリ `.git/objects`・`.git/refs` を含む）を再帰収集します。
8. 非対応構成・特殊ファイル（シンボリックリンク、サブモジュール、worktree、Bareリポジトリ、`alternates`、FIFO、ソケット、デバイス、入れ子リポジトリ）を拒否します。
9. 収集したファイルをリポジトリ外の一時スナップショットへコピーし、コピー前後の整合性を確認します。
10. `rclone sync --dry-run --checksum --delete-after --create-empty-src-dirs` でファイルおよび空ディレクトリの変更予定をプレビューし、エラーや未認識ログがある場合は実同期を中止します。
11. `--dry-run` なら終了し、通常実行時は対話端末で `[y/N]` の承認を求めます。
12. 承認直後に同期先の同一性・安全性を再検証し、`rclone sync --checksum --delete-after --create-empty-src-dirs` を実行後、スナップショットと同期先の全ファイル・ハッシュ一致を検証し、一時スナップショットの削除成功を確認してから完了を報告します。

## Requirements

- Linux
- Python 3.10以上
- `git`
- `rclone`

## Installation

### GitHubからインストール

```bash
git clone --branch v0.1.0 https://github.com/hatomania/git-drive-sync.git
cd git-drive-sync
mkdir -p ~/.local/bin
install -m 755 git-drive-sync ~/.local/bin/
```

### ZIPアーカイブからインストール

`git-drive-sync-v0.1.0-release.zip` を展開した場合、必要に応じて実行権限を付与してから配置してください。

```bash
chmod +x git-drive-sync
mkdir -p ~/.local/bin
install -m 755 git-drive-sync ~/.local/bin/
```

### `~/.local/bin` を `PATH` に追加

`fish` の場合:

```fish
fish_add_path ~/.local/bin
```

`bash` / `zsh` の場合は、起動設定ファイルに `export PATH="$HOME/.local/bin:$PATH"` を追記してください。

### `rclone` のインストール

Arch Linux / CachyOS:

```bash
sudo pacman -S rclone
```

公式インストールガイド: https://rclone.org/install/

## Uninstallation

```bash
rm ~/.local/bin/git-drive-sync
```

## Configuration

`git-drive-sync` は独自の設定ファイルを持ちません。OAuth認証、トークン、リモート設定はすべて `rclone` に委譲します。

### Google Drive を `rclone` で設定する例

1. 対話設定を起動します。
   ```bash
   rclone config
   ```
2. `n`（New remote）を選び、リモート名（例: `gdrive`）と Google Drive（`drive`）を選択し、ブラウザでOAuth認証を完了します。
3. 登録状態と接続を確認します。
   ```bash
   rclone listremotes --long
   rclone lsf gdrive:
   ```
4. 認証期限切れなどで再認証する場合は以下を実行します。
   ```bash
   rclone config reconnect gdrive:
   ```

`git-drive-sync` は `rclone.conf` を直接読み取らず、認証情報らしい語句を含むエラー行を伏せ字化しますが、すべての機密情報の除去を保証するものではありません。

## Quick start（最初の同期）

`rclone` の Google Drive リモートを設定し、機密情報のないテストリポジトリと空の専用フォルダを用意してください。ここではリモート名を `gdrive` とし、同期先の親フォルダも含めて事前作成済みとします。

```fish
git-drive-sync --dry-run ~/tmp/test-repo gdrive:TestGitDriveSync/verify1
git-drive-sync ~/tmp/test-repo gdrive:TestGitDriveSync/verify1
```

2つ目のコマンドはプレビューを確認してから承認します。実運用の前に下記の実機確認手順を実施してください。

## Usage

```text
git-drive-sync [OPTIONS] SOURCE DESTINATION
```

- `SOURCE`: 通常のローカルGitリポジトリのルートパス（絶対パス、相対パス、`.`）。サブディレクトリを指定した場合はルートを自動探索せずエラーになります。
- `DESTINATION`: 設定済み `rclone` リモートと専用サブディレクトリ（例: `gdrive:Projects/MyApp`）、または結合テスト用の安全なローカルディレクトリ。

## Command-line options

| オプション | 説明 |
| --- | --- |
| `-h`, `--help` | ヘルプを表示して終了 |
| `-n`, `--dry-run` | 同期先を変更せずに変更内容をプレビュー |
| `-v`, `--verbose` | 詳細ログを表示 |
| `--version` | バージョン（`git-drive-sync 0.1.0`）を表示して終了 |

安全のため、`--yes` のような承認省略オプションは設けていません。

### 終了コード

| コード | 意味 |
| --- | --- |
| `0` | 正常終了（または `--dry-run` の正常完了） |
| `1` | 実行時エラー、スナップショット不整合、または `rclone` 同期失敗 |
| `2` | コマンドライン引数エラー（`argparse`） |
| `3` | 外部依存不足（`git` または `rclone` 未検出） |
| `4` | 検証エラー（同期元・同期先・リモート・アクセス・チェックサム・非対応ファイル/構成） |
| `130` | ユーザーキャンセル、非対話環境での承認拒否、または中断（`SIGINT`/`SIGTERM`） |

## Examples

```bash
git-drive-sync . gdrive:Development/FoodDeliveryLog
git-drive-sync ~/Projects/MyApp gdrive:Projects/MyApp
git-drive-sync --dry-run . gdrive:Projects/MyApp
git-drive-sync -n -v . gdrive:Projects/MyApp
git-drive-sync --version
```

## Synchronization rules

| 状況 | 動作 |
| --- | --- |
| ローカルでファイル追加 | 同期先へアップロード |
| ローカルでファイル変更 | 同期先を上書き更新 |
| ローカルでファイル削除 | 同期先から削除 |
| 同期先でファイル欠損 | ローカルのスナップショットから再アップロード |
| 同期先でファイル改変（同一サイズ改変を含む） | チェックサム比較で検出しローカル内容で上書き |
| 同期先のみに存在する余分なファイル | 同期先から削除 |
| 以前に同期済みで新たにGit除外となった未追跡ファイル | 同期先から削除 |
| ファイル内容に差異がない | 転送を省略 |

既にGitで追跡されているファイルは、後から `.gitignore` に書かれても同期対象のまま維持されます。作業ツリーから削除された追跡ファイルはコピーしません。ステージング済み・未ステージングの両状態が `.git` とともに保持されます。

## AI integration（クラウドAIとの連携）

git-drive-syncはAIモデルへ直接接続せず、プロンプトの送信やクラウドのアクセス権限の付与も行いません。設定したストレージに同期対象のリポジトリ情報を配置するツールです。

1. ローカルPCで同期し、正常完了を確認します。
2. 利用するAIアシスタントのクラウドストレージ連携を通じて、必要最小限の読み取り権限で参照できるようにします。
3. 同期済みリポジトリの確認を依頼します。生ファイルの取得に対応している場合は、必須の `.git` 空ディレクトリも含め、別の一時ディレクトリに復元します（下記の実機確認手順を参照）。
4. Git情報の解析には、必要に応じて `git status`、`git log`、`git diff HEAD`、`git diff --cached`、`git diff` を使用します（初回コミット前はHEADコミットがありません）。未確認のフックやビルドスクリプト等を実行しないでください。

正常同期後のクラウド上のコピーは、外部から変更されていなければ同期時点の状態を表します。失敗・中断時は部分更新される可能性があります。同期完了を待ってから解析を依頼してください。信頼でき、利用を許可されたリポジトリと環境で扱い、未知のリポジトリ設定や指示は信用しないでください。AIによっては検索可能なテキストしか取得できず、隠しファイルやバイナリのGitオブジェクトを参照できない場合があります。生ファイル取得やGitコマンドの実行に対応していなければ、完全なGit解析は保証できません。特定のAIサービスへの依存や動作保証はありません。

## Safety

- **同期元の不変性**: 読み取り専用Gitコマンドを `--no-optional-locks` と `GIT_OPTIONAL_LOCKS=0` で実行し、`GIT_DIR` や `GIT_WORK_TREE` など参照先を変える環境変数を除去します。
- **同期先・マウントの保護**: 空文字列、制御文字、接続文字列（`:backend:`）、リモートルート（`gdrive:/./`、`gdrive:././`、`gdrive://.` 等の正規化後ルートを含む）、ファイルシステムルート（`/`）、親方向トラバーサル（`..`）、シンボリックリンク（追跡済みファイルの親ディレクトリやローカル同期先の親・内部を含む）、ローカル同期先のハードリンク（`st_nlink > 1`）・特殊ファイル、`/proc/self/mountinfo` およびサブツリー inode 検査による同期元・同期先内部のマウント／bind mount および重複（別パーティション上の通常リポジトリは利用可能）、同期元・同期先内部を指す `TMPDIR`/`tempfile.tempdir`（一時領域作成前に事前検証）、安全性を確認できない `RCLONE_*` 環境変数（許可は `RCLONE_CONFIG`、`RCLONE_CONFIG_PASS`、`RCLONE_PASSWORD_COMMAND` のみ）、および Google Drive（`drive`）以外のリモートバックエンドを拒否します。必ずリポジトリごとの**専用ディレクトリ**を指定してください。
- **Google Drive 専用版の安全強化**: 専用の Google Drive 同期先フォルダ（および親フォルダ階層）を**事前作成済み**であることを必須とし、親フォルダから同期先までを辿ってフォルダ ID を取得・照合しつつ、Google Drive ショートカット（タブ区切り複合 `ID` または `application/vnd.google-apps.shortcut`）、同名・衝突フォルダ、同一参照先 ID の重複、および同期先内のネイティブ Google Docs/Sheets/Slides を検出して拒否します。実行時に `rclone help backend drive` で `--drive-show-all-gdocs` を含む必須可視性フラグへの対応を確認し、`rclone.conf` を直接読取・変更せずに、すべての Google Drive `lsjson`/`sync` 呼び出しに `--drive-use-trash=true`、`--drive-skip-shortcuts=false`、`--drive-skip-dangling-shortcuts=false`、`--drive-skip-gdocs=false`、`--drive-show-all-gdocs=true`、`--drive-trashed-only=false`、`--drive-shared-with-me=false`、`--drive-auth-owner-only=false`、`--drive-starred-only=false`、`--drive-import-formats=`、`--drive-allow-import-name-change=false` を明示指定します。なお `rclone.conf` を読まないため、OAuth スコープに制限のある設定（`drive.file` 等、他経路作成ファイルが非可視になる設定）は自動検出できません。全対象が可視な通常の専用リモート（`drive` スコープ）を使用してください。削除はゴミ箱への移動とし、ゴミ箱の空化・恒久削除・`rclone dedupe` は自動実行しません。
- **読み取り不能ソースの保護**: `.git` 配下の走査エラー（権限不足等）や `git ls-files` の標準エラー警告（終了コード `0` でも）を検知した時点で直ちに中止し、読み取り不能なファイルや Git オブジェクトを削除済みと誤認する事故を防ぎます。
- **転送前マニフェスト検証と事後検証**: プレビュー・転送の前に、Python で独立計算したスナップショットのハッシュと `rclone lsjson` のパス・ハッシュを1対1で照合し、rclone が安全に表現・検証できないファイル名を転送開始前に拒否します。実同期後は同じ確定済みマニフェストを基準に、ファイル・個別ハッシュに加えてディレクトリ集合（必須の `.git` 空ディレクトリを含む）も検証します。
- **プレビュー・承認・承認後の完全インベントリ再照合**: 実同期の前に毎回ファイルおよび空ディレクトリの変更予定を表示し、エラーや未認識ログがあれば中止します。対話端末で `Proceed with synchronization? [y/N]:` の承認を得た直後に、同期先の同一性（Google Drive の親・対象フォルダ ID を含む）と同期先インベントリ（ファイル・ハッシュ・ディレクトリ・ID）を再取得してプレビュー時点と比較し、差異があれば承認を無効化して中止します。ただし、再検証後から外部 `rclone` プロセス実行までの OS レベル完全原子性や悪意ある同一ユーザーからの防御は保証できないため、同時操作は避けてください。
- **部分更新の可能性**: 読み取り確認の成功は書き込み・削除権限を保証しません。同期全体のトランザクション・ロールバックは保証せず、失敗・中断時は同期先が部分更新される可能性があります（次回正常実行で修復を目指します）。
- **スナップショットの整合性**: 実行中はファイル編集やGit操作を行わないでください。全パス構成要素に対して `O_NOFOLLOW | O_NONBLOCK` で開き、開始前・コピー時・完了後で作業ツリーと `.git` 両方のファイル一覧・ロックファイル・デバイス/inode・サイズ・更新時刻を比較しますが、完全なアトミックスナップショットは保証できません。
- **後処理**: 完了メッセージ出力前（および異常・中断時の `finally`）に一時ディレクトリを削除し、削除失敗時は全体成功を表示せず手動削除案内を出して非0終了します。ただし `SIGKILL` やOS障害時の削除は保証できません。

## Security

AIサービスのデータ取り扱い方針や保存・共有設定も事前に確認してください。必要に応じて別の権限管理された非公開リポジトリを準備してください。

- **機密情報の警告**: `.git/config`、Git履歴・オブジェクト、stash、hooks、リモートURL、メールアドレス、過去にコミット・ステージングした秘密情報も `.git` ごと同期先へアップロードされます。`.gitignore` は秘密検出機能ではありません。事前に内容を確認し、非公開の専用同期先を利用してください。
- **コマンド実行の安全性**: 外部コマンドは引数配列で実行し、`shell=True` は使用しません。
- **秘密情報の伏せ字化**: 認証情報らしい語句を含むエラー行は出力前にマスクします。

## Limitations

- 非対応（検出時エラー）: シンボリックリンク、Gitサブモジュール、Git worktree、Bareリポジトリ、外部Gitオブジェクトストア（`alternates`）、入れ子のGitリポジトリ、FIFO、ソケット、デバイスファイル。
- 空ディレクトリの同期は保証されません。
- ファイルの実行権限、所有者、ACL、拡張属性、正確なタイムスタンプはクラウド側で保持できない場合があります。
- 改行（`\n`）を含むファイル名はローカルでは安全に処理されますが、クラウド側で非対応の場合エラーになります。
- Google Drive等の同名重複や大文字・小文字・Unicode正規化の衝突は `rclone lsjson` およびパス検証で検出し、警告だけで続行せず**同期を拒否**します（`rclone dedupe` や自動削除・統合は行いません）。
- 完全なファイルシステムバックアップツールではありません。
- ローカル結合テストの結果は、すべてのクラウドサービスでの復元を保証するものではありません。
- `0.1.0` の対象外: GUI、常駐、定期・自動同期、双方向同期、設定ファイル、機密検出、世代管理、トランザクション/ロールバック、PyPI・Docker配布。

## Troubleshooting

- **`rclone is not installed`**: `sudo pacman -S rclone` または https://rclone.org/install/ からインストールしてください。
- **`rclone remote "..." is not configured`**: `rclone config` でリモートを設定し、`rclone listremotes --long` で確認してください。
- **`Unable to access rclone destination`**: ネットワークや権限を確認するか、`rclone config reconnect <remote>:` で再認証してください。
- **`No common checksum algorithm`**: 同期先がローカルと共通のハッシュアルゴリズムをサポートしていないため、安全のため同期を拒否しています。
- **`Git lock file detected`**: 他のGit操作が終わるのを待つか、残存している `.lock` ファイルを手動で確認してください。
- **`Non-interactive environment detected`**: 実同期には対話端末での承認が必要です。確認のみの場合は `--dry-run` を使ってください。

## Testing

実装時の自動テストとReview 5の独立再試験は、いずれも64件すべて合格しました。管理者によるCachyOS上のGoogle Drive基本同期・復元試験も実施済みです。実施済み・未検証項目の区別は [TEST_REPORT.md](TEST_REPORT.md) を参照してください。

Python標準ライブラリの `unittest` で単体テスト・ローカル結合テストを実行できます。

```bash
python3 -m unittest discover -s tests -v
```

結合テストは隔離された一時ディレクトリ上で実際の `git` と `rclone` を使用し、個人のリポジトリやクラウドリモートには一切アクセスしません。詳細は [TEST_REPORT.md](TEST_REPORT.md) を参照してください。

## 実機確認手順（本番利用前に必須）

自動テスト環境では実 Google ドライブへの接続・同期は実施していませんが、管理者による実機での基本同期・復元試験は実施済みです。本番リポジトリで利用する前に、実機（CachyOS + `fish` 等）で**機密情報を含まない使い捨てのテスト用リポジトリ**と**Google ドライブ UI で事前作成した専用の空フォルダ**（例：`gdrive:TestGitDriveSync/verify1`）を使って以下を検証してください。**本番リポジトリには絶対に触れないでください。**

### 事前確認する前提条件
- **専用空フォルダの事前作成**: Google ドライブの Web UI で同期先フォルダ（例：`TestGitDriveSync/verify1`）をあらかじめ空で作成してください。プレビューから承認まで親・対象フォルダ ID の一致を保証するため、未作成のリモート同期先は拒否されます。
- **`rclone` の対応確認**: `rclone help backend drive | grep drive-show-all-gdocs` で `--drive-show-all-gdocs` が表示されることを確認してください。未対応の古い `rclone` では Google Drive 同期を拒否します。
- **通常の Google Drive 権限設定**: 対象リモートが通常の全可視スコープ（`drive`）で構成されていることを確認してください（`drive.file` 等の限定スコープは他経路作成ファイルが非可視になるため非推奨であり、`rclone.conf` を直接読まない本ツールでは自動検証できません）。

### 検証手順
1. **ドライラン確認**:
   ```fish
   git-drive-sync --dry-run -v ~/tmp/test-repo gdrive:TestGitDriveSync/verify1
   ```
   - **合格条件**: 終了コード `0`、`Remote path & shortcut check [OK]`、`Checksum verification (md5) [OK]` が表示され、予定ファイル数が追跡済み＋未無視未追跡＋`.git` と一致し、Google ドライブ側が空のまま変更されないこと。
2. **承認付き初回実同期**:
   ```fish
   git-drive-sync ~/tmp/test-repo gdrive:TestGitDriveSync/verify1
   ```
   - **合格条件**: 確認プロンプトで `y` を入力後、`Verifying destination... OK`、`Cleaning up... OK`、`Synchronization completed successfully.` が出力され終了コード `0` となること。
3. **追加・編集・削除・同一サイズ改変とゴミ箱移動の確認**:
   - `~/tmp/test-repo` で「未無視ファイル追加」「追跡ファイル編集」「バイト長を変えない同サイズ改変」「ファイル削除」を行い、`git-drive-sync ~/tmp/test-repo gdrive:TestGitDriveSync/verify1` を再実行・承認する。
   - **合格条件**: プレビューで追加・更新（同サイズ改変を含む）・削除が正しく表示され、同期が終了コード `0` で完了し、削除対象ファイルが恒久削除ではなく Google ドライブの**ゴミ箱**へ移動されていること（`--drive-use-trash=true` の確認）。
4. **別ローカルディレクトリへの復元と Git 整合性確認**:
   ```fish
   set restore_dir (mktemp -d)
   if test -n "$restore_dir"; and test -d "$restore_dir"
       rclone copy --create-empty-src-dirs gdrive:TestGitDriveSync/verify1 "$restore_dir"
       and git -C "$restore_dir" fsck --full
       and git -C "$restore_dir" status
   end
   ```
   - **注意**: 毎回新規の一時ディレクトリを使用し、解析終了後は必要に応じて手動で削除してください。
   - **注意**: `.git/objects/info` や `.git/refs/tags` などの空ディレクトリを復元するため、`rclone copy` には `--create-empty-src-dirs` が必須です。
   - **合格条件**: `git fsck --full` と `git status` の両方が終了コード `0` となり、同サイズ改変を含む全ファイル内容が一致し、無視対象の未追跡ファイルが含まれていないこと（追跡済みファイルは含まれます）。
5. **Google Drive 固有の拒否確認（別の安全なテスト用フォルダを使用）**:
   - 別の使い捨てテストフォルダにそれぞれ「Google Drive ショートカット」「同名フォルダ」「ネイティブ Google ドキュメント」を配置し、`--dry-run` を実行する。
   - **合格条件**: いずれも理由付きのエラーで非0終了し、Google ドライブ側を一切変更しないこと。
6. **失敗時の対応**:
   - 本番リポジトリでは実行しないでください。
   - 想定外の削除が発生した場合は Google ドライブの「ゴミ箱」を確認し復元してください。
   - エラー出力（認証情報らしい行はマスクされますが、共有前に内容を確認してください）を確認し、`rclone version`、`rclone help backend drive | grep drive-show-all-gdocs`、`rclone listremotes --long`、`rclone lsjson --max-depth 1 gdrive:TestGitDriveSync` の状態を確認してください。

## Roadmap（今後の予定）

- 単一アーカイブによる同期およびミラー・アーカイブ併用モード（開発中）。
- より多くの実環境での復元・安全性・性能検証。
- 他のクラウドバックエンドへの対応は個別に安全性を検証してから検討します。

v0.1.0は一方向ミラー同期のみを提供します。上記は実装済み機能ではなく、公開時期も未定です。

## Contributing

コーディング方針、テスト手順、コミット規約、バグ報告時の秘密情報への注意点は [CONTRIBUTING.md](CONTRIBUTING.md) を参照してください。

## AI Assistance

本プロジェクトはAIの支援を受けて開発されました。レビュー、検証、公開、保守の責任はプロジェクト管理者が負います。

- **要件定義・基本設計・開発指示書**: OpenAI ChatGPT (GPT-6.2)
- **実装・テスト・ドキュメント作成**: Google Gemini Task（`exact model version unavailable`）
- **独立コードレビュー・検証**: OpenAI ChatGPT（第1〜5回レビュー実施済み）
- **公開用ドキュメント整備**: OpenAI ChatGPT（管理者の指示に基づく）
- **実機確認・公開・保守**: [Takayuki YAMADA (hatomania)](https://github.com/hatomania)

## License

[MIT License](LICENSE) の下で提供されます。

Copyright (c) 2026 Takayuki YAMADA (hatomania)

