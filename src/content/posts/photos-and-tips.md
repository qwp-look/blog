---
title: 相册与照片怎么放
description: 两种放照片的方式，以及几点体积与格式建议。
pubDate: 2026-12-25
tags: [教程, 相册]
---

博客里的照片有两种放法：

## 方式一：丢进相册目录，自动出现在相册页

把图片（`.jpg` / `.png` / `.webp`）放进 `src/assets/photos/`，构建时会自动：

1. 压缩并转成 WebP；
2. 生成多档宽度，按屏幕选择合适尺寸；
3. 按文件名排序展示在 `/photos/` 页，点击可查看大图。

目前相册页里的四张示例图就是这样来的，替换成你自己的照片即可（文件名决定顺序，比如 `2026-12-26-下雪.jpg`）。

## 方式二：在文章正文里插图

**推荐（需要 `.mdx`）**——把图片放到 `src/assets/` 下再 import，Astro 会做同样的优化：

```mdx
import sunset from '../../assets/photos/demo-02.jpg';

<img src={sunset.src} alt="黄昏" width="800" />
```

**最省事（`.md 也能用`）**——把图片放到 `public/images/`，然后：

```md
![黄昏](/images/sunset.jpg)
```

放在 `public/` 下的文件会原样复制，不做压缩，记得先自己压一下。

**在线编辑器（Sveltia CMS）上传的图**——会存进 `src/assets/photos/`，插入正文时形如 `![描述](../../assets/photos/xxx.jpg)`，Astro 构建时会自动优化，同时这张图也会出现在相册页。示例：

![相册示例图](../../assets/photos/demo-02.jpg)

## 几点建议

| 事项 | 建议 |
| --- | --- |
| 网页用图宽度 | 1600px 以内足够，手机拍的原图先缩一下 |
| 格式 | WebP / JPG 优先；带透明通道用 PNG |
| 仓库体积 | 图片总量控制在几百 MB 以内；照片很多时挪到对象存储再外链 |
| 描述文字 | `alt` 和相册文件名写具体一点，搜索和读屏都靠它 |
