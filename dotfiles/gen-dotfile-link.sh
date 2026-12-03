#!/bin/sh
SCRIPT_DIR=$(cd $(dirname $0); pwd)
ln -sf $SCRIPT_DIR/.zshrc ~/.zshrc
ln -sf $SCRIPT_DIR/.vimrc ~/.vimrc
mkdir -p ~/.config/git
ln -sf $SCRIPT_DIR/.gitconfig ~/.config/git/config
ln -sf $SCRIPT_DIR/.gitignore_global ~/.config/git/ignore
ln -sf $SCRIPT_DIR/CLAUDE.md ~/.claude/CLAUDE.md
# ディレクトリへのリンクは -n が必須。付けないと再実行時にリンク先の中へ潜り込む
ln -sfn $SCRIPT_DIR/persona ~/.claude/persona
# rv エージェント・/rv-all・rv-detect フックが共有するレビュー手順
ln -sfn $SCRIPT_DIR/rv ~/.claude/rv
# ~/.claude/skills には他の skill も入るため、フォルダごとではなく skill 単位でリンクする
mkdir -p ~/.claude/skills
for skill in $SCRIPT_DIR/skills/*/; do
  ln -sfn ${skill%/} ~/.claude/skills/$(basename $skill)
done
# skill を消したり改名したりすると古いリンクが残るため、リンク先を失ったリンクを消す
find ~/.claude/skills -maxdepth 1 -type l ! -exec test -e {} \; -delete
# ~/.claude/hooks と agents には他のファイルも入るため、ファイル単位でリンクする
mkdir -p ~/.claude/hooks ~/.claude/agents
ln -sf $SCRIPT_DIR/hooks/rv-gate.sh ~/.claude/hooks/rv-gate.sh
ln -sf $SCRIPT_DIR/hooks/rv-detect.py ~/.claude/hooks/rv-detect.py
ln -sf $SCRIPT_DIR/agents/rv.md ~/.claude/agents/rv.md
