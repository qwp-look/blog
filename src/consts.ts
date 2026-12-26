export const SITE_TITLE = '我的博客';
export const SITE_DESCRIPTION = '写文章、放照片、嵌交互组件。';

/**
 * 各处的图片背景。路径相对于站点根（图片放在 public/images/bg/ 下），
 * 也可以直接替换 public/images/bg/ 里的同名文件。留空字符串 '' 则退回渐变底色。
 */
export const BACKGROUNDS = {
  /** 整站固定底图（淡色铺在整个页面后面，建议用低对比度的大图） */
  site: '',
  /** 首页顶部大图 */
  home: '/images/bg/home.jpg',
  /** 文章列表页顶部 */
  articles: '/images/bg/articles.jpg',
  /** 文章详情页默认封面（文章 frontmatter 里的 cover 优先） */
  post: '/images/bg/post.jpg',
  /** 相册页顶部 */
  photos: '/images/bg/photos.jpg',
  /** 关于页顶部 */
  about: '/images/bg/about.jpg',
};
