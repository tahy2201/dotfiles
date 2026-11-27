#!/usr/bin/env python3
"""レビュー依頼プロンプトを検知し、規定形式のセッションタイトル案とレビュー手順の案内を出す。

UserPromptSubmit hook から呼ばれる。stdin に hook の入力 JSON を受け取り、
レビュー依頼と判定した場合のみ systemMessage を含む JSON を stdout に出す。
レビュー依頼でない場合は何も出力せず終了する（通常のプロンプト処理を妨げない）。

判定条件（いずれか）:
  - GitHub PR の URL を含む
  - 「レビュー」「review」「rv」等のキーワードを含む

タイトル形式:
  dependabot / renovate の PR: [db|rn] <repo>#<番号> <ライブラリ> <バージョン> <path>
  それ以外の PR:               [Rv] <repo>#<番号> <PRタイトル>

レビュー手順の案内（PR URL を含むとき）:
  /rv-all と同じ ~/.claude/rv/ の手順ファイルを「この PR をレビューするなら」の条件付きで案内する。
  依存更新（作者が dependabot / renovate）は deps-review.md、それ以外は pr-review.md。
  自分の PR では案内しない。PR の詳細が取れなかったときは両方を示す。
"""

import json
import os
import re
import subprocess
import sys

# gh 実行のタイムアウト（秒）。hook 全体をブロックするため短めにする
GH_TIMEOUT = 10

PR_URL_RE = re.compile(r"https?://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)")
# 「レビュー」「review」「rv」「レビュワー」など。review は前に、rv は前後に英字が来ないときだけ拾い、
# 「preview」「server」などへの誤爆を抑える（\b はひらがなも単語文字とみなすため「rvして」に一致しない）
KEYWORD_RE = re.compile(
    r"レビュー|レビュワー|(?<![A-Za-z])review|(?<![A-Za-z])rv(?![A-Za-z])", re.IGNORECASE
)

# dependabot: "bump <lib> from <old> to <new> in /<path>"
DEPENDABOT_RE = re.compile(
    r"bump\s+(?P<lib>\S+)\s+from\s+\S+\s+to\s+(?P<version>\S+?)(?:\s+in\s+/(?P<path>\S+))?$",
    re.IGNORECASE,
)
# renovate: "Update dependency <lib> to <version>" / "Update <lib> to <version>"
RENOVATE_RE = re.compile(
    r"Update\s+(?:dependency\s+)?(?P<lib>\S+)\s+(?P<version>to\s+\S+)",
    re.IGNORECASE,
)


def run_gh(args):
    """gh コマンドを実行して stdout を返す。失敗時は None。"""
    try:
        result = subprocess.run(
            ["gh"] + args,
            capture_output=True,
            text=True,
            timeout=GH_TIMEOUT,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def common_dir(paths):
    """変更ファイル群の共通ディレクトリを返す。求まらなければ空文字。"""
    dirs = [os.path.dirname(p) for p in paths if os.path.dirname(p)]
    if not dirs:
        return ""
    parts = [d.split("/") for d in dirs]
    common = []
    for segments in zip(*parts):
        if len(set(segments)) != 1:
            break
        common.append(segments[0])
    return "/".join(common)


def build_title(owner, repo, number):
    """PR の情報から規定形式のタイトルと PR の作者を返す。取得失敗時は (None, None)。"""
    slug = f"{owner}/{repo}"
    raw = run_gh(
        ["pr", "view", str(number), "--repo", slug, "--json", "title,author"]
    )
    if not raw:
        return None, None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None, None

    title = data.get("title", "")
    author = (data.get("author") or {}).get("login", "")
    ref = f"{repo}#{number}"

    if "dependabot" in author:
        m = DEPENDABOT_RE.search(title)
        if m:
            path = m.group("path") or ""
            parts = ["[db]", ref, m.group("lib"), f"to {m.group('version')}", path]
            return " ".join(p for p in parts if p), author

    if "renovate" in author:
        m = RENOVATE_RE.search(title)
        if m:
            # renovate はタイトルに path を含まないため変更ファイルから導出する
            files = run_gh(["pr", "diff", str(number), "--repo", slug, "--name-only"])
            path = common_dir(files.splitlines()) if files else ""
            parts = ["[rn]", ref, m.group("lib"), m.group("version"), path]
            return " ".join(p for p in parts if p), author

    return f"[Rv] {ref} {title}", author


def review_guide(author):
    """/rv-all と同じ手順ファイルを案内する文を返す。自分の PR なら None。

    PR URL はレビュー以外の用事でも貼られるため、「レビューするなら」の条件付きで案内する。
    依存更新かどうかはタイトルではなく作者で決める（grouped 更新などタイトルが正規表現に合わない PR があるため）。
    """
    prefix = "この PR をレビューするなら"
    if author is None:
        return f"{prefix}、依存更新（dependabot／renovate）は ~/.claude/rv/deps-review.md、それ以外は ~/.claude/rv/pr-review.md の手順で行うこと"
    if author == run_gh(["api", "user", "-q", ".login"]):
        return None
    if "dependabot" in author or "renovate" in author:
        return f"{prefix} ~/.claude/rv/deps-review.md の手順で行うこと"
    return f"{prefix} ~/.claude/rv/pr-review.md の手順で行うこと"


def main():
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return
    prompt = payload.get("prompt", "")
    if not prompt:
        return

    url_match = PR_URL_RE.search(prompt)
    has_keyword = bool(KEYWORD_RE.search(prompt))

    # PR URL もレビューキーワードも無ければレビュー依頼ではない
    if not url_match and not has_keyword:
        return

    if url_match:
        owner, repo, number = url_match.groups()
        title, author = build_title(owner, repo, number)
        if title:
            message = f"[rv-detect] タイトル案: {title}"
        else:
            message = f"[rv-detect] PR #{number} を検知（詳細取得に失敗）"
        guide = review_guide(author)
        if guide:
            message += f"\n{guide}"
    else:
        # キーワードのみ。PR が特定できないのでタイトルは組み立てられない
        message = "[rv-detect] レビュー依頼らしきプロンプトを検知（PR URL なし）"

    # systemMessage は Claude Desktop の UI に描画されないため、
    # additionalContext でモデル側に渡して応答に含めさせる。
    # systemMessage も併記しておき、ターミナル版 CLI では直接表示されるようにする。
    json.dump(
        {
            "systemMessage": message,
            "hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": message,
            },
        },
        sys.stdout,
    )


if __name__ == "__main__":
    main()
