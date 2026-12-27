# qwplook 的博客 —— 架构与运维总览（交接 README）

> 更新于 2026-12-27。**新会话先读这一份**，再配合工作区日志 `.workbuddy/memory/2026-12-26.md` 看细节。  
> 一句话：**Cloudflare Pages 上的静态 Astro 前台（唯一线上入口）+ GitHub 仓库（内容源）+ Altare 沙盒上的多后台（Halo 写作、Artalk 评论、GoatCounter 统计、双向同步、评论备份）**，全部通过一条 Altare 隧道域名串联。



---

## 0. 线上入口速查

| 用途                    | 地址                                                                  | 备注                                            |
| --------------------- | ------------------------------------------------------------------- | --------------------------------------------- |
| 博客前台                  | <https://qwplook-blog.pages.dev>                                    | Cloudflare Pages 项目 `qwplook-blog`            |
| Sveltia 后台（Git 型 CMS） | <https://qwplook-blog.pages.dev/admin/>                             | 右下角悬浮按钮：前台 / Halo / Artalk / 统计 / ⟳ 立即同步      |
| Halo 写作后台             | <https://t-w7ckt2eu.go.altare.global/console>                       | 账号 `admin`，密码见沙盒 `/root/blog-credentials.txt` |
| Artalk 评论后台           | <https://t-w7ckt2eu.go.altare.global/artalk/>                       | 同上凭据文件                                        |
| GoatCounter 统计后台      | <https://t-w7ckt2eu.go.altare.global/gc/>                           | 同上凭据文件                                        |
| 同步状态 / 手动同步           | `https://t-w7ckt2eu.go.altare.global/sync/status`、`POST …/sync/run` | halo-sync 的 HTTP 接口                           |
| GitHub 仓库             | <https://github.com/qwp-look/blog>                                  | 公开；Actions 页可看部署记录                            |
| 沙盒 SSH                | `ssh -p 29406 root@us-dal03.altare.global`                          | Altare Sandbox（4 GiB / 1.25 核 / 15 GiB）       |
| 计划中的正式域名              | <https://qwplook.pu.gy>                                             | **还没生效**，见"已知问题"                              |

> ⚠️ **隧道地址不固定**：现在能用的后端前缀是 `https://t-w7ckt2eu.go.altare.global`（旧地址 `t-cgzzm2e6` 已离线）。如果隧道重启后地址变了，按 [§8 隧道换地址清单](#8-隧道地址变更处理清单重要) 改 4 处并推送。

---

## 1. 架构总览

```
                    ┌────────────────────────── 浏览器 ──────────────────────────┐
                    │ 看博客 / Sveltia 写文章 / Halo 写文章 / Artalk 管评论 / 看统计 │
                    └───────┬───────────────────┬──────────────────┬────────────┘
                            │                   │                  │
              ┌─────────────▼─────────────┐     │                  │
              │ Cloudflare Pages (静态)    │     │ 评论/统计 JS 直连  │
              │ qwplook-blog.pages.dev    │◄────┼──────────────────┼──┐
              │ Astro 静态站 + Pagefind   │     │                  │  │
              └─────────────▲─────────────┘     │                  │  │
                            │ Actions 构建部署   │                  │  │
              ┌─────────────┴─────────────┐     │                  │  │
              │ GitHub 仓库 qwp-look/blog │     │                  │  │
              │ src/content/posts/*.mdx   │     │                  │  │
              │ public/images  src/data/* │     │                  │  │
              │ data/comments/artalk.json │     │                  │  │
              │ .github/workflows/deploy  │     │                  │  │
              └──────▲──────────────┬─────┘     │                  │  │
       halo-sync 提交 │              │ push/dispatch/定时触发        │  │
                     │              ▼           │                  │  │
┌────────────────────┴──────────────────────────┴──────────────────┴──▼─────────────┐
│ Altare 沙盒（达拉斯；proot 环境，无 systemd，全部由 supervisord 管理）              │
│ SSH: root@us-dal03.altare.global -p 29406                                         │
│ 一条 Altare 快速隧道 → https://t-w7ckt2eu.go.altare.global                        │
│   /          → Halo 2（写作后台，Java 21 + H2，:8091）                              │
│   /artalk/   → Artalk 评论（SQLite，:23366）                                        │
│   /gc/       → GoatCounter 统计（SQLite，:8090，base-path=/gc）                     │
│   /sync/     → halo-sync HTTP（:8092，/run、/status）                               │
│ nginx 127.0.0.1:8088 负责按路径分发，并在 Halo/Artalk/GoatCounter 的 HTML 里注入悬浮互链 │
│ 常驻进程：artalk · artalk-backup · goatcounter · halo · halo-sync · nginx · tunnel-blog │
└───────────────────────────────────────────────────────────────────────────────────┘
```

### 数据流

1. **写文章（三个入口，最终都落到 GitHub → 自动部署）**
   - **Sveltia**（`/admin/`）：改仓库文件（GitHub API，Token 存浏览器 localStorage）→ commit → Actions 部署 → halo-sync 最多 3 分钟同步到 Halo。
   - **Halo**（`/console`）：发布 → halo-sync（轮询 ≤3 分钟，或点「⟳ 立即同步」）→ 导出 `.mdx` 提交 GitHub → Actions 部署。
   - **本地**：`git push` → Actions 部署 → 同步到 Halo。
2. **评论**：前台文章页 + 留言板 `/guestbook/` → 只走 **Artalk**（`/artalk/api/v2/...`，跨域白名单含 pages.dev / pu.gy / localhost）。Halo 自带评论**未使用**（Halo「评论」页为 0 属正常）。artalk-backup 每 6 小时快照到 `data/comments/artalk.json`。
3. **统计**：GoatCounter `count.js`（`/gc/count.js`，`data-goatcounter=/gc/count`）。
4. **访问**：Pages 出静态页 → 页面加载 Artalk JS（隧道）/ GoatCounter JS（隧道）/ 本地图片。

### 前台渲染（`src/lib/posts.ts`）

- `getAllPosts()` 合并 **git 的 `src/content/posts/*.mdx`** 与 **Halo 已发布公开文章**（公开 API `/apis/api.content.halo.run/v1alpha1/posts`），按 `pubDate` 倒序。
- **同 slug 时以 git 为准，跳过 Halo 副本**（同步完成后两者都有，避免同一篇出现两次）。
- git 的 MDX：构建期 KaTeX（`remark-math`+`rehype-katex`）、可嵌 Astro 组件（如 `<ParabolaPlayground />`）。
- 仅存在于 Halo 的文章：浏览器端 KaTeX auto-render（`$…$`/`$$…$$`/`\(…\)`/`\[…\]`）、`[[embed:parabola]]` → `/embed/parabola/` iframe；Halo HTML 会去掉 `<style>/<script>` 并把 `/upload/` 补成隧道绝对地址。
- 线上构建 `STRICT_HALO=1`：拉不到 Halo 就让构建失败、保留上次成功部署；本地构建失败则退回只用 git 文章。

---

## 2. 仓库结构（`blog/`）

```
astro.config.mjs            Astro 配置（site=https://qwplook.pu.gy、MDX、unified 里挂 remark-math/rehype-katex）
wrangler.jsonc              CF 配置（assets=./dist；历史遗留，Pages 用 API 部署不依赖它）
.pages.yml                  Pages CMS（可选托管后台）配置
.env.production             构建期公开变量（已入库，非机密）：PUBLIC_ARTALK_SERVER / PUBLIC_GOATCOUNTER_URL / HALO_API
.env                        本地开发用（gitignore）
.github/workflows/deploy-pages.yml   自动部署流水线
public/
  admin/index.html          Sveltia 后台外壳（加载 ./sveltia-cms.js；右下角 5 个悬浮按钮 + 同步脚本）
  admin/config.yml          Sveltia 集合：posts(文章 .mdx)、settings→appearance(site.json)、settings→friends(friends.json)
  admin/sveltia-cms.js      本地化的 Sveltia CMS 单文件（3.1 MB，不依赖 CDN）
  images/                   CMS 上传图片（/images/xxx.jpg；相册页自动收录）
  images/bg/                默认背景占位图（home/articles/post/photos/about.jpg）
scripts/
  halo-sync.py              双向同步服务（沙盒 /opt/blog-scripts/halo-sync.py 为运行副本）
  artalk-backup.py          评论快照备份（沙盒 /opt/blog-scripts/artalk-backup.py）
  make-placeholders.mjs     生成示例照片
src/
  consts.ts                 SITE_TITLE/SITE_DESCRIPTION + BACKGROUNDS（转发 src/data/site.json）
  content.config.ts         posts 集合 schema：title/description/pubDate/tags/draft/cover
  content/posts/*.mdx       文章（统一 .mdx；slug = 文件名）
  data/site.json            背景图配置（后台「站点设置→外观与背景图」）
  data/friends.json         友链 {friends:[{name,url,desc,avatar}]}（后台「站点设置→友情链接」）
  lib/posts.ts              统一文章层（git + Halo）
  components/               ParabolaPlayground.astro / PageBanner.astro / PostCard.astro / Comments.astro
  layouts/BaseLayout.astro  导航（首页/文章/相册/友链/留言板/关于/搜索）、主题切换、GoatCounter 脚本
  pages/
    index.astro             首页（最近 5 篇 + PageBanner lg）
    posts/[...page].astro   归档分页（每页 8 篇，第 2 页起 /posts/2/）
    posts/[slug].astro      文章页（git 渲染或 Halo HTML；KaTeX auto-render；iframe 高度同步；评论）
    tags/index.astro        /tags/ 标签云
    tags/[tag].astro        /tags/<encodeURIComponent(标签)>/
    photos.astro            相册（src/assets/photos 优化图 + public/images 原图）
    links.astro             友链卡片
    guestbook.astro         留言板（Artalk，pageKey=/guestbook/）
    about.astro             关于
    search.astro            Pagefind UI（/pagefind/* 由构建产物提供）
    embed/parabola.astro    交互组件独立页（iframe 用，data-pagefind-ignore，postMessage 上报高度）
    rss.xml.js              RSS
  assets/photos/            示例图（构建时自动转 WebP 多尺寸）
  styles/global.css         主题变量、卡片、标签 chip、分页、友链、搜索、iframe、评论样式
data/comments/artalk.json   Artalk 评论快照（artalk-backup 自动提交）
```

---

## 3. 本地开发

需要 Node.js 22（本机 v22）。

```bash
cd blog
npm install
npm run dev       # 本地开发 http://localhost:4321 （注意：没有 /pagefind 搜索索引、/admin 可用）
npm run build     # astro build && pagefind --site dist   ← 含 Pagefind 索引
npm run preview   # 预览 dist/
```

- `.env`（gitignore）本地已有，内容与 `.env.production` 相同；不配也能构建（拉不到 Halo 就只用 git 文章、评论区/统计脚本不注入）。
- `.env.production` 里三个变量都是构建期内联进产物的**公开地址**（非机密）。

---

## 4. 写作指南

### 4.1 git / Sveltia 文章（`src/content/posts/<slug>.mdx`）

```mdx
---
title: 文章标题
description: 一句话摘要
pubDate: 2026-12-27
tags: [随笔, 示例]
draft: false
cover: /images/xxx.jpg      # 可选，覆盖默认封面
---

import ParabolaPlayground from '../../components/ParabolaPlayground.astro';

正文，支持 $行内公式$ 与 $$块级公式$$ …

<ParabolaPlayground />
```

- 扩展名统一 `.mdx`（Sveltia 集合 `extension: mdx` 只列 `.mdx`）；`draft: true` 不进入构建与 RSS。
- 图片：后台上传 → `public/images/`，正文 `![说明](/images/xxx.jpg)`（同时出现在相册）；或放 `src/assets/photos/` 用相对路径（自动优化）。
- Sveltia 后台登录：`/admin/` → Sign In with Token → GitHub Fine-grained PAT（仓库 `qwp-look/blog`，`Contents: Read and write`）。

### 4.2 Halo 文章（`/console` → 文章 → 新建）

- 支持 Markdown；公式写 `$…$`（页面端 KaTeX auto-render 渲染，`$` 两侧建议留空格）；交互组件**单独一行**写 `[[embed:parabola]]`。
- 发布后由 halo-sync 导出成 `.mdx` 并上线；Halo 里的草稿对应 `draft: true`。
- 注意：Halo 附件图片走隧道地址，沙盒离线会挂；重要图建议放 `public/images`。

### 4.3 新增交互组件（`/embed/<name>/`）

在 `src/pages/embed/` 建页面（参考 `parabola.astro`，`<body data-pagefind-ignore>` + postMessage 上报高度），  
然后在 `scripts/halo-sync.py` 的 `KNOWN_EMBEDS` 注册映射（token → 组件名 + import 语句），Halo 正文即可用 `[[embed:<name>]]`。

---

## 5. 后台之间 & 使用要点

- **Sveltia `/admin/`**：右下角悬浮（`public/admin/index.html`）：博客前台 ↗ / Halo 后台 ↗ / Artalk 评论 ↗ / GoatCounter 统计 ↗ / ⟳ 立即同步（POST `…/sync/run`，弹窗报告动作）。
- **Halo / Artalk / GoatCounter**：第三方前端不能改源码，由沙盒 nginx `sub_filter` 在 `</body>` 前注入悬浮链接（见 §7 nginx 配置）；注入需要 `proxy_set_header Accept-Encoding ""`。
- **评论归属**：Artalk；**统计**：GoatCounter；二者都在沙盒上、经隧道访问。

---

## 6. 同步与备份（沙盒常驻服务）


### 6.1 `halo-sync`（双向同步）

- 脚本 `scripts/halo-sync.py`（沙盒 `/opt/blog-scripts/halo-sync.py`），supervisord 程序 `halo-sync`，环境 `HALO_LOCAL=http://127.0.0.1:8091`、`HALO_API=https://t-w7ckt2eu.go.altare.global`、`SYNC_INTERVAL=180`、`LISTEN=127.0.0.1:8092`。
- 轮询：每 180s；手动：`POST https://t-w7ckt2eu.go.altare.global/sync/run`（或后台按钮）；状态：`GET …/sync/status`；日志 `/var/log/blog/halo-sync.out.log`。
- 状态：`/var/lib/blog/sync-state.json`（slug → git_hash/halo_hash/halo_name）。哈希 = 规范化文档（title/description/date/tags/draft/markdown）的 SHA-256 前 16 位。
- **规则**：按 slug 配对；只有一侧变化 → 推到另一侧；两侧都变/首次不同 → **以 Halo 为准**并标注冲突；**删除不自动同步**（只在结果里提示）；任何 git 改动 → `repository_dispatch(halo-updated)` 触发重建。
- **git→Halo**：去掉 `import` 行；`<ParabolaPlayground />` → `[[embed:parabola]]`；python-markdown 渲染 HTML 一并提交（Halo `PostRequest {post, content{raw,content,rawType:markdown}}`）；标签按显示名匹配，缺失自动创建（`POST /apis/content.halo.run/v1alpha1/tags`）；`draft:false` 自动 publish，`true` 则 unpublish/保持草稿。
- **Halo→git**：`rawType=markdown` 直接用 `raw`；`rawType=HTML`（如默认 Hello Halo）用 markdownify 转 Markdown；含 `[[embed:x]]` → 生成 `.mdx` 加 import + 组件；固定导出 `.mdx`。
- Halo 控制台鉴权：用管理员账号密码自动登录（GET `/login` 取 `_csrf` 与 JSEncrypt 公钥 → RSA PKCS#1 v1.5 加密密码 → POST `/login` 拿会话 cookie，带 `X-XSRF-TOKEN`）。
- **Halo 相关 API**（console）：`GET /apis/api.console.halo.run/v1alpha1/posts?page=…`、`GET …/posts/{name}/head-content`（raw/content/rawType/snapshotName）、`PUT …/posts/{name}`、`PUT …/posts/{name}/publish`、`PUT …/publish`、`PUT …/unpublish`、`PUT …/recycle`。公开：`/apis/api.content.halo.run/v1alpha1/posts`（列表 + `/{name}` 带 content/tags）。

### 6.2 `artalk-backup`（评论快照）

- 脚本 `scripts/artalk-backup.py`（沙盒 `/opt/blog-scripts/artalk-backup.py`），supervisord 程序 `artalk-backup`，默认每 6 小时（`BACKUP_INTERVAL=21600`）执行一次，启动后立即跑一次。
- 导出 `data/comments/artalk.json`（comments + pages，剔除 IP / 邮箱 / guest_token_hash 等），与 GitHub 上已有文件做内容哈希比对，未变不提交；手动：`python3 /opt/blog-scripts/artalk-backup.py --once`。

---

## 7. 沙盒运维手册

### 7.1 基本

- 登录：`ssh -p 29406 root@us-dal03.altare.global`（本机已配好 key）。
- **无 systemd**：沙盒重启后需手动 `supervisord -c /etc/supervisor/supervisord.conf` 拉起全部服务；之后用 `supervisorctl -c /etc/supervisor/supervisord.conf status` 查看。
- 配置：`/etc/supervisor/conf.d/blog.conf`（程序：artalk、artalk-backup、goatcounter、halo、halo-sync、nginx、tunnel-blog；改后 `supervisorctl reread && update`）。
- 资源：实测常驻内存 ~1.1 GB / 4 GB；沙盒内 `free/df` 显示宿主机数值，真实限额看 `/sys/fs/cgroup/memory.max`（4 GiB）与 `cpu.max`（1.25 核）。

### 7.2 端口与路由

| 组件          | 监听              | 版本/文件                                                                                                                              |
| ----------- | --------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| nginx       | 127.0.0.1:8088  | `/etc/nginx/conf.d/blog.conf`（备份 `/opt/blog-scripts/nginx-blog.conf.bak`）                                                          |
| Halo        | 127.0.0.1:8091  | v2.28.1，`/opt/halo/halo.jar`，数据 `/opt/halo/work`（H2），JVM `-Xms256m -Xmx1g`，external-url=隧道根                                        |
| Artalk      | 127.0.0.1:23366 | v2.11.0，`/opt/artalk/artalk`，配置 `/opt/artalk/artalk.yml`，DB `/var/lib/artalk/artalk.db`                                            |
| GoatCounter | 127.0.0.1:8090  | v2.7.0，`/opt/goatcounter/goatcounter`，`-base-path /gc`，DB `/var/lib/goatcounter/db.sqlite3`，站点 vhost=`t-w7ckt2eu.go.altare.global` |
| halo-sync   | 127.0.0.1:8092  | `/opt/blog-scripts/halo-sync.py`                                                                                                   |
| Altare 隧道   | 出站              | `altr tunnel 8088 -q`（`/usr/local/bin/altr`，登录会话 90 天；`altr whoami` 可查）                                                            |

nginx 路由（`/etc/nginx/conf.d/blog.conf`）：`/sync/`→8092（strip）；`/gc/`→8090（不 strip，GoatCounter 自己带 base-path）；`/artalk/`→23366（strip）；`/`→8091（Halo）。三个后台 location 都设了 `proxy_set_header Accept-Encoding ""` + `sub_filter '</body>' '<悬浮链接 HTML></body>'`。

### 7.3 凭据与密钥（沙盒）

| 路径                           | 内容                                                                                                                 |
| ---------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| `/root/blog-credentials.txt` | Artalk / GoatCounter / Halo 三组管理员凭据（`admin` + 随机密码）                                                                |
| `/etc/blog/github.env`       | `GH_TOKEN=…`（来自你本机 `gh auth token` 的 OAuth 令牌，repo 权限；用于 halo-sync / artalk-backup 写 GitHub 与 repository_dispatch） |
| `/etc/blog/goatcounter.env`  | GoatCounter 的初始密码                                                                                                  |
| `/opt/halo/work/`            | Halo 全部数据（H2 库、快照、附件）；重要变更前建议控制台拍快照或备份此目录                                                                          |

本机工作区 `secrets/`：`cf_token.txt`（Cloudflare API Token `qwplook-blog-pages-deploy`，仅 `Cloudflare Pages: Edit`、仅本账户，2027-12-27 到期）、`gh_token.txt`、`github.env`、`pugy_account.txt` / `pugy_cookies.txt`（PU Names）。**不要提交、不要外传**。

### 7.4 宝塔式"常用命令"

```bash
SC="supervisorctl -c /etc/supervisor/supervisord.conf"
$SC status                         # 查看 7 个程序
$SC restart nginx                  # 改完 nginx 后：nginx -t && nginx -s reload
$SC restart artalk                 # 改 artalk.yml 后（注意：重启 nginx/隧道有风险，见 §8）
$SC restart halo                   # 改 supervisor 里 halo 命令行后
$SC restart halo-sync artalk-backup tunnel-blog
tail -f /var/log/blog/{halo,artalk,goatcounter,halo-sync,artalk-backup,tunnel-blog}.out.log
curl -s http://127.0.0.1:8092/status
python3 /opt/blog-scripts/halo-sync.py --once        # 前台跑一次同步（看 JSON 输出）
python3 /opt/blog-scripts/artalk-backup.py --once   # 立刻备份评论
```

### 7.5 日志

`/var/log/blog/*.out.log` / `*.err.log`（各服务与隧道）；`/var/log/nginx/access.log`、`error.log`；Halo 自身 `/opt/halo/work/logs/halo.log`。

---

## 8. 隧道地址变更处理清单（重要）

**Altare 免费档只有"快速隧道"**（`altr tunnel <端口>`），重启隧道进程**可能分配新的随机子域名**（2026-12-27 已发生过一次：`t-cgzzm2e6` → `t-w7ckt2eu`，旧地址离线），且 30 天无人访问会被移除。发现隧道地址变了（`altr tunnel ls` 看 online 的那个），按下面 4 处全部替换 `t-xxxx` 并推送：

1. **前端环境变量** `blog/.env.production`（和本地 `.env`）：  
   `PUBLIC_ARTALK_SERVER=https://<新>.go.altare.global/artalk`、`PUBLIC_GOATCOUNTER_URL=https://<新>.go.altare.global/gc`、`HALO_API=https://<新>.go.altare.global`
2. **Sveltia 后台** `blog/public/admin/index.html`：Halo/Artalk/GoatCounter 三个链接 + 「立即同步」`fetch` 的 `/sync/run` 地址
3. **沙盒 supervisor** `/etc/supervisor/conf.d/blog.conf` 里 `halo-sync` 的 `HALO_API=…`（并 `reread/update`、重启 halo-sync）；顺手改 `blog/scripts/halo-sync.py`、`blog/README.md` 里的旧地址与 `blog/.env`
4. **GoatCounter 站点 vhost**：  
   `sqlite3 /var/lib/goatcounter/db.sqlite3 "UPDATE sites SET cname='<新>.go.altare.global', link_domain='' WHERE site_id=1;"` 然后 `supervisorctl … restart goatcounter`

然后 `git commit && push`（触发 Actions 重建前端）。nginx 里注入的悬浮链接用的是相对路径（`/console`、`/artalk/`、`/gc/`），无需改动。  
Artalk 的 `trusted_domains` 列的是**前端来源**（pages.dev / pu.gy / localhost），与隧道地址无关。

> 若想彻底稳定地址：Altare Plus 有「命名隧道 + 自定义域名」能力；或迁移到别的反代/隧道方案。

---

## 9. 部署链路（GitHub Actions → Cloudflare Pages）

- 工作流 `.github/workflows/deploy-pages.yml`，触发：`push main`、`repository_dispatch[halo-updated]`、`schedule: cron '*/30 * * * *'`（兜底）、`workflow_dispatch`。
- 步骤：`actions/checkout@v4` → `setup-node@v4 (node 22, cache npm)` → `npm ci` → `npm run build`（env `STRICT_HALO=1`）→ `cloudflare/wrangler-action@v3` 执行 `pages deploy dist --project-name=qwplook-blog --branch=main`。
- 仓库 Secrets：`CLOUDFLARE_API_TOKEN`（对应 Cloudflare 令牌 `qwplook-blog-pages-deploy`：仅 `Cloudflare Pages: Edit`、账号范围仅本账户、2027-12-27 到期；旧的 7 天临时令牌 `qwplook-blog-deploy` 已删除）、`CLOUDFLARE_ACCOUNT_ID=1825d7e2014dd54bdb16d6f19bcf9a33`。
- CF Pages 项目 `qwplook-blog`：通过 API 创建（Direct Upload，非 Git 集成）；自定义域 `qwplook.pu.gy` 已添加但 `pending`；`*.pages.dev` 是当前线上地址。
- **重复的 Worker**：`qwplook-blog` Worker（`qwplook-blog.twtqwptwt.workers.dev`，早先在 CF 界面误建、也随 push 自动部署）仍在，与 Pages 内容相同；不影响使用，可择机删除。`wrangler.jsonc` 是给它的遗留配置。
- `STRICT_HALO=1`：Halo/隧道不可达时 Actions 构建失败（线上保留上次成功部署）。**改完 nginx 或隧道有小概率抖动**，若 Actions 报 `拉取 Halo 文章失败：文章列表 HTTP 5xx`，等隧道恢复后在 Actions 页 Re-run / `gh workflow run deploy-pages.yml` 即可。

---

## 10. 已知问题 / 待办清单

1. **`qwplook.pu.gy` 未生效**：PU Names 账号 `qwplook`（无邮箱；凭据在 `secrets/pugy_account.txt`）已领 `qwplook.pu.gy`（有效期至 2027-12-26）；已建 CNAME `@ → qwplook-blog.pages.dev` 并把域名模式设为 `proxy`（upstream `qwplook-blog.pages.dev`），但 pu.gy 后台一直没下发（`provider_record_id` 为 null，访问仍是 PU.GY 停靠页）。只能等/找 pu.gy 站长；临时可用 302 跳转模式或换域名。
2. **CF Token 到期提醒（2027-12-27）**：已换成长期令牌 `qwplook-blog-pages-deploy`（`Cloudflare Pages: Edit`，仅限本账户；旧的 2027-01-03 临时令牌已删除）。到期前在 Cloudflare 控制台 → API 令牌 → Roll 或新建同权限令牌，替换 GitHub Secrets 与本机 `secrets/cf_token.txt`。
3. **沙盒上的 GitHub 令牌**来自本机 `gh auth token`：若本机 `gh auth logout`/重新登录导致令牌失效，需重新生成并更新 `/etc/blog/github.env`，重启 halo-sync、artalk-backup。
4. **隧道地址可能变**：见 §8。
5. **Halo 管理员密码**改后要同步更新沙盒 `/root/blog-credentials.txt`（halo-sync 靠它登录）。
6. **Halo 评论**未用（Halo 控制台评论页恒 0 条属正常）；评论在 Artalk。
7. **Halo 附件图片**地址指向隧道，沙盒离线时挂；重要图片放 `public/images`。
8. **`hello-halo.mdx`** 是 Halo 默认欢迎帖导出的，可在 Halo/Sveltia 删除或改成正式内容。
9. 本地 `http://localhost:4321` 只是曾经起过的 `npm run preview`，随会话可能已停。
10. Worker 重复项（见 §9）可删。

---

## 11. 新会话快速上手提示（可以直接贴给 AI）

> 这是我的博客项目（工作区 `C:\Users\wtg\WorkBuddy\2026-12-26-21-19-46`，代码在 `blog/`）。请先读 `blog/README.md`（架构与运维总览）和 `.workbuddy/memory/2026-12-26.md`（详细日志），再动手。关键信息：前台在 Cloudflare Pages `qwplook-blog.pages.dev`；内容源是 GitHub `qwp-look/blog`（`src/content/posts/*.mdx`）；沙盒 SSH `root@us-dal03.altare.global -p 29406`，隧道域名 `https://t-w7ckt2eu.go.altare.global`（Halo `/console`、Artalk `/artalk/`、GoatCounter `/gc/`、同步 `/sync/`）；沙盒无 systemd，服务由 supervisord 管理；凭据在沙盒 `/root/blog-credentials.txt` 与 `/etc/blog/github.env`，本机 `secrets/` 有 CF Token（`qwplook-blog-pages-deploy`，Pages:Edit，2027-12-27 到期）等。

常用核验：

```bash
# 线上
curl -sI https://qwplook-blog.pages.dev/ | head -1
curl -s https://t-w7ckt2eu.go.altare.global/sync/status
# 沙盒
ssh -p 29406 root@us-dal03.altare.global 'supervisorctl -c /etc/supervisor/supervisord.conf status'
# 部署记录
gh run list -R qwp-look/blog --limit 3
```
