#!/usr/bin/env python3
"""监听 Halo 文章变化，变化时调用 GitHub repository_dispatch 即时触发静态站重建。

环境变量（也可写在 /etc/blog/github.env，每行 KEY=VALUE）：
  GH_TOKEN   GitHub 令牌（需要 repo 权限发起 repository_dispatch）
  GH_REPO    仓库，默认 qwp-look/blog
  HALO_API   Halo 地址，默认 https://t-cgzzm2e6.go.altare.global
  INTERVAL   轮询间隔秒，默认 20
  COOLDOWN   两次触发的最小间隔秒，默认 90
"""
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

ENV_FILE = '/etc/blog/github.env'


def load_env_file(path):
    if not os.path.exists(path):
        return
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            os.environ.setdefault(k.strip(), v.strip())


load_env_file(ENV_FILE)

HALO = os.environ.get('HALO_API', 'https://t-cgzzm2e6.go.altare.global').rstrip('/')
GH_REPO = os.environ.get('GH_REPO', 'qwp-look/blog')
GH_TOKEN = os.environ.get('GH_TOKEN', '')
INTERVAL = int(os.environ.get('INTERVAL', '20'))
COOLDOWN = int(os.environ.get('COOLDOWN', '90'))
STATE = os.environ.get('STATE_FILE', '/var/lib/blog/halo-watch.state')


def log(msg):
    print(time.strftime('%Y-%m-%d %H:%M:%S'), msg, flush=True)


def get_json(url, timeout=15):
    req = urllib.request.Request(url, headers={'accept': 'application/json', 'user-agent': 'halo-watch/1.0'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def fingerprint():
    data = get_json(f'{HALO}/apis/api.content.halo.run/v1alpha1/posts?page=1&size=100')
    items = data.get('items') or []
    sig = []
    for p in items:
        m = p.get('metadata') or {}
        s = p.get('spec') or {}
        st = p.get('status') or {}
        labels = m.get('labels') or {}
        ann = m.get('annotations') or {}
        sig.append([
            m.get('name'),
            s.get('title'),
            s.get('slug'),
            s.get('publishTime'),
            str(s.get('publish')),
            s.get('visible'),
            labels.get('content.halo.run/deleted'),
            ann.get('content.halo.run/last-released-snapshot'),
            st.get('lastModifyTime'),
        ])
    sig.sort(key=lambda x: str(x[0]))
    raw = json.dumps({'total': data.get('total'), 'items': sig}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def dispatch():
    if not GH_TOKEN:
        raise RuntimeError('GH_TOKEN 未配置')
    body = json.dumps({'event_type': 'halo-updated'}).encode()
    req = urllib.request.Request(
        f'https://api.github.com/repos/{GH_REPO}/dispatches',
        data=body,
        method='POST',
        headers={
            'Authorization': f'Bearer {GH_TOKEN}',
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28',
            'Content-Type': 'application/json',
            'User-Agent': 'halo-watch/1.0',
        },
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status  # 204 表示已触发


def main():
    if '--dispatch' in sys.argv:
        print('dispatch ->', dispatch())
        return
    log(f'start: halo={HALO} repo={GH_REPO} interval={INTERVAL}s cooldown={COOLDOWN}s')
    last_dispatch = 0.0
    last_fp = None
    if os.path.exists(STATE):
        with open(STATE, encoding='utf-8') as f:
            saved = json.load(f)
        last_fp = saved.get('fp')
        last_dispatch = float(saved.get('last_dispatch', 0))
    while True:
        try:
            fp = fingerprint()
            if last_fp is None:
                last_fp = fp
                with open(STATE, 'w', encoding='utf-8') as f:
                    json.dump({'fp': fp, 'last_dispatch': last_dispatch}, f)
                log(f'baseline recorded: {fp[:12]}')
            elif fp != last_fp:
                now = time.time()
                if now - last_dispatch < COOLDOWN:
                    log('change detected, waiting for cooldown')
                else:
                    status = dispatch()
                    last_dispatch = now
                    last_fp = fp
                    with open(STATE, 'w', encoding='utf-8') as f:
                        json.dump({'fp': fp, 'last_dispatch': last_dispatch}, f)
                    log(f'change detected -> repository_dispatch HTTP {status}: {fp[:12]}')
        except urllib.error.HTTPError as e:
            log(f'http error: {e.code} {e.reason}')
        except Exception as e:  # 网络错误等，记录后继续轮询
            log(f'error: {type(e).__name__}: {e}')
        time.sleep(INTERVAL)


if __name__ == '__main__':
    main()
