---
name: juicer-dev-cleanup
description: >
  Juicer（~/work/juicer 配下の複数リポジトリ）のローカル開発環境を整理するスキル。不要になったローカルブランチ・worktree・
  Docker のコンテナ／volume／image／build cache を棚卸しし、ユーザーの承認を得てから削除する。
  Juicer で「ブランチを整理したい」「不要な worktree を消したい」「Docker を片付けたい」「ディスクを空けたい」
  といった依頼に対して使用すること。signal の場合は signal リポジトリ（~/work/signal/signal/.claude/skills/）にある signal-dev-cleanup を使う。
---

# juicer-dev-cleanup スキル

`~/work/juicer` 配下のブランチ・worktree・Docker を棚卸しし、**候補を提示 → ユーザーが承認 → 削除** の順で整理する。
削除は取り消せないため、承認前に消さない。

## 前提

- `~/work/juicer` 自体は git リポジトリではない。配下に複数のリポジトリ（`shin.juicer`・`juicer-infrastructure`・`juicer-treasure-workflow`・`kitchen.juicer.cc` など）が並ぶ
- 既定ブランチはリポジトリごとに違う（`main` と `master` が混在）。`git symbolic-ref refs/remotes/origin/HEAD` で判定する
- worktree は次の 3 か所にある
  - `~/work/juicer/<リポジトリ>.worktrees/<ブランチ名の / を _ にしたもの>`（正規の置き場所）
  - `<リポジトリ>/.claude/worktrees/<名前>`（Claude Code のセッション用）
  - `~/work/juicer/<リポジトリ>-818-dev` のような兄弟ディレクトリ（`~/work/juicer/CLAUDE.md` で禁止している置き方。残っていれば必ず報告する）
- `shin.juicer` の compose（`shin.juicer/docker/`）はプロジェクト名が `docker`、コンテナ名が `shin.juicer-server` に固定されていて、worktree ごとには分かれない
- **Docker は Juicer のものだけを扱う**。compose の `working_dir` が `~/work/juicer/` 配下のものが対象で、signal（`main`・`signal-traefik` など）には触れない
- **シェルスクリプトは `bash -c '...'` で実行する**。zsh では `$ids` のような変数が単語に分割されず、`docker rm -f $ids` が空振りする

## 手順

### 1. ブランチの棚卸し

git リポジトリを列挙し、リポジトリごとに調べる（`.worktrees` と兄弟 worktree はリポジトリ本体と重複するので除く。`.git` がファイルのものは worktree）。

```bash
bash -c '
cd ~/work/juicer
for d in */; do
  d=${d%/}
  [ -d "$d/.git" ] || continue
  echo "== $d ($(git -C $d symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null))"
  git -C $d fetch --prune -q
  git -C $d branch --format="%(refname:short)|%(committerdate:short)|%(upstream:track)"
done'
```

既定ブランチ以外のブランチごとに PR の状態を調べる（`gh` は各リポジトリのディレクトリで実行する）。

```bash
gh pr list --state all --head <branch> --json number,state,title,mergedAt
```

- **マージ済み・クローズ済み**の PR のブランチは削除候補にする
- squash マージのことがあるので `git merge-base --is-ancestor` では判断しない。取り込み済みかどうかは PR の状態で判断する
- PR のないブランチは `git log origin/<既定ブランチ>..<branch> --oneline` で固有コミットを確認し、中身が既定ブランチで置き換わっていないか見る
- 現在チェックアウト中のブランチ（リポジトリ本体の HEAD）は消せない。候補なら「既定ブランチへ切り替えてよいか」を確認する

### 2. worktree の確認

```bash
git -C <リポジトリ> worktree list
```

削除候補のブランチの worktree、兄弟ディレクトリの worktree、ブランチが既に無い `.claude/worktrees/` は、**未コミットの変更を必ず確認する**。

```bash
git -C <worktreeのパス> status --short
git -C <worktreeのパス> diff --stat
```

未コミットの変更がある場合は、その内容と既定ブランチの現状を比べた上でユーザーに提示し、変更ごと消してよいかを個別に確認する。
オープンな PR の作業中の worktree が兄弟ディレクトリにある場合は、消さずに「`<リポジトリ>.worktrees/` へ移すか」を提案する（`git worktree move`）。

### 3. Docker の棚卸し

```bash
docker system df
docker ps -a --format '{{.Names}}|{{.Status}}|{{.Label "com.docker.compose.project"}}|{{.Label "com.docker.compose.project.working_dir"}}' | grep '/work/juicer/'
```

compose プロジェクトごとに次を突き合わせて、表にまとめる。

| 見るもの | 削除候補になる条件 |
|---|---|
| `working_dir` が存在するか | 存在しない |
| `working_dir` が worktree の中なら、そのブランチの PR の状態 | マージ済み・クローズ済み |
| コンテナの状態 | 上記に当てはまるのに `Up` のまま（起動しっぱなし）なら特に優先 |

- リポジトリ本体の compose は残す。`shin.juicer` の `docker` プロジェクトは worktree から起動したものも本体と同じものなので、削除候補にせず状態の報告に留める
- compose 以外のコンテナ（ラベルがないもの）や Juicer 以外のものは、中身とサイズを示してユーザーに判断を委ねる

volume・image のサイズは次で確認する。

```bash
docker system df -v
```

### 4. 候補の提示と承認

ブランチ・worktree・Docker の削除候補を、リポジトリごとに「消す候補」「残すもの」「ユーザーに判断してほしいもの」に分けて提示し、承認を得る。
空けられる容量の目安も添える。

### 5. 削除

承認された分だけを消す。

**ブランチ・worktree**

```bash
git -C <リポジトリ> worktree remove <パス>   # 未コミットの変更ごと消す承認があれば --force
git -C <リポジトリ> branch -D <branch> ...   # squash マージ済みは -d では弾かれるため -D
git -C <リポジトリ> worktree prune
```

**compose プロジェクト**（worktree が既に無いと `docker compose down` は使えないため、ラベルで消す）

プロジェクト名 `docker`（`shin.juicer`）はここに渡さず、`docker compose down` もしない。本体と worktree のどちらの `docker/` から起動しても同じプロジェクト・コンテナ・volume になるため、どこから消しても本体の分まで消える。今どの `working_dir` から起動されているかを報告し、止める・消すはユーザーに判断を委ねる。
volume は compose が作ったプロジェクト専用のもの（`com.docker.compose.project` ラベル付き）だけを消す。external volume や他のプロジェクトと共用の volume には触れない。

```bash
bash -c '
for p in <プロジェクト名> ...; do
  [ "$p" = docker ] && { echo "== $p: 本体と共用のため skip"; continue; }
  ids=$(docker ps -aq --filter label=com.docker.compose.project=$p)
  [ -n "$ids" ] || { echo "== $p: 該当なし"; continue; }
  vols=$(docker volume ls -q --filter label=com.docker.compose.project=$p)
  imgs=$(docker inspect -f "{{.Image}}" $ids | sort -u)
  docker rm -f $ids >/dev/null && echo "== $p: コンテナ $(echo $ids | wc -w) 件削除"
  for v in $vols; do docker volume rm $v >/dev/null 2>&1 && echo "  vol $v"; done
  for i in $imgs; do docker image rm $i >/dev/null 2>&1; done
done'
```

**使われていない image と build cache**（次回のビルドで作り直される。signal の image も対象になるので、実行前にその旨を伝えて承認を得る）

```bash
docker image prune -a -f
docker builder prune -f
```

`docker volume prune` は使わない。止まっているコンテナの volume や signal の volume まで未使用扱いで消えるため、volume は上の compose プロジェクト単位でだけ消す。

### 6. 結果の報告

`docker system df` を再実行し、削除前と比べた表（Images／Volumes／Containers／Build Cache）で報告する。
リポジトリごとに消したブランチ・worktree の数と、残したもの・触れなかったものも明記する。
