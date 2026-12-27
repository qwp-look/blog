# 我的博客

基于 **Astro + MDX** 的静态个人博客：写文章、发照片、在文章里直接嵌 H5 交互组件。

## 快速开始

需要 Node.js 20+（本机已是 v22）。

```bash
npm install
npm run dev      # 本地预览 http://localhost:4321
npm run build    # 生成静态站点到 dist/
npm run preview  # 预览构建结果
```

## 目录结构

```
src/
  content/posts/        文章（.md 或 .mdx，文件名即 URL 与排序无关）
  components/           可嵌入文章的 Astro 组件（示例：ParabolaPlayground.astro）
  layouts/BaseLayout.astro  全局框架（标题、导航、深浅色切换）
  pages/                页面路由
    index.astro         首页（最近文章）
    posts/index.astro   文章归档
    posts/[slug].astro  文章详情
    photos.astro        相册
    about.astro         关于
    rss.xml.js          RSS 订阅
  assets/photos/        相册照片（自动压缩为 WebP）
  styles/global.css     全局样式与主题变量
astro.config.mjs        Astro 配置（site、MDX、数学公式、sitemap）
```

## 写一篇新文章

在 `src/content/posts/` 新建 `my-post.md`：

```md
---
title: 文章标题
description: 一句话摘要（显示在首页卡片和 RSS 里）
pubDate: 2026-12-26
tags: [随笔]
draft: false
---

正文……
```

- 路径即 `/posts/my-post/`
- `draft: true` 的文章只在本机可见，不会进入构建产物与 RSS
- 公式：行内 `$...$`，块级 `$$...$$`

需要嵌交互组件时把后缀改成 `.mdx`，在开头 import 并在正文写标签：

```mdx
import ParabolaPlayground from '../../components/ParabolaPlayground.astro';

<ParabolaPlayground />
```

## 发照片

- **相册页**：图片放进 `src/assets/photos/`，自动压缩、转 WebP、按文件名排序展示在 `/photos/`。
- **文章里**：放 `public/images/xxx.jpg` 后写 `![说明](/images/xxx.jpg)`；或在 `.mdx` 里 import 后使用 `<img>`。
- 详情见示例文章 `photos-and-tips.md`。

## 要改的地方

| 改什么      | 在哪                                                                                       |
| -------- | ---------------------------------------------------------------------------------------- |
| 博客名字     | `src/layouts/BaseLayout.astro` 的 `siteTitle`，以及 `index.astro`、`about.astro`、`rss.xml.js` |
| 正式域名     | `astro.config.mjs` 的 `site`                                                              |
| 导航栏      | `BaseLayout.astro` 的 `nav` 数组                                                            |
| 主题色 / 字体 | `src/styles/global.css` 的 `:root` 变量                                                     |
| 关于页内容    | `src/pages/about.astro`                                                                  |

## 部署（三选一，静态产物同一份）

### Cloudflare Pages（推荐）

1. 把 `blog/` 目录推到一个 GitHub 仓库；
2. Cloudflare 控制台 → Workers & Pages → Create → Pages → 连接到该仓库；
3. 构建命令 `npm run build`，输出目录 `dist`（Node 版本可用环境变量 `NODE_VERSION=22` 指定）；
4. 在 Pages 的 Custom domains 里绑定自己的域名，把 `astro.config.mjs` 的 `site` 改成正式域名后重新部署。

### GitHub Pages

仓库 Settings → Pages → Source 选 GitHub Actions，添加官方 Astro workflow 即可。若地址形如 `https://<user>.github.io/<repo>/`，需在 `astro.config.mjs` 同时设置 `base: '/<repo>/'`，且最好绑定自定义域名。

### 自托管到 Altare 沙箱（可选）

```bash
npm run build
scp -P 29406 -r dist/* root@us-dal03.altare.global:/var/www/blog/
```

沙箱里用 Caddy 或 `python3 -m http.server` 起静态服务，并在控制台 Network 里加端口或走 Tunnels 暴露；注意 4 GiB 跑构建偏紧，推荐本地构建、只上传 `dist/`。

## 图片背景（各处的背景图）

在后台「**站点设置 → 外观与背景图**」里直接填写各位置图片路径（保存后自动部署）；数据存放在 `src/data/site.json`，`src/consts.ts` 只是转发导出。每个键的位置与默认文件：

| 键          | 位置                                     | 默认文件                            |
| ---------- | -------------------------------------- | ------------------------------- |
| `site`     | 整站固定底图（淡色铺底，默认关闭）                      | 空字符串                            |
| `home`     | 首页顶部大图                                 | `public/images/bg/home.jpg`     |
| `articles` | 文章列表页顶部                                | `public/images/bg/articles.jpg` |
| `post`     | 文章详情页默认封面（文章 frontmatter 的 `cover` 优先） | `public/images/bg/post.jpg`     |
| `photos`   | 相册页顶部                                  | `public/images/bg/photos.jpg`   |
| `about`    | 关于页顶部                                  | `public/images/bg/about.jpg`    |

- 换图最省事：**直接用同名文件覆盖 `public/images/bg/` 里的图片**（建议宽度 1600–2000px、横图）。
- 或改 `src/data/site.json`（等价于后台「站点设置 → 外观与背景图」；文件放 `public/images/` 下，写 `/images/xxx.jpg`；留空 `''` 则退回渐变色）。
- 单篇文章想用不同封面：在后台文章设置里的「封面图」填 `/images/xxx.jpg`，或 frontmatter 写 `cover: /images/xxx.jpg`。
- 文字层自带暗色渐变遮罩保证可读性；深色模式自动适配。

## 混合内容模式（git MDX + Halo 后台）

- 文章有两个来源，构建时自动合并、按发布日期倒序：
  - `src/content/posts/` 下的 MDX/Markdown（支持 KaTeX 公式、`<ParabolaPlayground />` 等交互组件）
  - 沙盒上 Halo 2 后台里 **已发布且公开** 的文章（`HALO_API` 指向 `https://t-cgzzm2e6.go.altare.global`，即 `src/lib/posts.ts` 拉取 `api.content.halo.run` 的公开 API）
- Halo 后台：`https://t-cgzzm2e6.go.altare.global/console`；发布后由沙盒 `halo-sync` 即时触发 GitHub Actions 重建（同时每 3 分钟轮询 + Actions 每 30 分钟兜底 cron；也可在 `/admin/` 点「⟳ 立即同步」或手动 Run workflow）
- 线上构建设置 `STRICT_HALO=1`：Halo 拉不到时构建失败、保留上一次成功部署，不会静默丢文章；本地 `npm run build` 拉不到则只构建 git 文章
- Halo 输出是渲染后的 HTML，会去掉内联 `<style>/<script>` 并把 `/upload/...` 补成 Halo 的绝对地址
- **Halo 文章里写公式**：直接写 `$...$`、`$$...$$`、`\(...\)`、`\[...\]`，页面加载后用 KaTeX auto-render 渲染（`$` 两侧建议留空格，避免与普通文字里的美元符号冲突；代码块内不渲染）
- **Halo 文章里嵌交互组件**：单独一行写 `[[embed:parabola]]`，构建时会替换成指向 `/embed/parabola/` 的自适应 iframe（抛物线演示）；以后新增组件只需在 `src/pages/embed/` 加页面即可复用同一语法
- git 的 MDX 文章继续支持 `<ParabolaPlayground />` 导入式嵌入与构建期 KaTeX；Halo 里是渲染后的 HTML，不执行 MDX

## 评论（Artalk）与备份

- 前台文章评论与留言板（`/guestbook/`）都走沙盒上的 **Artalk**（SQLite），由 Artalk 后台 `/artalk/` 管理/审核（Halo 自带评论未启用）
- 沙盒常驻 `artalk-backup`（`scripts/artalk-backup.py`，supervisord 管理）：默认每 6 小时把评论导出为 `data/comments/artalk.json` 提交到 GitHub（内容不变则不提交）；导出剔除 IP、邮箱、guest token 等敏感字段
- 手动备份：`python3 /opt/blog-scripts/artalk-backup.py --once`（沙盒上执行）；日志 `/var/log/blog/artalk-backup.out.log`

## 站点功能（搜索 / 标签 / 分页 / 友链 / 留言板）

- **搜索**：`/search/` 基于 **Pagefind**，构建时自动索引所有文章正文（`npm run build` = `astro build && pagefind --site dist`）；`/admin`、`/embed` 通过 `data-pagefind-ignore` 排除，只有带 `data-pagefind-body` 的文章正文入索引
- **标签**：`/tags/` 标签云 + `/tags/<标签>/` 列表；文章卡片上的标签可点击
- **分页**：`/posts/` 每页 8 篇（第 2 页起为 `/posts/2/`…），由 `posts/[...page].astro` 实现
- **友链**：`/links/`，数据在 `src/data/friends.json`，可在后台「站点设置 → 友情链接」编辑
- **留言板**：`/guestbook/`，复用 Artalk 评论区（pageKey 即 `/guestbook/`）
- **文章统一使用 `.mdx` 扩展名**：Sveltia CMS 的集合配置 `extension: mdx` 只会列出 `.mdx` 文件；`halo-sync` 导出也固定写 `.mdx`（以前 `.md` 的文章在 Sveltia 列表里看不到）

## 双向同步（Halo ⇄ GitHub）

沙盒上常驻 `halo-sync` 服务（`scripts/halo-sync.py`，supervisord 管理，每 3 分钟自动轮询一次；`/admin/` 右下角有「⟳ 立即同步」按钮）：

- **Halo → Git**：Halo 里发布/修改的文章自动导出为 `src/content/posts/<slug>.md`（含 `[[embed:parabola]]` 时生成 `.mdx` 并换成 `<ParabolaPlayground />` + import），通过 GitHub API 提交并触发重建
- **Git → Halo**：git 里新增/修改的 `.md/.mdx` 自动在 Halo 创建/更新文章（`draft: true` ↔ Halo 草稿；`<ParabolaPlayground />` → `[[embed:parabola]]`；标签按名称匹配，缺失的自动创建）
- **变更判定**：两侧上次同步时的内容哈希记在沙盒 `/var/lib/blog/sync-state.json`；只有一侧变化就同步到另一侧；两侧同时变化（或首次相遇且不同）时以 Halo 为准并标注冲突
- **前台去重**：构建时如果某个 Halo 文章的 slug 已有对应的 git 文件，跳过 Halo 副本，只渲染 git 版本（交互组件、公式走 git 渲染路径）
- **删除不自动同步**：任一侧删除只会记录提示，避免误删
- 手动触发：`curl -X POST https://t-cgzzm2e6.go.altare.global/sync/run`；状态：`GET .../sync/status`；服务日志 `/var/log/blog/halo-sync.out.log`
- 凭据：GitHub token 在沙盒 `/etc/blog/github.env`；Halo 用管理员账号密码自动登录

## 在线编辑（Sveltia CMS）

后台在 `/admin/`，例如 `https://qwplook-blog.pages.dev/admin/`（正式域名生效后为 `https://qwplook.pu.gy/admin/`）。

1. 点 **Sign In with Token**，按提示到 GitHub 生成 **Fine-grained personal access token**：
   - Repository access：Only select repositories → `qwp-look/blog`
   - Permissions：**Contents → Read and write**（无需其他权限）
2. 粘贴 Token 登录；Token 只存在浏览器 localStorage，可随时在 GitHub 撤销。
3. 「文章 → New」写新文章（标题 / 摘要 / 日期 / 标签 / 草稿 / 正文），编辑器里可上传图片（存入 `public/images/`，正文用 `/images/文件名` 引用，并自动出现在相册页；上传前建议把长边缩到 1600px 左右），点 **Publish** 即提交到 `main`。
4. GitHub Actions（`.github/workflows/deploy-pages.yml`）随后自动构建并部署到 Cloudflare Pages，约 1–2 分钟生效；也可在仓库 Actions 页手动触发。

> 自动部署依赖仓库 Secrets：`CLOUDFLARE_API_TOKEN`（带 Cloudflare Pages: Edit 权限的 API Token）与 `CLOUDFLARE_ACCOUNT_ID`。  
> 配置文件在 `public/admin/config.yml`，CMS 脚本已本地化到 `public/admin/sveltia-cms.js`（不依赖外网 CDN）。

## 后端（可选：评论 + 统计）

前端是纯静态站；评论与统计跑在 Altare 沙箱上，经 **Altare Tunnel**（`altr tunnel <端口>`）暴露成 `https://<随机名>.go.altare.global`，前端通过两个环境变量接入，不填则不显示评论、不加载统计脚本，正文不受后端影响。

| 环境变量                     | 含义                     | 示例                             |
| ------------------------ | ---------------------- | ------------------------------ |
| `PUBLIC_ARTALK_SERVER`   | Artalk 评论后端地址（无尾斜杠）    | `https://xxx.go.altare.global` |
| `PUBLIC_GOATCOUNTER_URL` | GoatCounter 统计地址（无尾斜杠） | `https://yyy.go.altare.global` |

本地开发：复制 `.env.example` 为 `.env` 填值；Cloudflare Pages：在项目 Settings → Variables and Secrets 里加同名变量后重新部署。

> 说明：Altare 免费档只支持**快速隧道**（固定随机子域，30 天无人访问会被移除，重新运行 `altr tunnel` 即恢复），不支持把自定义域名绑到隧道上；所以后端地址是 `*.go.altare.global`，前端才是你的 pu.gy 域名。

## 后续可加

- 评论：giscus（基于 GitHub Discussions）或 Artalk（可跑在沙箱上）
- 搜索：Pagefind（构建后自动建索引，零后端）
- 统计：GoatCounter / Umami
- 标签页、分页、友链、留言板

