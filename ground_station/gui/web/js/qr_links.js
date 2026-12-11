const section = document.getElementById('architecture-showcase');

async function renderLinks() {
  const { default: qrcode } = await import('../vendor/qrcode.mjs');
  const draw = (id, url) => {
    const qr = qrcode(0, 'M');
    qr.addData(url);
    qr.make();
    document.getElementById(id).innerHTML = qr.createSvgTag(3, 4);
  };
  draw('telegramQr', 'https://t.me/sma1kyyy');
  draw('githubQr', 'https://github.com/sma1kyyy/tech-tsundere');

  const siteLink = document.getElementById('siteQrLink');
  if (!['localhost', '127.0.0.1'].includes(location.hostname)) {
    const url = `${location.origin}/`;
    draw('siteQr', url);
    siteLink.href = url;
    document.getElementById('siteQrLabel').textContent = location.host;
  } else {
    siteLink.hidden = true;
  }
}

if (section && 'IntersectionObserver' in window) {
  const observer = new IntersectionObserver((entries) => {
    if (!entries.some((entry) => entry.isIntersecting)) return;
    observer.disconnect();
    renderLinks().catch(() => {});
  }, { rootMargin: '250px' });
  observer.observe(section);
} else if (section) {
  renderLinks().catch(() => {});
}
