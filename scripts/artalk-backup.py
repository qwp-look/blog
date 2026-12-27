#!/usr/bin/env python3
"""把 Artalk 的评论数据定期导出为 JSON 快照并提交到 GitHub 仓库（data/comments/artalk.json）。

评论的管理与审核仍由 Artalk（沙盒上的 SQLite）负责；本脚本只做「过一段时间同步一次」的备份。
导出时剔除敏感字段（IP、guest token、邮箱、密码等）。

环境变量（或 /etc/blog/github.env）：GH_TOKEN、GH_REPO、GH_BRANCH、ARTALK_DB、BACKUP_INTERVAL
"""
import base64
import hashlib
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request

ENV_FILE = '/etc/blog/github.env'
ARTALK_DB = os.environ.get('ARTALK_DB', '/var/lib/artalk/artalk.db')
GH_REPO = os.environ.get('GH_REPO', 'qwp-look/blog')
GH_BRANCH = os.environ.get('GH_BRANCH', 'main')
GH_PATH = os.environ.get('BACKUP_PATH', 'data/comments/artalk.json')
BACKUP_INTERVAL = int(os.environ.get('BACKUP_INTERVAL', '21600'))  # 默认 6 小时
GH_TOKEN = ''


def load_env_file(path):
    global GH_TOKEN, GH_REPO, GH_BRANCH
    if not os.path.exists(path):
        return
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        k, v = k.strip(), v.strip()
        if k == 'GH_TOKEN':
            GH_TOKEN = v
        elif k == 'GH_REPO':
            GH_REPO = v
        elif k == 'GH_BRANCH':
            GH_BRANCH = v


load_env_file(ENV_FILE)


def log(*a):
    print(time.strftime('%Y-%m-%d %H:%M:%S'), *a, flush=True)


def gh(method, path, body=None, raw=False, timeout=30):
    headers = {
        'Authorization': 'Bearer ' + GH_TOKEN,
        'Accept': 'application/vnd.github.raw' if raw else 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'artalk-backup/1.0',
    }
    data = None
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request('https://api.github.com' + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode('utf-8', 'ignore')


def export_snapshot():
    con = sqlite3.connect('file:%s?mode=ro' % ARTALK_DB, uri=True)
    con.row_factory = sqlite3.Row
    comments = []
    for r in con.execute(
        'SELECT c.id, c.created_at, c.updated_at, c.deleted_at, c.content, c.page_key, c.site_name, c.rid, c.root_id, '
        'c.is_verified, c.is_pending, c.is_collapsed, c.is_pinned, c.vote_up, c.vote_down, c.ua, u.name AS user_name, u.link AS user_link '
        'FROM comments c LEFT JOIN users u ON u.id = c.user_id ORDER BY c.id'
    ):
        comments.append({k: r[k] for k in r.keys()})
    pages = []
    for r in con.execute(
        'SELECT key, title, site_name, pv, vote_up, vote_down, created_at FROM pages ORDER BY id'
    ):
        pages.append({k: r[k] for k in r.keys()})
    con.close()
    return {
        'exported_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'source': 'Artalk (SQLite)',
        'counts': {'comments': len(comments), 'pages': len(pages)},
        'pages': pages,
        'comments': comments,
    }


def backup_once():
    if not GH_TOKEN:
        raise RuntimeError('GH_TOKEN 未配置（/etc/blog/github.env）')
    snap = export_snapshot()
    # 以内容哈希判断是否有变化（忽略 exported_at 时间戳）
    body_for_hash = json.dumps({'pages': snap['pages'], 'comments': snap['comments']}, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(body_for_hash.encode('utf-8')).hexdigest()
    sha = None
    old_text = None
    try:
        _, txt = gh('GET', '/repos/%s/contents/%s?ref=%s' % (GH_REPO, GH_PATH, GH_BRANCH), raw=True)
        old_text = txt
        _, meta = gh('GET', '/repos/%s/contents/%s?ref=%s' % (GH_REPO, GH_PATH, GH_BRANCH))
        sha = json.loads(meta).get('sha')
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    if old_text:
        try:
            old = json.loads(old_text)
            old_hash = hashlib.sha256(
                json.dumps({'pages': old.get('pages', []), 'comments': old.get('comments', [])}, ensure_ascii=False, sort_keys=True).encode('utf-8')
            ).hexdigest()
            if old_hash == digest:
                return {'changed': False, 'comments': snap['counts']['comments']}
        except Exception:
            pass
    content = json.dumps(snap, ensure_ascii=False, indent=1) + '\n'
    payload = {'message': 'backup(artalk): 评论快照（%d 条评论 / %d 个页面）' % (snap['counts']['comments'], snap['counts']['pages']),
               'content': base64.b64encode(content.encode('utf-8')).decode(), 'branch': GH_BRANCH}
    if sha:
        payload['sha'] = sha
    gh('PUT', '/repos/%s/contents/%s' % (GH_REPO, GH_PATH), payload)
    return {'changed': True, 'comments': snap['counts']['comments']}


def main():
    if '--once' in sys.argv:
        print(json.dumps(backup_once(), ensure_ascii=False))
        return
    log('artalk-backup started, interval=%ss db=%s' % (BACKUP_INTERVAL, ARTALK_DB))
    while True:
        try:
            res = backup_once()
            if res.get('changed'):
                log('backup committed: %s' % json.dumps(res, ensure_ascii=False))
        except Exception as e:  # noqa
            log('backup failed:', type(e).__name__, e)
        time.sleep(BACKUP_INTERVAL)


if __name__ == '__main__':
    main()
