import { getCollection, type CollectionEntry } from 'astro:content';

export interface PostSummary {
  slug: string;
  title: string;
  description: string;
  pubDate: Date;
  tags: string[];
  cover?: string;
  source: 'git' | 'halo';
}

export interface GitPost extends PostSummary {
  source: 'git';
  entry: CollectionEntry<'posts'>;
}

export interface HaloPost extends PostSummary {
  source: 'halo';
  html: string;
}

const HALO_API = String(import.meta.env.HALO_API ?? 'https://t-w7ckt2eu.go.altare.global').replace(/\/$/, '');
const STRICT = import.meta.env.STRICT_HALO === '1' || import.meta.env.STRICT_HALO === 'true';

function stripTags(html: string): string {
  return html
    .replace(/<style[\s\S]*?<\/style>/gi, '')
    .replace(/<script[\s\S]*?<\/script>/gi, '')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&[a-z#0-9]+;/gi, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

/** 清理 Halo 输出：去掉内联 style/script，并把 /upload/ 相对资源地址补成 Halo 的绝对地址 */
function cleanHaloHtml(html: string): string {
  const embed = (name: string) =>
    `<div class="embed-widget"><iframe src="/embed/${name}/" title="${name} 交互组件" loading="lazy"></iframe></div>`;
  return html
    .replace(/<style[\s\S]*?<\/style>/gi, '')
    .replace(/<script[\s\S]*?<\/script>/gi, '')
    .replace(/(src|href)="(\/upload\/[^"]*)"/g, `$1="${HALO_API}$2"`)
    .replace(/(src|href)='(\/upload\/[^']*)'/g, `$1='${HALO_API}$2'`)
    // Halo 正文里单独一行的 [[embed:parabola]] 会变成对应的交互组件 iframe
    .replace(/<p>\s*\[\[embed:([a-z0-9-]+)\]\]\s*<\/p>/gi, (_, name: string) => embed(name))
    .replace(/\[\[embed:([a-z0-9-]+)\]\]/gi, (_, name: string) => embed(name));
}

async function fetchHaloPosts(gitSlugs: Set<string>): Promise<HaloPost[]> {
  try {
    const listRes = await fetch(`${HALO_API}/apis/api.content.halo.run/v1alpha1/posts?page=1&size=100`, {
      headers: { accept: 'application/json' },
    });
    if (!listRes.ok) throw new Error(`文章列表 HTTP ${listRes.status}`);
    const list = (await listRes.json()) as { items?: any[] };
    const items = (list.items ?? []).filter((p) => {
      const labels = p?.metadata?.labels ?? {};
      return p?.spec?.publish === true && p?.spec?.visible === 'PUBLIC' && labels['content.halo.run/deleted'] !== 'true';
    });

    const posts: HaloPost[] = [];
    for (const p of items) {
      const name = p?.metadata?.name;
      if (!name) continue;
      const detailRes = await fetch(`${HALO_API}/apis/api.content.halo.run/v1alpha1/posts/${name}`, {
        headers: { accept: 'application/json' },
      });
      if (!detailRes.ok) continue;
      const d = (await detailRes.json()) as any;
      const spec = d.spec ?? {};
      const slugRaw = String(spec.slug || name);
      // 已经同步到 git 的文章以 git 版本为准（Halo 里的副本不再重复渲染，避免同一篇文章出现两次）
      if (gitSlugs.has(slugRaw)) continue;
      const slug = slugRaw;
      const html = cleanHaloHtml(String(d.content?.content ?? ''));
      const excerpt = String(spec.excerpt?.raw ?? d.status?.excerpt ?? '').trim();
      const tags = ((d.tags ?? []) as any[]).map((t) => String(t?.spec?.displayName ?? '')).filter(Boolean);
      const coverRaw = String(spec.cover ?? '');
      const cover = /^(https?:)?\/\//.test(coverRaw) || coverRaw.startsWith('/') ? coverRaw : '';
      posts.push({
        source: 'halo',
        slug,
        title: String(spec.title ?? slugRaw),
        description: excerpt || stripTags(html).slice(0, 120),
        pubDate: new Date(spec.publishTime ?? p?.metadata?.creationTimestamp ?? Date.now()),
        tags,
        cover,
        html,
      });
    }
    return posts;
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    // 构建流水线里 Halo 不可用时让构建失败，保留上一次成功部署，而不是悄悄少掉 Halo 文章
    if (STRICT) throw new Error(`拉取 Halo 文章失败：${msg}`);
    console.warn(`[posts] 拉取 Halo 文章失败（本次仅使用 git 文章）：${msg}`);
    return [];
  }
}

export async function getGitPosts(): Promise<GitPost[]> {
  const entries = await getCollection('posts', ({ data }) => !data.draft);
  return entries.map((entry) => ({
    source: 'git' as const,
    entry,
    slug: entry.id,
    title: entry.data.title,
    description: entry.data.description,
    pubDate: entry.data.pubDate,
    tags: entry.data.tags,
    cover: entry.data.cover,
  }));
}

/** 合并 git 里的 MDX 文章与 Halo 后台发布的文章，按发布日期倒序 */
export async function getAllPosts(): Promise<Array<GitPost | HaloPost>> {
  const gitPosts = await getGitPosts();
  const haloPosts = await fetchHaloPosts(new Set(gitPosts.map((p) => p.slug)));
  return [...gitPosts, ...haloPosts].sort((a, b) => b.pubDate.valueOf() - a.pubDate.valueOf());
}
