import site from './data/site.json';

export const SITE_TITLE = '我的博客';
export const SITE_DESCRIPTION = '写文章、放照片、嵌交互组件。';

/**
 * 各处的图片背景，数据源是 src/data/site.json。
 * 可以在后台「站点设置 → 外观与背景图」里直接修改；
 * 路径相对于站点根（图片放在 public/images/bg/ 下），留空字符串 '' 则退回渐变底色。
 */
export const BACKGROUNDS = site.backgrounds;
