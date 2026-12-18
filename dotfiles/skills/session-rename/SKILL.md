---
name: session-rename
description: セッション名を規定形式に付け直す。引数に self を渡すと今のセッションだけ、引数なしなら直近 10 件から中身の分からないタイトル（番号だけ・長すぎ・重複）や PR レビューのセッションを探して付け直す
---

セッションのタイトルから中身が分かるように、規定形式にリネームして。

## 対象の決め方

- **引数が `self` のとき**：今のセッションだけを対象にする。`get_session` と `set_session_title` は `session_id: "self"` で今のセッションを指せる（2026-12-18 に確認）。`mcp__ccd_session_mgmt__get_session` で今のタイトルを取り、手順 1 の除外と手順 2 の改名候補の条件は使わず、手順 2 の種類の判定（PR レビューか、issue を扱うか、ふつうの作業か）だけを使って、手順 3 で名前の案を 1〜2 個作る。種類の判定（会話の冒頭が PR URL かどうかなど）と要約は、どちらも Claude 自身の文脈で行う（`search_session_transcripts` は要らない）。ユーザーが自分で付けた名前（下の「名前を付けた人の見分け方」）でも、明示して頼まれたので対象にする。
- **引数がないとき**：直近 10 件から候補を探す（手順 1 から）。

## 名前を付けた人の見分け方

`list_sessions`／`get_session` の `label` の末尾で分かる（2026-12-18 に確認）。

| `label` の末尾 | 付けた人 |
|---|---|
| `(auto-generated title)` | アプリが自動で付けた |
| `(title set by an agent)` | Claude が `set_session_title` で付けた |
| 末尾なし | ユーザーが自分で付けた |

## 手順

1. `mcp__ccd_session_mgmt__list_sessions` を `limit: 10` で呼ぶ。次のセッションは対象外として除く。
   - `label` に末尾がないもの（ユーザーが自分で付けた名前）
   - `cwd` が `~/work/tahy/buddy` 配下のもの（Buddy 側で付けた名前のため）
   - 現在の `title` が `[Rv]` `[db]` `[rn]` `[Is]` のいずれかで始まるもの（改名済み）
   - `Review all` など、rv-all の親セッション

2. 残りのセッションのうち、次のどれかに当たるものを**改名候補**とする。
   - **PR レビュー**：会話の冒頭が PR URL である（`self` のときは Claude 自身の文脈で判定する。それ以外は `search_session_transcripts` を `query: "github.com/"` で引き、`snippet` の先頭付近が PR URL のもの。URL が文中に埋もれているだけのものは PR レビューとみなさない）。検索結果には 1 の 10 件以外のセッションも混ざるため、1 で残ったセッションと突き合わせ、その中のものだけを候補にする
   - **番号だけ**：issue・PR の番号はあるが、何の話か書かれていない（例: `Issue #2669 確認`、`GitHub issue 818 確認`）
   - **長すぎる**：40 文字を超える
   - **重複**：同じタイトルのセッションが、手順 1 で除く前の 10 件の中に複数ある（ユーザーが付けた名前と重なっていても、残った側を候補にする）

3. 候補ごとに新しいタイトルを組み立てる。

   **PR レビュー** — `gh pr view <番号> --repo <owner>/<repo> --json title,author` で PR 情報を取得する。

   - author に `dependabot` を含む場合 — PR タイトル `bump <lib> from <old> to <new> in /<path>` から:
     ```
     [db] <repo>#<番号> <lib> to <new> <path>
     ```
   - author に `renovate` を含む場合 — PR タイトル `Update dependency <lib> to <version>` から:
     ```
     [rn] <repo>#<番号> <lib> to <version> <path>
     ```
     renovate は PR タイトルに path を含まないため、`gh pr diff <番号> --repo <slug> --name-only` の変更ファイル群の共通ディレクトリを path とする。
   - それ以外（人間の PR）:
     ```
     [Rv] <repo>#<番号> <PRタイトルそのまま>
     ```

   **issue を扱うセッション** — リポジトリはセッションの `cwd` で `gh repo view --json nameWithOwner` を実行して特定する（会話中に別リポジトリの URL があればそちらを優先）。`gh issue view <番号> --repo <slug> --json title` で issue タイトルを取得し:
   ```
   [Is] <repo>#<番号> <issueタイトル>
   ```

   **それ以外（ふつうの作業セッション）** — `search_session_transcripts` でそのセッションの会話を引き（`self` のときは Claude 自身の文脈から要約する）、何をしたかを 30 文字程度で要約する。重複タイトルの場合は、互いに区別できる語（対象・作業の段階など）を入れる。
   - 問い合わせ・依頼への対応は「何が起きたか・何をしたか（誰からか）」の形にする（例: `LINE 内ブラウザ表示不可の証明書調査（取引先名様）`）。

4. 改名前に、**候補一覧を表で提示**する（現在のタイトル → 新しいタイトル → 判定理由）。`self` で 1 件だけのときは、現在のタイトルと案を並べるだけでよい。そのうえでユーザーの承認を得る。承認なしに `set_session_title` を呼んではいけない。

5. 承認されたら `mcp__ccd_session_mgmt__set_session_title` で各セッションをリネームし、結果を報告する。

## 注意

- 改名は元に戻しにくい操作なので、必ず 4 の確認を挟む。
- 同じ PR に対する重複セッションが複数あることがある（作業のやり直しなど）。それぞれ独立して改名してよい。
- PR・issue 情報の取得に失敗したセッションはスキップし、その旨を報告する。
