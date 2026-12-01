/* AI 加油站 · 共享头部/页脚（一期静态版）
   TODO 上线前改两个变量：白标店地址、New API 地址 */
const SHOP_URL = "https://YOUR-WHITELABEL-SHOP.example";   // 白标店（会员/号/代充成交）
const NEWAPI_URL = "https://YOUR-NEWAPI.example";          // 自建 New API

const NAV = [
  {href:"index.html",   label:"首页"},
  {href:"member.html",  label:"会员代充"},
  {href:"api.html",     label:"算力 API"},
  {href:"deals.html",   label:"优惠情报"},
  {href:"tutorial.html",label:"上手教程"},
  {href:"about.html",   label:"关于 / FAQ"},
];

function headerHTML(active){
  const links = NAV.map(n =>
    `<a href="${n.href}" class="${n.href===active?'active':''}">${n.label}</a>`).join("");
  return `
  <div class="wrap"><nav class="nav">
    <a class="logo" href="index.html">
      <span class="mark">⛽</span>
      <span>AI 加油站<small>aijiayouzhan.com</small></span>
    </a>
    <div class="menu">${links}</div>
    <a class="btn btn-accent cta" href="${SHOP_URL}" target="_blank" rel="noopener">去购买 →</a>
  </nav></div>`;
}

function footerHTML(){
  return `
  <footer><div class="wrap">
    <div class="foot-grid">
      <div>
        <a class="logo" href="index.html"><span class="mark">⛽</span><span>AI 加油站<small>aijiayouzhan.com</small></span></a>
        <p style="margin-top:12px;font-size:12.5px;color:var(--muted);max-width:26em">
          免费领额度 · 便宜买会员和 API · 攒积分。只做标品代充直充到您自己的账号，不经手密码与 2FA。</p>
      </div>
      <div><h4>购买</h4>
        <a href="member.html">会员代充</a>
        <a href="api.html">算力 API</a>
        <a href="${SHOP_URL}" target="_blank" rel="noopener">店铺直达</a>
      </div>
      <div><h4>帮助</h4>
        <a href="tutorial.html">上手教程</a>
        <a href="about.html">FAQ</a>
        <a href="about.html#after">售后说明</a>
      </div>
      <div><h4>动态</h4>
        <a href="deals.html">优惠情报</a>
        <a href="account.html">我的账户</a>
      </div>
    </div>
    <div class="foot-bottom">
      <span>© 2026 AI 加油站 · 本站内容仅供信息参考，商品价格以店铺实付为准</span>
      <span id="icp-note">ICP 备案办理中</span>
    </div>
  </div></footer>`;
}

document.addEventListener("DOMContentLoaded", () => {
  const active = document.body.dataset.page || "";
  document.body.insertAdjacentHTML("afterbegin", headerHTML(active));
  document.body.insertAdjacentHTML("beforeend", footerHTML());
  // 统一绑定跳转链接：白标店 / New API
  document.querySelectorAll("[data-shop]").forEach(a=>{a.href=SHOP_URL;a.target="_blank";a.rel="noopener"});
  document.querySelectorAll("[data-newapi]").forEach(a=>{a.href=NEWAPI_URL;a.target="_blank";a.rel="noopener"});
  document.querySelectorAll("[data-newapi-doc]").forEach(a=>{a.href=NEWAPI_URL+"/docs";a.target="_blank";a.rel="noopener"});
});
