# -*- coding: utf-8 -*-
"""创建 GitHub 仓库（若不存在）并推送「HappyWan 提示词工坊」。

凭据来源：git credential fill（复用 Git Credential Manager 已保存的 GitHub 授权），
全程不打印、不落盘 token。

用法：
  python push_github.py                 # 创建(若缺) + 推送
  python push_github.py --private       # 强制建为私有
  python push_github.py --public        # 强制建为公开
  python push_github.py --dry-run       # 只打印将要做什么
"""
from __future__ import annotations

import json
import os
import shutil
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

os.environ.setdefault("PYTHONIOENCODING", "utf-8")

# Windows 上 PATH 里的 git 可能是精简版发行版（如 niugit），
# 它不认 Git Credential Manager 的 "manager" helper。优先用 Git for Windows 官方 git。
_PREFERRED_GIT = [
    r"C:\Program Files\Git\bin\git.exe",
    r"C:\Program Files\Git\cmd\git.exe",
]


def resolve_git() -> str:
    env = os.environ.get("GIT_BIN")
    if env and Path(env).is_file():
        return env
    for cand in _PREFERRED_GIT:
        if Path(cand).is_file():
            return cand
    found = shutil.which("git")
    if found:
        return found
    raise SystemExit("× 找不到 git 可执行文件")


GIT = resolve_git()

SKILL_ROOT = Path(__file__).resolve().parent.parent
REPO_NAME = "happywan-video-prompt"
DESCRIPTION = "HappyWan 提示词工坊：把创作需求/剧本编译为 HappyWan 视频模型可直投的提示词，含机器体检 CLI（lint/config/assets）。"
USER_AGENT = "happywan-video-prompt-installer"


def git(*args, check=True):
    return subprocess.run([GIT, "-C", str(SKILL_ROOT), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def read_credential():
    """从 git credential fill 取 GitHub 凭据，不打印。"""
    proc = subprocess.run(
        [GIT, "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if proc.returncode != 0:
        raise SystemExit("× 未能从 git credential 取得凭据，请先手动 git push 一次完成登录。")
    user = token = None
    for line in proc.stdout.splitlines():
        if line.startswith("username="):
            user = line.split("=", 1)[1]
        elif line.startswith("password="):
            token = line.split("=", 1)[1]
    if not token:
        raise SystemExit("× 凭据里没有可用的 token / password。")
    return user, token


def api(method, path, token, payload=None):
    url = "https://api.github.com" + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", USER_AGENT)
    if data:
        req.add_header("Content-Type", "application/json")
    ctx = ssl.create_default_context()
    # 部分 Windows 环境无法完成证书吊销检查，跳过但不降低校验强度
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    try:
        with urllib.request.urlopen(req, timeout=30, context=ctx) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")
        try:
            return exc.code, json.loads(body)
        except Exception:
            return exc.code, {"message": body[:400]}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    dry = "--dry-run" in argv
    private = True
    if "--public" in argv:
        private = False
    if "--private" in argv:
        private = True

    if not (SKILL_ROOT / ".git").is_dir():
        raise SystemExit(f"× {SKILL_ROOT} 不是 git 仓库")

    user, token = read_credential()
    print(f"[1/4] 已取得 GitHub 凭据（账号 {user}）")

    status, me = api("GET", "/user", token)
    if status != 200:
        raise SystemExit(f"× 凭据无效或无权限（HTTP {status}）：{me.get('message')}")
    owner = me.get("login")
    print(f"[2/4] 认证通过：{owner}")

    status, repo = api("GET", f"/repos/{owner}/{REPO_NAME}", token)
    if status == 200:
        html = repo.get("html_url")
        print(f"[3/4] 仓库已存在：{html}")
    elif status == 404:
        if dry:
            print(f"[3/4] [dry-run] 将创建仓库 {owner}/{REPO_NAME} (private={private})")
            return 0
        status, repo = api("POST", "/user/repos", token, {
            "name": REPO_NAME,
            "description": DESCRIPTION,
            "private": private,
            "has_issues": True,
            "has_wiki": False,
            "auto_init": False,
        })
        if status not in (200, 201):
            raise SystemExit(f"× 创建仓库失败（HTTP {status}）：{repo.get('message')}")
        html = repo.get("html_url")
        print(f"[3/4] 已创建仓库：{html} (private={repo.get('private')})")
    else:
        raise SystemExit(f"× 查询仓库失败（HTTP {status}）：{repo.get('message')}")

    remote_url = f"https://github.com/{owner}/{REPO_NAME}.git"
    git("branch", "-M", "main", check=False)
    existing = git("remote", check=False).stdout.strip()
    if "origin" in existing:
        git("remote", "set-url", "origin", remote_url)
    else:
        git("remote", "add", "origin", remote_url)
    print(f"[4/4] 远端已设为 {remote_url}")

    if dry:
        print("[dry-run] 到此为止，未推送。")
        return 0

    proc = subprocess.run([GIT, "-C", str(SKILL_ROOT), "push", "-u", "origin", "main"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (proc.stdout + proc.stderr).strip()
    print(out[-1500:] if out else "(no output)")
    if proc.returncode != 0:
        print("× 推送失败。若为登录问题，请在弹出的 GitHub 窗口完成授权后重试。")
        return proc.returncode

    print(f"\n√ 推送完成：{html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
