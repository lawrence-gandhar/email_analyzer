// Editor.js and its tools add <style> elements as they load; tag them with the page's one-time token.
(() => {
  const meta = document.querySelector('meta[property="csp-nonce"]');
  if (!meta) return;
  const create = document.createElement.bind(document);
  document.createElement = (tag, options) => {
    const element = create(tag, options);
    if (String(tag).toLowerCase() === "style") element.setAttribute("nonce", meta.nonce);
    return element;
  };
})();
