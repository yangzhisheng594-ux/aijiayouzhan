/* AI 加油站 · 账号与金币：登录弹窗 / 页头钱包 / 每日打卡 / 邀请 / 消费回填 / 月度抽签 / 排行榜
   依赖：site.js（toast / esc / SITE）。后端：server/app/server.py 的 /api/*  */
(() => {
  const API = "/api";
  let me = null;
  const $ = (id) => document.getElementById(id);
  const page = document.body.dataset.page || "";

  async function api(path, opts = {}) {
    const res = await fetch(API + path, {
      method: opts.method || "GET", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    let data = {};
    try { data = await res.json(); } catch (e) { /* ignore */ }
    if (!res.ok) throw new Error(data.error || `请求失败（${res.status}）`);
    return data;
  }

  const fmtTime = (s) => (s || "").replace("T", " ").slice(5, 16);
  const REASON = {
    register: "注册奖励", checkin: "每日打卡", invitee_bonus: "被邀请新人奖励",
    invite_1: "邀请好友（首次打卡）", invite_2: "邀请好友（连续打卡）",
    backfill: "消费回填", lottery_join: "月度抽签投币", admin_award: "活动发放",
  };

  // ───────── 页头钱包 ─────────
  function renderWallet() {
    const slot = $("walletSlot");
    if (!slot) return;
    if (!me) {
      slot.innerHTML = `<button class="btn-mini dark" type="button" data-auth>登录 / 注册</button>`;
      slot.querySelector("[data-auth]").addEventListener("click", () => openModal("login"));
      return;
    }
    slot.innerHTML = `<a class="wallet" href="coins.html" title="去金币中心">🪙 <span class="n">${me.coins}</span></a>` +
      (me.today_checked ? "" : `<button class="btn-mini green" type="button" data-checkin>打卡 +5</button>`);
    const b = slot.querySelector("[data-checkin]");
    if (b) b.addEventListener("click", checkin);
  }

  async function refresh() {
    try { me = await api("/me"); } catch (e) { me = null; }
    try {
      if (me) localStorage.setItem("aiz_user", me.email); else localStorage.removeItem("aiz_user");
    } catch (e) { /* ignore */ }
    renderWallet();
    if (page === "coins.html" && typeof renderCoinsPage === "function") renderCoinsPage();
  }

  async function checkin() {
    try {
      const r = await api("/checkin", { method: "POST" });
      me = r.me;
      toast(`打卡成功，+5 金币${r.notes.length ? "；" + r.notes.join("；") : ""}`);
      refresh();
    } catch (e) {
      toast(e.message);
      if (/登录/.test(e.message)) openModal("login");
    }
  }

  // ───────── 登录 / 注册弹窗 ─────────
  function openModal(tab) {
    let m = $("authModal");
    if (!m) {
      document.body.insertAdjacentHTML("beforeend", `
      <div class="modal" id="authModal">
        <div class="modal-box">
          <button class="close" type="button" data-close aria-label="关闭">×</button>
          <h3 id="authTitle">登录</h3>
          <div class="tabs"><button type="button" data-tab="login">登录</button><button type="button" data-tab="register">注册</button></div>
          <form id="authForm" autocomplete="on">
            <div class="field"><label for="authEmail">邮箱</label><input id="authEmail" type="email" required maxlength="254" placeholder="you@example.com"></div>
            <div class="field"><label for="authPw">密码</label><input id="authPw" type="password" required minlength="8" maxlength="128" placeholder="至少 8 位"></div>
            <div class="field" id="refField" style="display:none"><label for="authRef">邀请码（选填）</label><input id="authRef" type="text" maxlength="16" placeholder="好友的邀请码"></div>
            <div class="form-err" id="authErr"></div>
            <button class="btn btn-primary" type="submit" style="width:100%;justify-content:center" id="authSubmit">登录</button>
          </form>
          <p class="small muted" style="margin-top:12px">注册即送 1 金币，每日打卡 +5。金币只用于站内活动，不可充值、不可提现。</p>
        </div>
      </div>`);
      m = $("authModal");
      m.addEventListener("click", (ev) => { if (ev.target === m || ev.target.dataset.close !== undefined) closeAuth(); });
      m.querySelectorAll("[data-tab]").forEach(b => b.addEventListener("click", () => setTab(b.dataset.tab)));
      $("authForm").addEventListener("submit", submitAuth);
    }
    m.classList.add("show");
    setTab(tab || "login");
    $("authEmail").focus();
  }
  function closeAuth() { const m = $("authModal"); if (m) m.classList.remove("show"); }
  let authTab = "login";
  function setTab(t) {
    authTab = t;
    $("authTitle").textContent = t === "login" ? "登录" : "注册";
    $("authSubmit").textContent = t === "login" ? "登录" : "注册并领取 1 金币";
    $("authErr").textContent = "";
    $("authPw").setAttribute("minlength", t === "login" ? "1" : "8");
    $("authModal").querySelectorAll("[data-tab]").forEach(b => b.classList.toggle("on", b.dataset.tab === t));
    const rf = $("refField");
    rf.style.display = t === "register" ? "" : "none";
    if (t === "register" && !$("authRef").value) {
      try { $("authRef").value = JSON.parse(localStorage.getItem("aiz_ref") || "null")?.code || ""; } catch (e) { /* ignore */ }
    }
  }
  async function submitAuth(ev) {
    ev.preventDefault();
    const err = $("authErr"); err.textContent = "";
    const btn = $("authSubmit"); btn.disabled = true;
    try {
      const body = { email: $("authEmail").value.trim(), password: $("authPw").value };
      if (authTab === "register") body.ref = $("authRef").value.trim();
      me = await api(authTab === "login" ? "/login" : "/register", { method: "POST", body });
      closeAuth();
      toast(authTab === "login" ? `欢迎回来，当前 ${me.coins} 金币` : "注册成功，1 金币已到账，记得每天来打卡");
      refresh();
    } catch (e) { err.textContent = e.message; }
    finally { btn.disabled = false; }
  }
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeAuth(); });

  // 邀请落地条
  window.aijyzInviteBar = async (code) => {
    let name = "好友";
    try { name = (await api(`/invite-info?code=${encodeURIComponent(code)}`)).name; } catch (e) { /* ignore */ }
    const bar = document.createElement("div");
    bar.className = "invite-bar show";
    bar.innerHTML = `<div class="wrap"><span>🎁 <b>${esc(name)}</b> 邀请你来 AI 加油站：注册后首次打卡，额外送 20 金币。</span>
      <button class="btn-mini dark" type="button" id="inviteGo">去注册</button></div>`;
    document.body.insertBefore(bar, document.body.firstChild.nextSibling);
    $("inviteGo").addEventListener("click", () => openModal("register"));
  };

  // ───────── 抽签（首页 + 金币页共用）─────────
  async function renderLottery() {
    const box = $("poolCoins");
    if (!box) return;
    let info = null;
    try { info = await api("/lottery"); } catch (e) { /* ignore */ }
    if (info) {
      box.textContent = info.pool_coins;
      if ($("poolEntries")) $("poolEntries").textContent = info.pool_entries;
      if ($("poolUsers")) $("poolUsers").textContent = info.pool_users ?? "—";
      if ($("mineCoins")) $("mineCoins").textContent = info.mine_coins;
      if ($("lotteryState")) {
        $("lotteryState").textContent = info.open ? `投币进行中（每月 ${info.join_end_day} 日截止）` : "本期投币已截止，等待开奖";
        $("lotteryState").className = "badge " + (info.open ? "ok" : "warn");
      }
      const jb = $("joinBtn");
      if (jb) {
        jb.disabled = !info.open;
        jb.addEventListener("click", async () => {
          if (!me) { openModal("login"); toast("登录后才能投币"); return; }
          const n = parseInt(($("joinInput")?.value || "1"), 10);
          if (!n || n < info.min) { toast(`至少投 ${info.min} 枚`); return; }
          if (n > me.coins) { toast("金币不够，先去做任务"); return; }
          if (!confirm(`确定投入 ${n} 枚金币参加本期抽签？未中奖不解冻。`)) return;
          try {
            const r = await api("/lottery/join", { method: "POST", body: { coins: n } });
            me = r.me; toast(`已投入 ${n} 枚，祝你中奖`); refresh(); renderLottery();
          } catch (e) { toast(e.message); }
        });
      }
    }
    // 倒计时
    const end = new Date((info && info.end) || SITE.LOTTERY_END);
    const tick = () => {
      const left = end - Date.now();
      if (left <= 0) {
        if ($("cdD")) $("cdD").closest(".countdown").textContent = "本期结果将在页面公示";
        return;
      }
      const d = Math.floor(left / 864e5), h = Math.floor(left % 864e5 / 36e5), m = Math.floor(left % 36e5 / 6e4);
      if ($("cdD")) { $("cdD").textContent = d; $("cdH").textContent = h; $("cdM").textContent = m; }
    };
    tick(); setInterval(tick, 30000);
  }

  // ───────── 金币中心页 ─────────
  const TASKS = [
    ["注册账号", 1, "完成"],
    ["每日打卡", 5, "每天一次"],
    ["邀请好友", 50, "TA 首次打卡 +50，第 3 天再 +50（每月最多 20 位）"],
    ["被邀请新人", 20, "首次打卡时发放"],
    ["消费回填", "1 元 = 1 枚", "店铺付款后提交订单号，核实后到账"],
  ];
  function renderCoinsPage() {
    const gate = $("loginGate"), dash = $("coinsDash");
    if (!gate || !dash) return;
    gate.style.display = me ? "none" : "";
    dash.style.display = me ? "" : "none";
    if (!me) {
      gate.innerHTML = `<div class="panel center"><h3>登录后查看你的金币</h3><p class="muted small">注册送 1 金币，每日打卡 +5，邀请好友、店铺消费都能攒金币。</p>
        <p style="margin-top:14px"><button class="btn btn-primary" type="button" data-auth>登录 / 注册</button></p></div>`;
      gate.querySelector("[data-auth]").addEventListener("click", () => openModal("login"));
    } else {
      $("balance").textContent = me.coins;
      $("userEmail").textContent = me.email;
      $("checkinState").textContent = me.today_checked ? "今日已打卡 ✓" : "今天还没打卡";
      $("checkinState").className = "badge " + (me.today_checked ? "ok" : "warn");
      $("checkinBtn").style.display = me.today_checked ? "none" : "";
      $("inviteLink").value = `${location.origin}${location.pathname.replace(/coins\.html$/, "index.html")}?ref=${me.invite_code}`;
      $("invitedBy").textContent = me.invited_by ? `来自邀请码 ${me.invited_by}` : "没有邀请人";
      $("ledger").innerHTML = me.ledger.map(l => `<div class="li"><span>${REASON[l.reason] || l.reason}<span class="muted small"> · ${fmtTime(l.created_at)}</span></span><span class="${l.delta >= 0 ? "plus" : "minus"}">${l.delta >= 0 ? "+" : ""}${l.delta}</span></div>`).join("") || `<p class="muted small">还没有记录</p>`;
      $("bfList").innerHTML = me.backfills.map(b => `<div class="li"><span>订单 ${esc(b.order_no)} · ¥${Number(b.amount).toFixed(2)}<span class="muted small"> · ${fmtTime(b.created_at)}</span></span><span class="badge ${b.status === "approved" ? "ok" : b.status === "rejected" ? "bad" : "warn"}">${{ pending: "待核实", approved: "已到账", rejected: "未通过" }[b.status] || b.status}</span></div>`).join("") || `<p class="muted small">还没提交过订单</p>`;
    }
    if ($("taskList")) {
      $("taskList").innerHTML = TASKS.map(([name, pts, desc]) => `<div class="task"><div><b>${name}</b><div class="small muted">${desc}</div></div><span class="pts">+${pts}</span></div>`).join("");
    }
  }

  function bindCoinsPage() {
    if (page !== "coins.html") return;
    $("checkinBtn")?.addEventListener("click", checkin);
    $("logoutBtn")?.addEventListener("click", async () => { try { await api("/logout", { method: "POST", body: {} }); } catch (e) { /* ignore */ } me = null; refresh(); toast("已退出登录"); });
    $("copyInvite")?.addEventListener("click", async () => {
      const v = $("inviteLink").value;
      try { await navigator.clipboard.writeText(v); toast("邀请链接已复制"); }
      catch (e) { $("inviteLink").select(); document.execCommand("copy"); toast("邀请链接已复制"); }
    });
    $("backfillForm")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const btn = ev.target.querySelector("button[type=submit]"); btn.disabled = true;
      try {
        await api("/backfill", { method: "POST", body: { order_no: $("bfOrder").value.trim(), amount: parseFloat($("bfAmount").value), note: $("bfNote").value } });
        ev.target.reset(); toast("已提交，核实后金币自动到账（一般 24 小时内）"); refresh();
      } catch (e) { $("bfErr").textContent = e.message; }
      finally { btn.disabled = false; }
    });
    api("/leaderboard").then((list) => {
      if (!$("leaderboard")) return;
      $("leaderboard").innerHTML = list.map(r => `<div class="li ${r.rank <= 3 ? "top" : ""}"><span>#${r.rank} ${esc(r.name)}</span><b>${r.coins} 🪙</b></div>`).join("") || `<p class="muted small">还没有人上榜</p>`;
    }).catch(() => {});
  }

  document.addEventListener("DOMContentLoaded", () => { bindCoinsPage(); refresh(); renderLottery(); });
})();
