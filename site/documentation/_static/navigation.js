'use strict';
// Compatibility for existing chapter links from the project homepage.
if (location.pathname.endsWith('/docs/') || location.pathname.endsWith('/docs/index.html')) {
  const pages = {'quick-start':'quickstart.html','overview':'index.html','population':'residents.html','runtime':'simulation.html','research':'research.html','extension':'plugins.html','operations':'models.html','development':'development.html'};
  const target = pages[location.hash.slice(1)];
  if (target) location.replace(target);
}
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') document.querySelector('.doc-tools')?.removeAttribute('open');
});

// Segment Chinese phrases into words that match the Jieba search index.
if (typeof Intl.Segmenter === 'function') {
  const segmenter = new Intl.Segmenter('zh-CN', { granularity: 'word' });
  window.splitQuery = query => Array.from(segmenter.segment(query), item => item.isWordLike ? item.segment : '').filter(Boolean);
}

// Keep figure enlargement inside the guide and restore the reader's place.
function setupFigureViewer() {
  const figures = document.querySelectorAll('figure.guide-shot, figure.guide-diagram, figure.annotated-shot');
  if (!figures.length || typeof HTMLDialogElement === 'undefined') return;
  const dialog = document.createElement('dialog');
  dialog.className = 'figure-viewer';
  dialog.setAttribute('aria-labelledby', 'figure-viewer-title');
  dialog.innerHTML = `<div class="figure-viewer-bar">
    <h2 id="figure-viewer-title">图片预览</h2>
    <button type="button" class="figure-viewer-close" autofocus>← 返回文档</button>
    </div><div class="figure-viewer-tools" aria-label="图片缩放">
    <button type="button" data-zoom="out" aria-label="缩小图片">−</button>
    <button type="button" data-zoom="fit">适应窗口</button>
    <button type="button" data-zoom="in" aria-label="放大图片">＋</button>
    <span class="figure-viewer-help">Esc 返回</span></div>
    <div class="figure-viewer-canvas"><img alt=""></div>`;
  document.body.append(dialog);
  const picture = dialog.querySelector('img');
  const canvas = dialog.querySelector('.figure-viewer-canvas');
  const close = dialog.querySelector('.figure-viewer-close');
  let opener, zoom = 1, previousOverflow = '', previousScroll = { x: 0, y: 0 };
  function sizeImage() {
    if (!dialog.open || !picture.naturalWidth) return;
    const fit = Math.min((canvas.clientWidth - 32) / picture.naturalWidth,
      (canvas.clientHeight - 32) / picture.naturalHeight, 1);
    picture.style.width = `${Math.max(1, Math.round(picture.naturalWidth * fit * zoom))}px`;
    picture.style.height = `${Math.max(1, Math.round(picture.naturalHeight * fit * zoom))}px`;
    dialog.querySelector('[data-zoom="out"]').disabled = zoom <= 1;
    dialog.querySelector('[data-zoom="in"]').disabled = zoom >= 6;
  }
  picture.addEventListener('load', sizeImage);
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => {
    document.body.style.overflow = previousOverflow;
    opener?.focus({ preventScroll: true });
    window.scrollTo({ left: previousScroll.x, top: previousScroll.y, behavior: 'instant' });
  });
  dialog.querySelectorAll('[data-zoom]').forEach(button => button.addEventListener('click', () => {
    zoom = button.dataset.zoom === 'fit' ? 1 : Math.min(6, Math.max(1, zoom * (button.dataset.zoom === 'in' ? 1.5 : 1 / 1.5)));
    sizeImage();
    if (zoom === 1) canvas.scrollTo(0, 0);
  }));
  window.addEventListener('resize', sizeImage);
  figures.forEach(figure => {
    const img = figure.querySelector('img');
    if (!img) return;
    let link = img.closest('a');
    if (!link) {
      link = document.createElement('a');
      link.href = img.src;
      img.replaceWith(link);
      link.append(img);
    }
    link.setAttribute('aria-haspopup', 'dialog');
    link.setAttribute('aria-label', `放大查看：${img.alt || '文档插图'}`);
    link.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      opener = link;
      zoom = window.innerWidth < 640 ? 2 : 1.5;
      previousOverflow = document.body.style.overflow;
      previousScroll = { x: window.scrollX, y: window.scrollY };
      picture.alt = img.alt;
      picture.src = link.href;
      document.body.style.overflow = 'hidden';
      dialog.showModal();
      sizeImage();
      canvas.scrollTo(0, 0);
    });
  });
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setupFigureViewer);
else setupFigureViewer();

// Chapter suggestions come from the actual navigation, including its nested
// paths. Submitting the form always uses Sphinx's full-text index.
function setupGuideFinder() {
  const field = document.getElementById('guide-query');
  if (!field) return;
  const aliases = {
    installation: '安装 Python pip 环境',
    quickstart: '入门 试跑 一天 无模型 离线 密钥',
    cities: '建城 造城 地图',
    residents: '人物 人口 智能体',
    results: '压力 指标 数据 图表 回放 CSV stress',
    interviews: '问卷 采访 提问',
    'parallel-worlds': '对照 租金 补贴 政策 实验',
    research: '论文 试验 研究 协议',
    models: 'LLM 模型 密钥 Ollama',
    cli: '终端 命令',
  };
  const chapters = Array.from(document.querySelectorAll('.sidebar-tree a.reference.internal'), link => {
    const href = link.getAttribute('href');
    const name = link.textContent.trim();
    const words = [name, href, aliases[href.replace(/\.html$/, '')]].join(' ').toLowerCase();
    return {href, name, words};
  });
  const list = document.createElement('nav');
  list.setAttribute('aria-label', '相关章节');
  list.hidden = true;
  field.form.append(list);
  const update = () => {
    const query = field.value.trim().toLowerCase();
    list.hidden = !query;
    list.replaceChildren();
    if (!query) return;
    const terms = query.split(/\s+/);
    const matches = chapters.filter(item => terms.every(term => item.words.includes(term)));
    const status = document.createElement('span');
    status.setAttribute('role', 'status');
    status.textContent = matches.length ? '相关章节' : '没有匹配的章节。按回车搜索全文。';
    list.append(status);
    matches.slice(0, 6).forEach(({href, name}) => {
      const link = document.createElement('a');
      link.href = href;
      link.textContent = name;
      list.append(link);
    });
  };
  field.addEventListener('input', update);
  field.addEventListener('focus', update);
  field.form.addEventListener('focusout', event => {
    if (event.relatedTarget && !field.form.contains(event.relatedTarget)) list.hidden = true;
  });
  document.addEventListener('pointerdown', event => {
    if (!field.form.contains(event.target)) list.hidden = true;
  });
  field.form.addEventListener('keydown', event => {
    if (event.isComposing) return;
    if (event.key === 'Escape') {
      field.focus();
      list.hidden = true;
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      if (list.hidden) update();
      const items = [field, ...list.querySelectorAll('a')];
      if (items.length === 1) return;
      event.preventDefault();
      const delta = event.key === 'ArrowDown' ? 1 : -1;
      items[(items.indexOf(event.target) + items.length + delta) % items.length].focus();
    }
  });
  document.addEventListener('keydown', event => {
    if (event.key !== '/' || event.altKey || event.metaKey || event.ctrlKey || event.isComposing ||
        event.target.closest('input, textarea, [contenteditable]')) return;
    event.preventDefault();
    field.focus();
    field.select();
  });
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setupGuideFinder);
else setupGuideFinder();
