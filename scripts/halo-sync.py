#!/usr/bin/env python3
"""Halo（沙盒数据库）与 GitHub（src/content/posts 文件）之间的双向文章同步。

- Halo 里发布的文章 → 自动导出为 git 的 .md/.mdx 文件（提交后触发 Actions 重建）
- git 里的文章 → 自动创建/更新到 Halo（草稿状态跟随 frontmatter 的 draft）
- 通过 state 文件记录两侧上次同步时的内容哈希，判断哪一侧发生了变化；两侧都变时以 Halo 为准
- 定时轮询 + HTTP 接口（POST /run 立即同步，GET /status 查看状态）

环境变量（也可写在 /etc/blog/github.env）：
  GH_TOKEN / GH_REPO / GH_BRANCH / GH_DIR / HALO_LOCAL / SYNC_INTERVAL / LISTEN / STATE_FILE
"""
import base64
import datetime
import hashlib
import http.cookiejar
import json
import os
import re
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import markdown as md_lib
import yaml
from bs4 import BeautifulSoup
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding
from markdownify import markdownify

ENV_FILE = '/etc/blog/github.env'
CRED_FILE = '/root/blog-credentials.txt'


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

GH_TOKEN = os.environ.get('GH_TOKEN', '')
GH_REPO = os.environ.get('GH_REPO', 'qwp-look/blog')
GH_BRANCH = os.environ.get('GH_BRANCH', 'main')
GH_DIR = os.environ.get('GH_DIR', 'src/content/posts')
HALO_LOCAL = os.environ.get('HALO_LOCAL', 'http://127.0.0.1:8091').rstrip('/')
HALO_API = os.environ.get('HALO_API', 'https://t-w7ckt2eu.go.altare.global').rstrip('/')
SYNC_INTERVAL = int(os.environ.get('SYNC_INTERVAL', '180'))
LISTEN = os.environ.get('LISTEN', '127.0.0.1:8092')
STATE_FILE = os.environ.get('STATE_FILE', '/var/lib/blog/sync-state.json')
ALLOW_ORIGIN = os.environ.get('ALLOW_ORIGIN', '*')

LOCK = threading.Lock()
LAST_RESULT = {'time': None, 'actions': [], 'errors': [], 'ok': None}

KNOWN_EMBEDS = {'parabola': ('ParabolaPlayground', "import ParabolaPlayground from '../../components/ParabolaPlayground.astro';")}


def log(*args):
    print(time.strftime('%Y-%m-%d %H:%M:%S'), *args, flush=True)


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


# ---------------------------------------------------------------- text helpers

def norm_md(s):
    s = (s or '').replace('\r\n', '\n').replace('\r', '\n')
    lines = [ln.rstrip() for ln in s.split('\n')]
    return '\n'.join(lines).strip()


def canon_doc(title, desc, date, tags, draft, md_text):
    return json.dumps(
        {
            'title': (title or '').strip(),
            'description': norm_md(desc),
            'pubDate': (str(date or '') or '')[:10],
            'tags': sorted({t.strip() for t in (tags or []) if t and t.strip()}),
            'draft': bool(draft),
            'markdown': norm_md(md_text),
        },
        ensure_ascii=False,
        sort_keys=True,
    )


def doc_hash(*args):
    return hashlib.sha256(canon_doc(*args).encode('utf-8')).hexdigest()[:16]


def mdx_to_halo_md(body):
    """git 的 MDX/Markdown 正文 → Halo 编辑器用的 Markdown（去掉 import、组件换成 [[embed:x]]）"""
    out = []
    for line in (body or '').replace('\r\n', '\n').split('\n'):
        if re.match(r'^\s*import\s+.+\s+from\s+[\'"].+[\'"]\s*;?\s*$', line):
            continue
        out.append(line)
    text = '\n'.join(out)
    text = re.sub(r'<ParabolaPlayground\s*/>|<ParabolaPlayground>\s*</ParabolaPlayground>', '[[embed:parabola]]', text)
    return norm_md(text)


def halo_md_to_git(md_text):
    """Halo Markdown → (git 正文, 扩展名)。含 [[embed:x]] 时生成 .mdx 并补 import。"""
    embeds = sorted(set(re.findall(r'\[\[embed:([a-z0-9-]+)\]\]', md_text)))
    if not embeds:
        return norm_md(md_text), '.mdx'
    imports = []
    body = md_text
    for name in embeds:
        if name in KNOWN_EMBEDS:
            comp, imp = KNOWN_EMBEDS[name]
            if imp not in imports:
                imports.append(imp)
            body = re.sub(r'\[\[embed:%s\]\]' % re.escape(name), '<%s />' % comp, body)
    body = norm_md(body)
    return '\n'.join(imports) + '\n\n' + body, '.mdx'


def halo_html_to_md(html):
    soup = BeautifulSoup(html or '', 'html.parser')
    for div in soup.select('.embed-widget'):
        ifr = div.find('iframe')
        src = (ifr.get('src') if ifr else '') or ''
        m = re.search(r'/embed/([a-z0-9-]+)/?', src)
        div.replace_with('[[embed:%s]]' % m.group(1) if m else '')
    for tag in soup.select('style, script'):
        tag.decompose()
    text = markdownify(str(soup), heading_style='ATX')
    text = re.sub(r'\n{3,}', '\n\n', text)
    return norm_md(text)


def md_to_html(md_text):
    return md_lib.markdown(md_text or '', extensions=['fenced_code', 'tables', 'sane_lists'])


FM_RE = re.compile(r'^---\s*\n(.*?)\n---\s*\n?', re.S)


def parse_git_file(text):
    m = FM_RE.match(text or '')
    if not m:
        return {}, text or ''
    data = yaml.safe_load(m.group(1)) or {}
    return data, text[m.end():]


def build_git_file(fm, body):
    y = yaml.safe_dump(fm, allow_unicode=True, sort_keys=False).strip('\n')
    return '---\n%s\n---\n\n%s\n' % (y, norm_md(body))


# ---------------------------------------------------------------- GitHub

def gh(method, path, body=None, raw=False, timeout=30):
    headers = {
        'Authorization': 'Bearer ' + GH_TOKEN,
        'Accept': 'application/vnd.github.raw' if raw else 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'halo-sync/1.0',
    }
    data = None
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request('https://api.github.com' + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


def gh_list_git_posts():
    _, raw = gh('GET', '/repos/%s/contents/%s?ref=%s' % (GH_REPO, GH_DIR, GH_BRANCH))
    items = json.loads(raw)
    posts = {}
    for it in items:
        if it.get('type') != 'file':
            continue
        name = it.get('name', '')
        if name.startswith('_') or not re.search(r'\.(md|mdx)$', name, re.I):
            continue
        _, content = gh('GET', '/repos/%s/contents/%s?ref=%s' % (GH_REPO, it['path'], GH_BRANCH), raw=True)
        text = content.decode('utf-8', 'ignore')
        fm, body = parse_git_file(text)
        slug = re.sub(r'\.(md|mdx)$', '', name, flags=re.I)
        title = str(fm.get('title', slug))
        desc = str(fm.get('description', '') or '')
        date = str(fm.get('pubDate', '') or '')[:10]
        tags = fm.get('tags') or []
        if not isinstance(tags, list):
            tags = [str(tags)]
        tags = [str(t) for t in tags]
        draft = bool(fm.get('draft', False))
        cover = str(fm.get('cover', '') or '')
        halo_md = mdx_to_halo_md(body)
        posts[slug] = {
            'slug': slug,
            'path': it['path'],
            'sha': it['sha'],
            'ext': os.path.splitext(name)[1].lower(),
            'title': title,
            'desc': desc,
            'date': date,
            'tags': tags,
            'draft': draft,
            'cover': cover,
            'body': body,
            'halo_md': halo_md,
            'hash': doc_hash(title, desc, date, tags, draft, halo_md),
        }
    return posts


def gh_put_file(path, content_text, message, sha=None):
    body = {'message': message, 'content': base64.b64encode(content_text.encode('utf-8')).decode(), 'branch': GH_BRANCH}
    if sha:
        body['sha'] = sha
    return gh('PUT', '/repos/%s/contents/%s' % (GH_REPO, path), body)[0]


def gh_delete_file(path, sha, message):
    return gh('DELETE', '/repos/%s/contents/%s' % (GH_REPO, path), {'message': message, 'sha': sha, 'branch': GH_BRANCH})[0]


def gh_dispatch():
    if not GH_TOKEN:
        return False
    try:
        gh('POST', '/repos/%s/dispatches' % GH_REPO, {'event_type': 'halo-updated'})
        return True
    except Exception as e:  # noqa
        log('dispatch failed:', e)
        return False


# ---------------------------------------------------------------- Halo console client

class Halo:
    def __init__(self):
        self.cj = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))
        self.login()

    def _password(self):
        txt = open(CRED_FILE, encoding='utf-8').read()
        block = txt.split('Halo 后台')[-1]
        return re.search(r'password:\s*(\S+)', block).group(1)

    def login(self):
        html = self.op.open(HALO_LOCAL + '/login', timeout=15).read().decode('utf-8', 'ignore')
        csrf = re.search(r'name="_csrf"[^>]*value="([^"]+)"', html).group(1)
        pk = re.search(r'const publicKey = "([^"]+)"', html).group(1)
        pub = serialization.load_der_public_key(base64.b64decode(pk))
        enc = base64.b64encode(pub.encrypt(self._password().encode(), padding.PKCS1v15())).decode()
        data = urllib.parse.urlencode({'_csrf': csrf, 'username': 'admin', 'password': enc}).encode()
        req = urllib.request.Request(HALO_LOCAL + '/login', data=data, headers={'Content-Type': 'application/x-www-form-urlencoded'})
        self.op.open(req, timeout=15).read()
        log('halo login ok')

    def call(self, path, method='GET', payload=None, retry=True):
        headers = {'Accept': 'application/json'}
        for c in self.cj:
            if c.name == 'XSRF-TOKEN':
                headers['X-XSRF-TOKEN'] = urllib.parse.unquote(c.value)
        data = None
        if payload is not None:
            data = json.dumps(payload).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(HALO_LOCAL + path, data=data, method=method, headers=headers)
        try:
            r = self.op.open(req, timeout=60)
            text = r.read().decode('utf-8', 'ignore')
            if r.geturl().endswith('/login') or '/login?' in r.geturl():
                raise PermissionError('redirected to login')
            return r.status, text
        except urllib.error.HTTPError as e:
            body = e.read().decode('utf-8', 'ignore')
            if e.code in (401, 403) and retry:
                self.login()
                return self.call(path, method, payload, retry=False)
            return e.code, body
        except PermissionError:
            if retry:
                self.login()
                return self.call(path, method, payload, retry=False)
            raise

    def list_posts(self):
        items, page = [], 1
        while True:
            c, b = self.call('/apis/api.console.halo.run/v1alpha1/posts?page=%d&size=100' % page)
            if c != 200:
                raise RuntimeError('list posts HTTP %s %s' % (c, b[:200]))
            d = json.loads(b)
            items.extend(d.get('items') or [])
            if not d.get('hasNext'):
                break
            page += 1
        return items

    def head_content(self, name):
        c, b = self.call('/apis/api.console.halo.run/v1alpha1/posts/%s/head-content' % name)
        if c != 200:
            return None
        return json.loads(b)

    def tag_map(self):
        """displayName -> tag metadata.name"""
        c, b = self.call('/apis/api.content.halo.run/v1alpha1/tags?page=1&size=1000')
        res = {}
        if c == 200:
            for t in (json.loads(b).get('items') or []):
                res[t.get('spec', {}).get('displayName')] = t.get('metadata', {}).get('name')
        return res

    def ensure_tag(self, display, tag_map):
        if display in tag_map and tag_map[display]:
            return tag_map[display]
        slug = 'tag-' + hashlib.sha1(display.encode('utf-8')).hexdigest()[:8]
        payload = {
            'apiVersion': 'content.halo.run/v1alpha1', 'kind': 'Tag',
            'metadata': {'name': '', 'generateName': 'tag-'},
            'spec': {'displayName': display, 'slug': slug},
        }
        c, b = self.call('/apis/content.halo.run/v1alpha1/tags', 'POST', payload)
        if c in (200, 201):
            name = json.loads(b)['metadata']['name']
            tag_map[display] = name
            log('created tag', display, '->', name)
            return name
        log('ensure_tag failed', display, c, b[:160])
        return None

    def create_post(self, doc, tag_map):
        title = doc['title']
        raw = doc['halo_md']
        html = md_to_html(raw)
        tag_names = []
        for t in doc['tags']:
            tn = self.ensure_tag(t, tag_map)
            if tn:
                tag_names.append(tn)
        date_iso = (doc['date'] or now_iso()[:10]) + 'T00:00:00Z'
        payload = {
            'post': {
                'apiVersion': 'content.halo.run/v1alpha1', 'kind': 'Post',
                'metadata': {'name': '', 'generateName': 'post-'},
                'spec': {
                    'title': title, 'slug': doc['slug'], 'publish': False, 'publishTime': date_iso,
                    'excerpt': {'autoGenerate': False, 'raw': doc['desc']},
                    'tags': tag_names, 'categories': [], 'cover': doc['cover'] or '', 'allowComment': True,
                    'visible': 'PUBLIC', 'priority': 0, 'pinned': False, 'deleted': False, 'htmlMetas': [], 'template': '',
                },
            },
            'content': {'version': None, 'raw': raw, 'content': html, 'rawType': 'markdown'},
        }
        c, b = self.call('/apis/api.console.halo.run/v1alpha1/posts', 'POST', payload)
        if c not in (200, 201):
            raise RuntimeError('create halo post failed HTTP %s %s' % (c, b[:300]))
        post = json.loads(b)
        name = post['metadata']['name']
        if not doc['draft']:
            c2, b2 = self.call('/apis/api.console.halo.run/v1alpha1/posts/%s/publish' % name, 'PUT')
            if c2 not in (200, 202):
                log('publish failed for', doc['slug'], c2, b2[:200])
        return name

    def update_post(self, halo_post, doc, tag_map):
        name = halo_post['metadata']['name']
        raw = doc['halo_md']
        html = md_to_html(raw)
        tag_names = []
        for t in doc['tags']:
            tn = self.ensure_tag(t, tag_map)
            if tn:
                tag_names.append(tn)
        spec = halo_post.setdefault('spec', {})
        spec['title'] = doc['title']
        spec['slug'] = doc['slug']
        spec['excerpt'] = {'autoGenerate': False, 'raw': doc['desc']}
        spec['tags'] = tag_names
        if doc['cover']:
            spec['cover'] = doc['cover']
        if doc['date'] and (str(spec.get('publishTime') or '')[:10] != doc['date'] or not spec.get('publishTime')):
            spec['publishTime'] = doc['date'] + 'T00:00:00Z'
        payload = {
            'post': halo_post,
            'content': {'version': None, 'raw': raw, 'content': html, 'rawType': 'markdown'},
        }
        c, b = self.call('/apis/api.console.halo.run/v1alpha1/posts/%s' % name, 'PUT', payload)
        if c not in (200, 201):
            raise RuntimeError('update halo post failed HTTP %s %s' % (c, b[:300]))
        if doc['draft']:
            c2, _ = self.call('/apis/api.console.halo.run/v1alpha1/posts/%s/unpublish' % name, 'PUT')
            if c2 not in (200, 202):
                log('unpublish failed', doc['slug'], c2)
        else:
            c2, b2 = self.call('/apis/api.console.halo.run/v1alpha1/posts/%s/publish' % name, 'PUT')
            if c2 not in (200, 202):
                log('publish failed for', doc['slug'], c2, b2[:200])
        return name


# ---------------------------------------------------------------- state

def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    return {'slugs': {}}


def save_state(state):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_FILE)


# ---------------------------------------------------------------- core sync

def halo_fetch_posts(halo):
    tag_map = halo.tag_map()
    posts = {}
    for item in halo.list_posts():
        p = item.get('post') or {}
        labels = (p.get('metadata') or {}).get('labels') or {}
        spec = p.get('spec') or {}
        if labels.get('content.halo.run/deleted') == 'true' or spec.get('deleted'):
            continue
        name = p['metadata']['name']
        slug = str(spec.get('slug') or '').strip() or name
        hc = halo.head_content(name) or {}
        raw = hc.get('raw') or ''
        raw_type = (hc.get('rawType') or '').lower()
        html = hc.get('content') or ''
        md_text = norm_md(raw) if raw_type == 'markdown' else halo_html_to_md(html or raw)
        tags_objs = item.get('tags') or []
        tags = [str((t.get('spec') or {}).get('displayName', '')) for t in tags_objs if isinstance(t, dict)]
        tags = [t for t in tags if t] or [k for k, v in tag_map.items() if v in (spec.get('tags') or [])]
        title = str(spec.get('title', '') or '')
        desc = str(((spec.get('excerpt') or {}).get('raw')) or '')
        date = str(spec.get('publishTime') or p.get('metadata', {}).get('creationTimestamp') or '')[:10]
        draft = not bool(spec.get('publish'))
        cover = str(spec.get('cover') or '')
        h = doc_hash(title, desc, date, tags, draft, md_text)
        posts[slug] = {
            'name': name, 'slug': slug, 'post': p, 'raw': raw, 'rawType': raw_type,
            'md': md_text, 'title': title, 'desc': desc, 'date': date, 'tags': tags,
            'draft': draft, 'cover': cover, 'hash': h,
        }
    return posts, tag_map


def sync_once():
    """执行一轮双向同步，返回结果摘要。"""
    res = {'time': now_iso(), 'actions': [], 'errors': [], 'ok': True}
    state = load_state()
    slugs_state = state.setdefault('slugs', {})
    git_posts = gh_list_git_posts()
    halo = Halo()
    halo_posts, tag_map = halo_fetch_posts(halo)
    git_changed = False

    for slug in sorted(set(git_posts) | set(halo_posts)):
        g = git_posts.get(slug)
        h = halo_posts.get(slug)
        s = slugs_state.get(slug) or {}
        try:
            if g and h:
                if g['hash'] == h['hash']:
                    slugs_state[slug] = {'git_hash': g['hash'], 'halo_hash': h['hash'], 'halo_name': h['name'], 'synced_at': now_iso()}
                    continue
                git_changed_since = (not s) or s.get('git_hash') != g['hash']
                halo_changed_since = (not s) or s.get('halo_hash') != h['hash']
                if git_changed_since and not halo_changed_since:
                    halo.update_post(h['post'], g, tag_map)
                    slugs_state[slug] = {'git_hash': g['hash'], 'halo_hash': g['hash'], 'halo_name': h['name'], 'synced_at': now_iso()}
                    res['actions'].append('git→halo 更新 %s' % slug)
                else:
                    # 仅 Halo 变化，或两侧同时变化/首次冲突：以 Halo 为准
                    changed = _pull_halo_to_git(g, h, slug)
                    git_changed = git_changed or changed
                    note = '（冲突，以 Halo 为准）' if (git_changed_since and halo_changed_since) else ''
                    res['actions'].append('halo→git 更新 %s%s' % (slug, note))
                    slugs_state[slug] = {'git_hash': h['hash'], 'halo_hash': h['hash'], 'halo_name': h['name'], 'synced_at': now_iso()}
            elif g and not h:
                if not s:
                    name = halo.create_post(g, tag_map)
                    slugs_state[slug] = {'git_hash': g['hash'], 'halo_hash': g['hash'], 'halo_name': name, 'synced_at': now_iso()}
                    res['actions'].append('git→halo 新建 %s' % slug)
                else:
                    res['errors'].append('仅在 git 中存在（Halo 里已删除/回收？）：%s，未自动处理' % slug)
            elif h and not g:
                if (not s) or s.get('halo_hash') != h['hash']:
                    _create_git_from_halo(h, slug)
                    git_changed = True
                    res['actions'].append('halo→git 新建 %s' % slug)
                    slugs_state[slug] = {'git_hash': h['hash'], 'halo_hash': h['hash'], 'halo_name': h['name'], 'synced_at': now_iso()}
                else:
                    res['errors'].append('仅在 Halo 中存在（git 里已删除？）：%s，未自动处理' % slug)
        except Exception as e:  # noqa
            res['ok'] = False
            res['errors'].append('%s: %s' % (slug, e))
            log('sync error', slug, traceback.format_exc())

    state['last_sync'] = res['time']
    save_state(state)
    if git_changed:
        res['dispatch'] = gh_dispatch()
    if res['actions'] or res['errors']:
        log('sync result:', json.dumps(res, ensure_ascii=False))
    return res


def _create_git_from_halo(h, slug):
    body, ext = halo_md_to_git(h['md'])
    fm = {
        'title': h['title'],
        'description': h['desc'],
        'pubDate': h['date'],
        'tags': h['tags'],
        'draft': h['draft'],
    }
    if h['cover']:
        fm['cover'] = h['cover']
    text = build_git_file(fm, body)
    path = '%s/%s%s' % (GH_DIR, slug, ext)
    gh_put_file(path, text, 'sync(halo→git): 新建 %s' % slug)


def _pull_halo_to_git(g, h, slug):
    body, ext = halo_md_to_git(h['md'])
    fm = {
        'title': h['title'],
        'description': h['desc'],
        'pubDate': h['date'],
        'tags': h['tags'],
        'draft': h['draft'],
    }
    if h['cover']:
        fm['cover'] = h['cover']
    text = build_git_file(fm, body)
    old_path, old_sha, old_ext = g['path'], g['sha'], g['ext']
    new_path = '%s/%s%s' % (GH_DIR, slug, ext)
    if old_path == new_path:
        gh_put_file(new_path, text, 'sync(halo→git): 更新 %s' % slug, sha=old_sha)
    else:
        gh_put_file(new_path, text, 'sync(halo→git): 更新 %s' % slug)
        gh_delete_file(old_path, old_sha, 'sync(halo→git): 移除旧扩展名 %s' % slug)
    return True


# ---------------------------------------------------------------- HTTP trigger

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # 静默默认访问日志
        pass

    def _send(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Access-Control-Allow-Origin', ALLOW_ORIGIN)
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self._send(204, {})

    def do_GET(self):
        if self.path.startswith('/status'):
            self._send(200, {'running': LOCK.locked(), 'last': LAST_RESULT})
        elif self.path.startswith('/run'):
            self._run()
        else:
            self._send(404, {'error': 'not found'})

    def do_POST(self):
        if self.path.startswith('/run'):
            self._run()
        elif self.path.startswith('/status'):
            self._send(200, {'running': LOCK.locked(), 'last': LAST_RESULT})
        else:
            self._send(404, {'error': 'not found'})

    def _run(self):
        if not LOCK.acquire(blocking=False):
            self._send(409, {'ok': False, 'busy': True, 'last': LAST_RESULT})
            return
        try:
            res = sync_once()
            LAST_RESULT.clear()
            LAST_RESULT.update(res)
            self._send(200, res)
        except Exception as e:  # noqa
            log('run failed', traceback.format_exc())
            self._send(500, {'ok': False, 'error': str(e)})
        finally:
            LOCK.release()


def periodic_loop():
    time.sleep(8)
    while True:
        if LOCK.acquire(blocking=False):
            try:
                res = sync_once()
                LAST_RESULT.clear()
                LAST_RESULT.update(res)
            except Exception:  # noqa
                log('periodic sync failed', traceback.format_exc())
            finally:
                LOCK.release()
        time.sleep(SYNC_INTERVAL)


def main():
    if '--once' in sys.argv:
        print(json.dumps(sync_once(), ensure_ascii=False, indent=1))
        return
    host, port = LISTEN.split(':')
    srv = ThreadingHTTPServer((host, int(port)), Handler)
    threading.Thread(target=periodic_loop, daemon=True).start()
    log('halo-sync listening on %s:%s interval=%ss' % (host, port, SYNC_INTERVAL))
    srv.serve_forever()


if __name__ == '__main__':
    main()
