/* AI 加油站 · 全站公共脚本：站点配置 / 头尾注入 / 邀请码捕获 / 提示
   上线前只需改 SITE 里的几个值。 */
const SITE = {
  SHOP_URL: "https://shop-lb8mqe.dogdogai.online/",   // 白标代理店（会员/接码等成交）
  SHOP_NAME: "AI 加油站小卖部",
  LOTTERY_END: "2026-12-28T20:00:00+08:00",             // 本期抽签开奖时间（与后端 LOTTERY_END 一致）
  CONTACT: "店铺页内在线客服",
};

const NAV = [
  ["index.html", "首页"],
  ["deals.html", "白嫖算力"],
  ["member.html", "算力特惠"],
  ["coins.html", "金币中心", "新"],
  ["tutorial.html", "上手教程"],
  ["env-check.html", "环境检测"],
  ["about.html", "关于 / FAQ"],
];

function esc(s) { return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

function headerHTML(active) {
  const links = NAV.map(([href, label, tag]) =>
    `<a href="${href}" class="${href === active ? "active" : ""}">${label}${tag ? `<span class="tag-new">${tag}</span>` : ""}</a>`).join("");
  return `<div class="wrap">
    <a class="brand" href="index.html"><span class="mark">⛽</span><span>AI 加油站<small>aijiayouzhan.com</small></span></a>
    <nav class="menu">${links}</nav>
    <div class="head-right">
      <button class="btn-mini" id="favBtn" type="button">⭐ 收藏</button>
      <span id="walletSlot"><a class="btn-mini dark" href="coins.html">登录 / 注册</a></span>
    </div>
  </div>`;
}

function footerHTML() {
  return `<div class="wrap"><div class="row">
    <span>© 2026 AI 加油站 · 免费额度来自各平台官方活动，以平台页面为准；商品价格以店铺实付为准。</span>
    <span><a href="member.html">算力特惠</a><a href="deals.html">白嫖算力</a><a href="coins.html">金币中心</a><a href="about.html#after">售后说明</a><a href="about.html#privacy">隐私说明</a></span>
  </div></div>`;
}

let popTimer;
function toast(msg) {
  const p = document.getElementById("pop");
  if (!p) return;
  p.textContent = msg; p.classList.add("show");
  clearTimeout(popTimer); popTimer = setTimeout(() => p.classList.remove("show"), 2200);
}

/* 邀请码：链接带 ?ref=XXXX 时记住，注册时自动带上 */
function captureRef() {
  const ref = new URLSearchParams(location.search).get("ref");
  if (ref && /^[A-Za-z0-9]{4,16}$/.test(ref)) {
    localStorage.setItem("aiz_ref", JSON.stringify({ code: ref, t: Date.now() }));
  }
  try {
    const r = JSON.parse(localStorage.getItem("aiz_ref") || "null");
    return r && Date.now() - r.t < 30 * 864e5 ? r.code : null;
  } catch (e) { return null; }
}

document.addEventListener("DOMContentLoaded", () => {
  const active = document.body.dataset.page || "";
  document.body.insertAdjacentHTML("afterbegin", `<header class="site-head">${headerHTML(active)}</header>`);
  document.body.insertAdjacentHTML("beforeend", `<footer class="site-foot">${footerHTML()}</footer><div class="pop" id="pop"></div>`);
  document.querySelectorAll("[data-shop]").forEach(a => { a.href = SITE.SHOP_URL; a.target = "_blank"; a.rel = "noopener"; });
  document.querySelectorAll("[data-shop-name]").forEach(e => { e.textContent = SITE.SHOP_NAME; });
  document.querySelectorAll("[data-contact]").forEach(e => { e.textContent = SITE.CONTACT; });
  const fav = document.getElementById("favBtn");
  if (fav) fav.addEventListener("click", () => {
    try { localStorage.setItem("aiz_fav", "1"); } catch (e) { /* ignore */ }
    toast("已收藏到本地，按 Ctrl+D 可加进浏览器书签");
  });
  const ref = captureRef();
  if (ref && !localStorage.getItem("aiz_user") && typeof window.aijyzInviteBar === "function") window.aijyzInviteBar(ref);
});
