"use strict";
const session = location.hash.slice(1) || sessionStorage.admin || "";
const reviewOnly = session.startsWith("review:");
const trialOnly = session.startsWith("trial:");
const token = reviewOnly ? session.slice(7) : trialOnly ? session.slice(6) : session;
sessionStorage.admin = session;
history.replaceState(null, "", "/");
const $ = (id) => document.getElementById(id),
  main = $("main"),
  side = $("side"),
  copy = structuredClone;
let s = "共享",
  test = false,
  state,
  cfg,
  view = "卡库",
  timer,
  renderId = 0;
function note(msg) {
  $("notice").textContent = msg;
  clearTimeout(timer);
  timer = setTimeout(() => ($("notice").textContent = ""), 7000);
}
window.onunhandledrejection = (e) => note(e.reason.message || String(e.reason));
async function api(op, data = {}) {
  const res = await fetch("/api", {
    method: "POST",
    headers: { "X-Admin": token, "Content-Type": "application/json" },
    body: JSON.stringify({ op, s, test, ...data }),
  });
  const value = await res.json();
  if (!res.ok) throw Error(value.error || "请从本机启动入口重新打开");
  return value.result;
}
function el(p, t, text = "", cls = "") {
  let a = document.createElement(t);
  if (cls) a.className = cls;
  a.textContent = text;
  p.append(a);
  return a;
}
const box = (p, cls = "") => el(p, "div", "", cls),
  section = (p, name) => {
    let a = el(p, "section");
    if (name) el(a, "h3", name);
    return a;
  };
function btn(p, text, fn, primary = false) {
  let a = el(p, "button", text, primary ? "primary" : "");
  a.onclick = async () => {
    a.disabled = true;
    try {
      await fn();
    } finally {
      a.disabled = false;
    }
  };
  return a;
}
function field(p, obj, key, label, type = "text", cb = () => {}) {
  let opts = Array.isArray(type),
    multi = opts && Array.isArray(obj[key]),
    tick = type === "checkbox",
    l = el(p, "label", label, tick ? "tick" : "");
  let a = el(l, opts ? "select" : type === "area" ? "textarea" : "input");
  if (opts) {
    a.multiple = multi;
    for (let opt of type) {
      let [v, n] = Array.isArray(opt) ? opt : [opt, opt];
      let b = el(a, "option", n);
      b.value = v;
      b.selected = multi
        ? obj[key].includes(v)
        : String(obj[key]) === String(v);
    }
  } else {
    if (type !== "area") a.type = type;
    if (tick) a.checked = !!obj[key];
    else a.value = obj[key] ?? "";
  }
  a.oninput = () => {
    obj[key] = multi
      ? [...a.selectedOptions].map((o) => o.value)
      : tick
        ? a.checked
        : type === "number" || typeof obj[key] === "number"
          ? Number(a.value)
          : a.value;
    cb(a);
  };
  return a;
}
function fields(p, obj, spec, cb) {
  let grid = box(p, "fields");
  for (let [k, n, t] of spec) field(grid, obj, k, n, t, cb);
  return grid;
}
function file(
  p,
  label,
  fn,
  multiple = false,
  accept = "image/png,image/jpeg,image/webp",
) {
  let a = el(el(p, "label", label), "input");
  a.type = "file";
  a.multiple = multiple;
  a.accept = accept;
  a.onchange = async () => {
    if (a.files.length) await fn(multiple ? [...a.files] : a.files[0]);
    a.value = "";
  };
  return a;
}
function read(f) {
  return new Promise((ok, fail) => {
    let r = new FileReader();
    r.onload = () => ok(r.result.split(",")[1]);
    r.onerror = fail;
    r.readAsDataURL(f);
  });
}
async function upload(f) {
  if (f.size > 16777216) throw Error("图片上限 16MB");
  return api("upload", { data: await read(f) });
}
function download(data, name) {
  let link = document.createElement("a");
  let url = URL.createObjectURL(
    new Blob([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))]),
  );
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}
function opts(k) {
  return Object.entries(k === "cards" ? state.cards : cfg[k]).map(([v, d]) => [
    v,
    d.name + (d.num ? " · " + (state.numbers?.[v] || "草稿") : ""),
  ]);
}
function table(p, rows) {
  for (let row of rows) {
    let d = el(p, "details");
    el(d, "summary", row.ts + "　" + row.u + "　" + row.kind);
    el(d, "pre", JSON.stringify(row.body, null, 2));
  }
}
function blank() {
  return {
    name: "",
    type: "角色",
    star: 1,
    series: [],
    dlc: "",
    ways: ["抽卡", "发现", "管理员"],
    pools: [""],
    words: [],
    state: "草稿",
    weight: 1,
    panX: 50,
    panY: 0,
    zoom: 100,
  };
}
const groups = {
  series: "系列",
  dlc: "DLC",
  pools: "卡池",
  milestones: "收藏里程碑",
  holidays: "节日",
  codes: "兑换码",
};
async function go(next = view) {
  view = next;
  let id = ++renderId;
  document.onpaste = null;
  state = await api("state");
  if (id !== renderId) return;
  cfg = state.cfg;
  if (!cfg.fullArt)
    note("当前服务仍为旧版，请保存手头工作并重新启动卡牌管理。");
  main.replaceChildren();
  side.replaceChildren();
  document.body.className = test ? "lab" : "";
  const branding = box(side, "brand");
  el(branding, "h1", "伊菈 · 卡牌");
  const toggle = btn(branding, "展开菜单", () => {
    const open = side.classList.toggle("expanded");
    toggle.textContent = open ? "收起菜单" : "展开菜单";
    toggle.setAttribute("aria-expanded", String(open));
  });
  side.classList.remove("expanded");
  toggle.setAttribute("aria-expanded", "false");
  el(side, "div", test ? "隔离试验库" : "本机管理 · 正式库");
  field(side, { s }, "s", "服务器", state.servers, (a) => {
    s = a.value;
    go("卡库");
  });
  let pages = {
    卡库: catalog,
    新建卡牌: () => edit(blank()),
    卡面模板: layout,
    美术素材: gallery,
    稀有度: rarity,
    战斗运营: operations,
    平衡试验: simulation,
    系列与活动: collections,
    规则与开关: rules,
    玩家管理: players,
    操作记录: logs,
    分群与备份: storage,
    隔离测试: lab,
  };
  const navigation = el(side, "nav");
  for (const [title, items] of [
    ["卡牌制作", ["卡库", "新建卡牌", "卡面模板", "美术素材", "稀有度"]],
    ["玩法与活动", ["系列与活动", "战斗运营", "平衡试验"]],
    [
      "管理与维护",
      ["玩家管理", "规则与开关", "操作记录", "分群与备份", "隔离测试"],
    ],
  ]) {
    const group = box(navigation, "nav-group");
    el(group, "strong", title);
    for (const k of items) {
      const button = btn(group, k, () => go(k));
      if (k === next) {
        button.className = "active";
        button.setAttribute("aria-current", "page");
      }
    }
  }
  btn(side, test ? "返回正式库" : "进入隔离库", () => {
    test = !test;
    s = "共享";
    return go("卡库");
  });
  el(main, "h2", next);
  await pages[next]();
}
let pendingTokenUploads = 0;
async function apply() {
  if (pendingTokenUploads) throw Error("衍生随从图片上传中，请稍后保存");
  if (view === "战斗运营") normalizeTags();
  for (const code of Object.values(cfg.codes)) {
    const error = rewardDrafts.get(code)?.error;
    if (error)
      throw Error("兑换码 " + code.name + " 的奖励清单需要修改：" + error);
  }
  await api("config", { cfg, version: state.version });
  note("配置已生效");
  await go();
}
function seriesPools(tools, cards) {
  const panel = el(tools, "details");
  el(panel, "summary", "按系列批量调整卡池");
  el(
    panel,
    "p",
    "处理整个系列，包含草稿、停用和归档卡，跳过回收站。不受分页、筛选和勾选影响。多系列卡牌的卡池归属也会一起改变。",
    "guide",
  );
  const series = field(
    panel,
    {},
    "series",
    "选择系列",
    [["", "请选择系列"], ...opts("series")],
    preview,
  );
  const action = field(
    panel,
    {},
    "action",
    "操作",
    ["追加卡池", "移动卡池", "移出卡池"],
    preview,
  );
  const pool = field(
    panel,
    {},
    "pool",
    "目标卡池",
    [["?", "请选择卡池"], ["", "常驻池"], ...opts("pools")],
    preview,
  );
  const hint = el(panel, "p", "", "guide");
  const summary = el(panel, "p");
  const details = el(panel, "details");
  const submit = btn(
    panel,
    "确认调整卡池",
    async () => {
      const rows = preview();
      if (
        !rows.length ||
        !confirm(summary.textContent + "\n" + hint.textContent + "\n确认继续？")
      )
        return;
      await api("batch", { cards: rows });
      await go();
      note("已更新 " + rows.length + " 张卡的卡池归属");
    },
    true,
  );
  function preview() {
    const mode = action.value,
      target = pool.value;
    hint.textContent = {
      追加卡池: "保留原有卡池并加入目标池，已加入的不会重复添加。",
      移动卡池: "仅保留目标池，移除其他所有卡池归属，包括原有常驻池。",
      移出卡池:
        "仅移出目标池。移出最后一个池时关闭随机抽卡，保留其他获取方式。",
    }[mode];
    submit.disabled = true;
    details.replaceChildren();
    details.hidden = true;
    summary.textContent = "";
    if (!series.value || target === "?") return [];
    const members = cards.filter(
      (a) => a.state !== "回收站" && a.series.includes(series.value),
    );
    const rows = [],
      skipped = [],
      changes = [];
    let enabled = 0,
      disabled = 0;
    const names = (ids) =>
      ids
        .map((id) => (id ? cfg.pools[id]?.name || "未知卡池" : "常驻池"))
        .join("、") || "无";
    for (const card of members) {
      const a = copy(card);
      const has = a.pools.includes(target);
      const draw = a.ways.includes("抽卡");
      let extra = "";
      if (mode === "移出卡池") {
        if (!has) continue;
        a.pools = a.pools.filter((id) => id !== target);
        if (!a.pools.length && draw) {
          if (a.state === "发布" && a.ways.length === 1) {
            skipped.push(a.name);
            continue;
          }
          a.ways = a.ways.filter((w) => w !== "抽卡");
          disabled++;
          extra = "，关闭随机抽卡";
        }
      } else {
        if (has && draw && (mode === "追加卡池" || a.pools.length === 1))
          continue;
        if (mode === "移动卡池") a.pools = [target];
        else if (!has) a.pools.push(target);
        if (!draw) {
          a.ways.push("抽卡");
          enabled++;
          extra = "，开启随机抽卡";
        }
      }
      rows.push(a);
      changes.push(
        a.name + " · " + names(card.pools) + " → " + names(a.pools) + extra,
      );
    }
    summary.textContent =
      "「" +
      cfg.series[series.value].name +
      "」" +
      mode +
      "「" +
      names([target]) +
      "」 · 共 " +
      members.length +
      " 张，变更 " +
      rows.length +
      " 张" +
      (enabled ? "，其中开启随机抽卡 " + enabled + " 张" : "") +
      (disabled ? "，其中关闭随机抽卡 " + disabled + " 张" : "") +
      (skipped.length
        ? "。跳过 " +
          skipped.length +
          " 张已发布且仅能抽卡的卡牌，请先为其设置其他获取方式。"
        : "");
    details.hidden = !changes.length && !skipped.length;
    el(details, "summary", "查看变更和跳过的卡牌");
    for (const name of skipped) el(details, "p", "跳过 · " + name, "danger");
    for (const text of changes) el(details, "p", text);
    submit.disabled = !rows.length;
    return rows;
  }
  preview();
}

function catalog() {
  let cards = Object.values(state.cards),
    top = box(main, "fields");
  let live = new Set(state.ready);
  for (let [n, v] of [
    ["录入目标", cards.length + " / " + cfg.target],
    ["开放中", live.size],
    ["已发现", Object.keys(state.found).length],
    ["累计抽卡", state.draws],
  ]) {
    let a = el(top, "article");
    el(a, "small", n);
    el(a, "div", v, "metric");
  }
  let progress = section(main, "制作进度"),
    summary = box(progress, "bar");
  for (let [k, f] of [
    ["原图", (a) => a.art],
    ["描述", (a) => a.desc],
    ["关键词", (a) => a.words.length],
    ["草稿", (a) => a.state === "草稿"],
    ["未发现", (a) => !state.found[a.id]],
    ...["角色", "场地", "事件"].map((t, i) => [
      t + " 目标" + cfg.types[i],
      (a) => a.type === t,
    ]),
    ...cfg.levels.map((l, i) => [
      l.name + " 目标" + cfg.stars[i],
      (a) => a.star === i + 1,
    ]),
  ])
    el(summary, "span", k + " · " + cards.filter(f).length, "tag");
  let missing = cfg.levels.filter(
    (l, i) =>
      (l.chance || l.pity) &&
      !cards.some(
        (a) =>
          live.has(a.id) &&
          a.star === i + 1 &&
          a.pools.includes("") &&
          a.ways.includes("抽卡"),
      ),
  );
  if (missing.length)
    el(
      progress,
      "p",
      "常驻池待补齐　" +
        missing.map((l) => l.name).join("、") +
        "。缺级时暂停抽卡。",
      "danger",
    );
  let tools = section(main),
    bar = box(tools, "bar");
  btn(bar, "＋ 人工录入", () => edit(blank()), true);
  file(
    tools,
    "批量立绘 → 草稿",
    async (files) => {
      let batch = [];
      for (let f of files)
        batch.push({
          ...blank(),
          name: f.name.replace(/\.[^.]+$/, ""),
          art: await upload(f),
        });
      await api("batch", { cards: batch });
      await go();
    },
    true,
  );
  let filters = {
      q: "",
      type: "",
      state: "",
      series: "",
      star: "",
      dlc: "",
      sort: "最近更新",
      mode: "网格",
    },
    page = 0,
    chosen = new Set();
  fields(
    tools,
    filters,
    [
      ["q", "名称 / 编号"],
      ["type", "类型", ["", "角色", "场地", "事件"]],
      [
        "state",
        "状态",
        [
          "",
          "草稿",
          "发布",
          "停用",
          "归档",
          "回收站",
          "缺图",
          "缺描述",
          "已发现",
          "未发现",
        ],
      ],
      ["series", "系列", ["", ...opts("series")]],
      ["dlc", "DLC", ["", ...opts("dlc")]],
      [
        "star",
        "稀有度",
        ["", ...cfg.levels.map((l, i) => [String(i + 1), l.name])],
      ],
      ["sort", "排序", ["最近更新", "统一编号", "名称", ["星级", "稀有度"]]],
      ["mode", "视图", ["网格", "列表"]],
    ],
    () => {
      page = 0;
      show();
    },
  );
  seriesPools(tools, cards);
  let batch = el(tools, "details");
  el(batch, "summary", "批量调整、导入与导出");
  let change = {};
  fields(batch, change, [
    ["state", "状态", ["", "草稿", "发布", "停用", "归档"]],
    ["start", "定时发布", "datetime-local"],
    [
      "star",
      "稀有度",
      ["", ...cfg.levels.map((l, i) => [String(i + 1), l.name])],
    ],
    ["series", "追加系列", ["", ...opts("series")]],
    ["dlc", "指定 DLC", ["", ...opts("dlc")]],
  ]);
  btn(batch, "应用到勾选项", async () => {
    if (!chosen.size || !confirm("确认修改 " + chosen.size + " 张？")) return;
    let rows = [...chosen].map((id) => {
      let a = copy(state.cards[id]);
      for (let [k, v] of Object.entries(change))
        if (v) {
          if (k === "series") a.series = [...new Set([...a.series, v])];
          else a[k] = k === "star" ? Number(v) : v;
        }
      return a;
    });
    await api("batch", { cards: rows });
    await go();
  });
  btn(batch, "导出勾选卡包", async () => {
    if (chosen.size)
      download(await api("export", { ids: [...chosen] }), "伊菈卡包.zip");
  });
  file(
    batch,
    "导入卡包 · 全部以新编号存为草稿",
    async (f) => {
      if (confirm("将建立新卡，不覆盖现有卡牌和库存。确认导入？")) {
        await api("import", { data: await read(f) });
        await go();
      }
    },
    false,
    ".zip",
  );
  let nav = box(main, "bar"),
    list = box(main);
  function show() {
    let rows = cards.filter(
      (a) =>
        (a.name.includes(filters.q) ||
          a.num === filters.q ||
          state.numbers?.[a.id] === filters.q.padStart(3, "0")) &&
        ["type", "dlc", "star"].every(
          (k) => !filters[k] || a[k] == filters[k],
        ) &&
        (!filters.series || a.series.includes(filters.series)) &&
        (!filters.state ||
          a.state === filters.state ||
          {
            缺图: !a.art,
            缺描述: !a.desc,
            已发现: !!state.found[a.id],
            未发现: !state.found[a.id],
          }[filters.state]),
    );
    rows.sort((a, b) =>
      filters.sort === "统一编号"
        ? (Number(state.numbers[a.id]) || Infinity) -
          (Number(state.numbers[b.id]) || Infinity)
        : filters.sort === "名称"
          ? a.name.localeCompare(b.name)
          : filters.sort === "星级"
            ? b.star - a.star
            : b.updated.localeCompare(a.updated),
    );
    nav.replaceChildren();
    list.replaceChildren();
    list.className = filters.mode === "网格" ? "grid" : "";
    el(nav, "span", rows.length + " 张 · 第 " + (page + 1) + " 页");
    btn(nav, "上一页", () => {
      if (page) {
        page--;
        show();
      }
    });
    btn(nav, "下一页", () => {
      if ((page + 1) * 16 < rows.length) {
        page++;
        show();
      }
    });
    btn(nav, "勾选筛选结果", () => {
      rows.forEach((a) => chosen.add(a.id));
      show();
    });
    btn(nav, "取消全选", () => {
      chosen.clear();
      show();
    });
    for (let a of rows.slice(page * 16, page * 16 + 16)) {
      let row = el(list, "article");
      field(
        row,
        { pick: chosen.has(a.id) },
        "pick",
        state.numbers?.[a.id] || "草稿",
        "checkbox",
        (b) => (b.checked ? chosen.add(a.id) : chosen.delete(a.id)),
      );
      if (list.className) {
        let img = el(row, "img");
        api("preview", { card: a, thumbnail: true }).then(
          (x) => (img.src = "data:image/png;base64," + x),
        );
      }
      el(row, "strong", a.name || "未命名");
      el(
        row,
        "div",
        a.type + " · " + cfg.levels[a.star - 1].name + " · " + a.state,
      );
      el(
        row,
        "small",
        "发放 " +
          (state.issued[a.id] || 0) +
          " · " +
          (state.found[a.id]?.u || "未发现"),
      );
      btn(row, "编辑", () => edit(a));
    }
  }
  show();
}
function splitTags(raw) {
  return [
    ...new Set(
      raw
        .split(/[,，\r\n]+/u)
        .map((v) => v.trim())
        .filter(Boolean),
    ),
  ];
}
function newTerm(key, id, name) {
  return key === "series"
    ? {
        name,
        enabled: true,
        amount: -1,
        count: true,
        抽卡: true,
        发现: true,
        reward: true,
        honor: true,
      }
    : { id, name, enabled: true };
}
function termStore(key) {
  return key === "series" ? cfg.series : cfg.battle.tags;
}
function termOptions(key, card) {
  return options({ ...termStore(key), ...card?._newTerms?.[key] });
}
function syncFilters(p, key, card) {
  for (const field of p.querySelectorAll('select[data-term="' + key + '"]')) {
    let value = field.value;
    field.replaceChildren(new Option("不限", ""));
    for (const [id, name] of termOptions(key, card))
      field.add(new Option(name, id));
    field.value = value;
  }
}
function termPicker(p, card, key, changed, scope) {
  const tags = key === "tags",
    title = tags ? "战斗标签" : "系列";
  const area = box(p, "term-picker"),
    picked = box(area, "bar"),
    row = box(area, "bar");
  const input = el(row, "input");
  input.placeholder = tags ? "例如  圣职，机械,魔法" : "输入新系列名称";
  input.setAttribute("aria-label", tags ? "新增战斗标签" : "新系列名称");
  const existing = el(area, "details");
  existing.open = true;
  const summary = el(existing, "summary"),
    choices = box(existing, "bar");
  card[key] ??= [];
  function render() {
    picked.replaceChildren();
    choices.replaceChildren();
    const available = termOptions(key, card);
    el(picked, "strong", title + " · 已选 " + card[key].length);
    for (const [id, name] of available) {
      const on = card[key].includes(id);
      const b = btn(
        on ? picked : choices,
        on ? name + " ×" : name,
        () => {
          card[key] = on
            ? card[key].filter((k) => k !== id)
            : [...card[key], id];
          render();
          changed();
        },
        on,
      );
      b.title = on ? "取消选择" : "选择" + title;
      b.setAttribute("aria-pressed", String(on));
    }
    summary.textContent = "选择已有" + title + " · 可多选";
    if (!choices.childElementCount)
      el(
        choices,
        "small",
        available.length ? "已全部选中" : "还没有" + title + "，可在上方新建",
      );
  }
  function commit() {
    const names = tags
      ? splitTags(input.value)
      : [input.value.trim()].filter(Boolean);
    input.value = "";
    if (!names.length) return;
    for (const name of names) {
      let id = termOptions(key, card).find(([, v]) => v.trim() === name)?.[0];
      if (!id) {
        id = crypto.randomUUID();
        if (scope) {
          card._newTerms ??= {};
          card._newTerms[key] ??= {};
          card._newTerms[key][id] = newTerm(key, id, name);
        } else termStore(key)[id] = newTerm(key, id, name);
      }
      if (!card[key].includes(id)) card[key].push(id);
    }
    syncFilters(scope || p, key, card);
    render();
    changed();
  }
  btn(row, tags ? "添加标签" : "新建并选中", commit);
  el(
    area,
    "small",
    tags
      ? "中英文逗号均可分隔，回车确认。重名自动复用。"
      : "回车新建，也可以直接点选下方系列。",
  );
  function separate() {
    if (!tags || !/[,，\r\n]/u.test(input.value)) return;
    const parts = input.value.split(/[,，\r\n]/u);
    const tail = parts.pop();
    input.value = parts.join(",");
    commit();
    input.value = tail;
  }
  input.addEventListener("input", (e) => {
    if (!e.isComposing) separate();
  });
  input.addEventListener("compositionend", () => queueMicrotask(separate));
  input.addEventListener("paste", (e) => {
    const value = e.clipboardData.getData("text/plain");
    if (tags && /[,，\r\n]/u.test(value)) {
      e.preventDefault();
      input.setRangeText(
        value,
        input.selectionStart,
        input.selectionEnd,
        "end",
      );
      commit();
    }
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      commit();
    }
  });
  input.addEventListener("blur", (e) => {
    if (tags && !area.contains(e.relatedTarget)) commit();
  });
  input.finishTerm = commit;
  render();
  return render;
}
// Keep the draft and the new names together until the user actually saves.
async function saveTerms(card, context) {
  const next = copy(cfg);
  let dirty = false;
  for (const key of ["series", "tags"]) {
    const target = key === "tags" ? next.battle.tags : next.series;
    const used = new Set([
      ...card[key],
      ...(key === "tags" ? card.effects.flatMap((e) => e.anyTags || []) : []),
      ...card.effects.flatMap((e) =>
        Object.entries(e.v || {})
          .filter(
            ([k]) =>
              state.engine.v2.fields[k] === (key === "tags" ? "标签" : "系列"),
          )
          .map(([, value]) => value),
      ),
      ...(key === "tags" ? card.effects.map((e) => e.triggerTag) : []),
      ...card.effects.map((e) => e[key === "tags" ? "tag" : "series"]),
    ]);
    for (const [id, entry] of Object.entries(card._newTerms?.[key] || {})) {
      if (!used.has(id) || target[id]) continue;
      target[id] = entry;
      dirty = true;
    }
  }
  if (dirty) {
    await api("config", { ...context, cfg: next, version: state.version });
    if (context.s !== s || context.test !== test)
      throw Error("分区已改变，请返回原分区保存卡牌");
    Object.assign(cfg.series, next.series);
    Object.assign(cfg.battle.tags, next.battle.tags);
    state.version++;
  }
  const clean = { ...card };
  delete clean._newTerms;
  return clean;
}
function normalizeTags() {
  const data = cfg.battle.tags;
  for (const [id, t] of Object.entries(data)) {
    const names = splitTags(t.name);
    if (!names.length) throw Error("请填写战斗标签名称");
    t.name = names.shift();
    for (const name of names) {
      if (Object.values(data).some((o) => o.name.trim() === name)) continue;
      const key = crypto.randomUUID();
      data[key] = newTerm("tags", key, name);
    }
  }
  const names = Object.values(data).map((t) => t.name);
  if (new Set(names).size !== names.length)
    throw Error("战斗标签重名，请直接选择已有标签或修改名称");
}

const cardTemplate = [
  "卡名：",
  "卡牌类型：角色",
  "星级：",
  "贴纸类事件：",
  "系列：",
  "来源：",
  "背景描述：",
  "攻击力：",
  "生命值：",
  "战斗标签：",
  "获取方式：",
  "发现关键词：",
  "普通获得文案：",
  "发现文案：",
  "技能名称：",
  "技能描述：",
  "技能效果：",
].join("\n");
const sampleEffects = [
  "技能效果：每回合首次友方登场｜攻击变化｜敌方随从｜登场标签=文官｜选择=攻击最高｜数量=1｜数值=-2｜持续=整场",
  "技能效果：每回合首次友方登场｜攻击变化｜触发随从｜登场标签=武官｜数值=2｜持续=整场",
].join("\n");
const cardKeys = {
  贴纸类事件: "sticker",
  贴纸: "sticker",
  卡名: "name",
  卡牌名称: "name",
  名称: "name",
  卡牌类型: "type",
  类型: "type",
  稀有度: "star",
  星级: "star",
  系列: "series",
  所属系列: "series",
  战斗标签: "tags",
  标签: "tags",
  攻击力: "atk",
  攻击: "atk",
  生命值: "hp",
  生命: "hp",
  来源: "source",
  背景描述: "desc",
  卡牌描述: "desc",
  背景故事: "desc",
  获取方式: "ways",
  发现关键词: "words",
  关键词: "words",
  普通获得文案: "line",
  发现文案: "discovery",
  内部备注: "memo",
  卡池: "pools",
  所属DLC: "dlc",
  DLC: "dlc",
  抽卡权重: "weight",
  技能名称: "skill",
  技能名: "skill",
  技能描述: "description",
  技能效果: "effect",
  效果: "effect",
};
function regularizeEffect(line) {
  const plain = line.replace(/[「」“”\s。]/gu, "");
  let m = plain.match(
    /^每回合己方首次有(.+?)随从登场时[，,]使敌方攻击力最高的一名随从(?:的攻击力)?永久降低(\d+)点(?:攻击力)?$/u,
  );
  if (m)
    return (
      "每回合首次友方登场｜攻击变化｜敌方随从｜登场标签=" +
      m[1] +
      "｜选择=攻击最高｜数值=-" +
      m[2] +
      "｜持续=整场"
    );
  m = plain.match(
    /^每回合己方首次有(.+?)随从登场时[，,]使该(.+?)永久增加(\d+)点攻击力$/u,
  );
  if (m && [m[1], "随从"].includes(m[2]))
    return (
      "每回合首次友方登场｜攻击变化｜触发随从｜登场标签=" +
      m[1] +
      "｜数值=" +
      m[3] +
      "｜持续=整场"
    );
  m = plain.match(
    /^自身存活期间[，,]其他己方拥有(.+?)标签的随从攻击力增加(\d+)点$/u,
  );
  if (m)
    return (
      "登场时｜持续光环｜其他己方随从｜目标标签=" +
      m[1] +
      "｜数值=" +
      m[2] +
      "｜持续=来源存活"
    );
  if (/^登场时[，,]沉默敌方稀有度最高的一名随从$/u.test(plain))
    return "登场时｜沉默｜敌方随从｜选择=稀有度最高";
  m = plain.match(
    /^打出时[，,]若(己方|敌方)战场存在(.+?)[，,]则消灭双方所有随从$/u,
  );
  if (m) return "打出时｜消灭｜双方随从｜" + m[1] + "存在=" + m[2];
  return line;
}
const tokenTemplate = [
  "随从名称：",
  "攻击力：",
  "生命值：",
  "战斗标签：",
  "技能名称：",
  "技能描述：",
  "技能效果：",
].join("\n");
function parseCardText(text, original, replace, tokenMode = false) {
  setupV2();
  const card = copy(original),
    engine = state.engine,
    changes = [],
    added = [],
    fieldsSeen = new Set(),
    pending = [];
  let line = 0,
    skill;
  const requireValue = (ok, msg) => {
    if (!ok) throw Error("第 " + line + " 行 · " + msg);
  };
  const integer = (s, min, max, label) => {
    requireValue(
      /^[+-]?\d+$/u.test(s) && Number(s) >= min && Number(s) <= max,
      label + " 请填 " + min + " 到 " + max + " 的整数",
    );
    return Number(s);
  };
  function choice(value, choices, label) {
    requireValue(
      choices.includes(value),
      label + "「" + value + "」无法识别，请查看可用选项",
    );
    return value;
  }
  function lookup(entries, value, label) {
    const hits = entries.filter(([, name]) => name.trim() === value);
    requireValue(hits.length === 1, label + "「" + value + "」不存在或重名");
    return hits[0][0];
  }
  function term(key, name) {
    const match = termOptions(key, card).find(
      ([, label]) => label.trim() === name,
    );
    if (match) return match[0];
    requireValue(!tokenMode || key !== "series", "衍生随从技能请引用已有系列");
    const id = crypto.randomUUID();
    card._newTerms ??= {};
    card._newTerms[key] ??= {};
    card._newTerms[key][id] = newTerm(key, id, name);
    added.push((key === "tags" ? "战斗标签" : "系列") + "「" + name + "」");
    return id;
  }
  function skillStart(name) {
    skill = {
      skillName: name,
      skillDesc: "",
      skillId: crypto.randomUUID(),
      line,
      rows: [],
    };
    pending.push(skill);
  }
  const lines = text.split(/\r?\n/u);
  for (const raw of lines) {
    line++;
    const row = raw.trim();
    if (!row || row.startsWith("#")) continue;
    const match = row.match(/^([^:：]+)[:：](.*)$/u);
    requireValue(match, "每行请写「字段名：内容」");
    const label = match[1].replace(/\s/g, ""),
      value = match[2].trim();
    const alias = tokenMode
      ? {
          随从名称: "名称",
          衍生随从名称: "名称",
          衍生随从: "名称",
          血量: "生命值",
          生命上限: "生命值",
        }[label] || label
      : label;
    requireValue(Object.hasOwn(cardKeys, alias), "不认识字段「" + label + "」");
    if (!value) continue;
    const k = cardKeys[alias];
    if (tokenMode) {
      if (k === "type") {
        requireValue(
          ["角色", "角色卡", "随从", "衍生随从"].includes(value),
          "衍生随从类型不符",
        );
        continue;
      }
      requireValue(
        [
          "name",
          "atk",
          "hp",
          "tags",
          "skill",
          "effect",
          "description",
        ].includes(k),
        "衍生随从不需要填写" + label,
      );
    }
    if (k === "skill") {
      skillStart(value);
      continue;
    }
    if (k === "description" || k === "effect") {
      if (!skill) skillStart("");
      if (k === "description") {
        requireValue(
          !skill.skillDesc,
          "技能描述重复，另一个技能请先写技能名称",
        );
        skill.skillDesc = value;
      } else
        for (const part of value
          .split(/[;；]/u)
          .map((v) => v.trim())
          .filter(Boolean))
          skill.rows.push({ line, value: part });
      continue;
    }
    requireValue(!fieldsSeen.has(k), label + " 重复，一次只能导入一张卡");
    fieldsSeen.add(k);
    const list = splitTags(value.replaceAll("、", ","));
    let v = value;
    if (k === "type")
      v = choice(value.replace(/卡$/u, ""), ["角色", "事件", "场地"], label);
    if (k === "sticker") v = choice(value, ["是", "否"], label) === "是";
    if (k === "star") {
      const stars = value.replace(/星$/u, "");
      v = /^[1-6]$/u.test(stars)
        ? Number(stars)
        : /^★{1,6}$/u.test(value)
          ? value.length
          : lookup(
              cfg.levels.map((l, i) => [i + 1, l.name]),
              value,
              "稀有度",
            );
    }
    if (["atk", "hp"].includes(k))
      v = integer(value, k === "atk" ? 0 : 1, 999, label);
    if (k === "weight") {
      v = Number(value);
      requireValue(v > 0 && v <= 10000, "权重必须大于 0 且不超过 10000");
    }
    if (k === "tags" || k === "series") v = list.map((n) => term(k, n));
    if (k === "words") v = list;
    if (k === "ways")
      v = [
        ...new Set(
          list.map((n) => {
            const way = wayLabels.find(
              ([id, label]) => id === n || label === n,
            );
            requireValue(way, "获取方式「" + n + "」无法识别");
            return way[0];
          }),
        ),
      ];
    if (k === "pools")
      v = list.map((n) =>
        n === "常驻池" ? "" : lookup(opts("pools"), n, "卡池"),
      );
    if (k === "dlc") v = lookup(opts("dlc"), value, "DLC");
    if (Array.isArray(v)) requireValue(v.length, "请填写至少一项");
    card[k] = v;
    changes.push(
      k === "words"
        ? label + "（" + v.length + " 个）\n" + v.join("\n")
        : label + "　" + value,
    );
  }
  requireValue(changes.length || pending.length, "请先填写卡牌内容");
  if (fieldsSeen.has("sticker"))
    requireValue(card.type === "事件", "贴纸类事件仅适用于事件卡");
  if (card.type !== "角色") {
    requireValue(
      !fieldsSeen.has("atk") && !fieldsSeen.has("hp"),
      "场地和事件请留空攻击力与生命值",
    );
    delete card.atk;
    delete card.hp;
  }
  if (
    card.type !== original.type &&
    original.effects?.length &&
    !(pending.length && replace)
  )
    requireValue(
      false,
      "更改卡牌类型前请先在表单检查旧技能，或导入新技能并勾选替换",
    );
  if (pending.length && replace) card.effects = [];
  card.effects ??= [];
  function readEffect(value) {
    const [when, op, target, ...args] = regularizeEffect(value)
      .split(/[|｜]/u)
      .map((s) => s.trim());
    requireValue(
      when && op && target,
      "请按「触发｜效果｜目标｜数值=2」填写技能效果",
    );
    choice(when, engine.triggers, "触发");
    choice(op, engine.effects, "效果");
    choice(target, engine.targets, "目标");
    const e = {
      when,
      op,
      target,
      order: "全部",
      count: 1,
      value: 0,
      span: 1,
      threshold: 1,
      round: 0,
      limit: when.startsWith("每回合首次") ? 0 : 1,
      chance: 100,
      duration: "立即",
      star: 0,
    };
    const nums = {
      数值: ["value", -10000, 10000],
      数量: ["count", 1, 100],
      概率: ["chance", 0, 100],
      每场上限: ["limit", 0, 1000],
      时长: ["span", 1, 1000],
      回合: ["round", 0, 1000],
      阈值: ["threshold", 0, 10000],
      目标星级: ["star", 1, 6],
    };
    const seen = new Set();
    for (const part of args) {
      const m = part.match(/^([^=＝]+)[=＝](.+)$/u);
      requireValue(m, "参数请用「名称=值」，例如「数值=-2」");
      const key = m[1].trim(),
        val = m[2].trim();
      requireValue(val && !seen.has(key), "参数为空或重复「" + key + "」");
      seen.add(key);
      if (Object.hasOwn(nums, key)) {
        const [attr, min, max] = nums[key];
        e[attr] = integer(
          key === "概率" ? val.replace(/[%％]$/u, "") : val,
          min,
          max,
          key,
        );
      } else if (key === "持续")
        e.duration = choice(
          val === "永久" ? "整场" : val,
          engine.durations,
          key,
        );
      else if (key === "选择") e.order = choice(val, engine.orders, key);
      else if (key === "登场标签") {
        requireValue(
          /[友敌]方登场$/u.test(when),
          "登场标签需要搭配友方或敌方登场",
        );
        e.triggerTag = term("tags", val);
      } else if (key === "任选标签") {
        requireValue(op === "生成卡牌", "任选标签仅用于生成卡牌");
        e.anyTags = [
          ...new Set(
            splitTags(val.replaceAll("、", ",")).map((t) => term("tags", t)),
          ),
        ];
        requireValue(e.anyTags.length, "请填写任选标签");
      } else if (key === "目标标签") e.tag = term("tags", val);
      else if (key === "目标系列") e.series = term("series", val);
      else if (key === "目标卡名") e.name = val;
      else if (key === "目标类型")
        e.type = choice(val, ["角色", "场地", "事件"], key);
      else if (key === "衍生随从")
        e.token = lookup(options(cfg.battle.tokens), val, key);
      else if (key === "反制效果") e.counter = choice(val, engine.effects, key);
      else if (["己方存在", "敌方存在", "双方存在"].includes(key)) {
        requireValue(!e.presence, "只能设置一个在场条件");
        e.presence = key.slice(0, 2);
        e.presenceName = val;
      } else if (Object.hasOwn(engine.v2.fields, key)) {
        const spec = engine.v2.fields[key];
        e.v ??= {};
        e.v[key] =
          spec === "状态"
            ? lookup(options(cfg.battle.statuses), val, key)
            : spec === "标签"
              ? term("tags", val)
              : spec === "系列"
                ? term("series", val)
                : spec === "文本"
                  ? val
                  : Array.isArray(spec) && typeof spec[0] === "number"
                    ? integer(val, spec[0], spec[1], key)
                    : choice(val, spec, key);
      } else requireValue(false, "未知参数「" + key + "」");
    }
    requireValue(
      !effects[op][1] ||
        seen.has("数值") ||
        !!e.v?.公式 ||
        engine.v2.ops.includes(op),
      op + " 需要填写「数值=…」",
    );
    if (["召唤", "变形"].includes(op))
      requireValue(e.token, "需要指定已有的「衍生随从=名称」");
    if (
      !e.v?.公式 &&
      ["召唤", "抽牌", "复活", "检索", "额外攻击", "回收"].includes(op)
    )
      requireValue(e.value >= 1 && e.value <= 50, "数值请填 1 到 50");
    requireValue(
      !seen.has("数量") || e.order !== "全部",
      "限制目标数量时，请指定选择方式，例如「选择=随机」",
    );
    if (seen.has("衍生随从"))
      requireValue(
        ["召唤", "变形"].includes(op),
        "只有召唤和变形可以指定衍生随从",
      );
    if (seen.has("反制效果")) requireValue(op === "反制", "请将效果设为反制");
    if (seen.has("时长"))
      requireValue(
        ["指定回合数", "指定次数"].includes(e.duration),
        "时长需要搭配持续=指定回合数或指定次数",
      );
    if (seen.has("数值") || e.v?.公式)
      requireValue(effects[op][1], "该效果无需填写数值");
    if (e.when === "战斗开始") requireValue(!e.round, "战斗开始不能指定回合");
    checkV2(e, card, requireValue);
    const probe = copy(e),
      block = document.createElement("div");
    effectEditor(block, probe, card, engine, () => {});
    requireValue(
      probe.target === target && probe.when === when,
      "该卡牌类型、触发或目标与效果不兼容",
    );
    if (e.duration === "来源存活")
      requireValue(card.type === "角色", "来源存活只适用于角色卡");
    if (e.order !== "全部")
      requireValue(
        [...block.querySelectorAll("select")].some(
          (n) => n.getAttribute("aria-label") === "怎么选随从？",
        ),
        "该目标不能设置选择顺序",
      );
    if (!["立即", "下一回合"].includes(e.duration))
      requireValue(
        block.querySelector('[aria-label="效果保持多久？"]'),
        "此效果仅支持立即或下一回合执行",
      );
    if (
      e.target.endsWith("玩家") &&
      !["生成卡牌", "检索", "复活", "回收"].includes(op)
    )
      requireValue(
        ![...seen].some((key) => key.startsWith("目标")),
        "该玩家效果不能设置随从筛选，登场事件请用登场标签",
      );
    changes.push("　" + block.querySelector(".effect-preview").textContent);
    return e;
  }
  for (const { skillName, skillId, skillDesc, line: start, rows } of pending) {
    line = start;
    requireValue(rows.length, "技能缺少技能效果");
    changes.push("【" + (skillName || "未命名技能") + "】" + skillDesc);
    for (const row of rows) {
      line = row.line;
      requireValue(card.effects.length < 64, "一张卡最多包含 64 条效果");
      card.effects.push({
        ...readEffect(row.value),
        skillId,
        skillName,
        skillDesc,
      });
    }
  }
  requireValue(card.effects.length <= 64, "一张卡最多包含 64 条效果");
  if (added.length) changes.push("保存时新建　" + added.join("、"));
  return { card, changes };
}
function openCardImport(original, onApply, tokenMode = false) {
  const template = tokenMode ? tokenTemplate : cardTemplate;
  const dialog = el(main, "dialog");
  dialog.style.cssText =
    "width:min(780px,94vw);max-height:90vh;border:1px solid #dedbe2;border-radius:16px;padding:24px;color:inherit";
  dialog.onclose = () => dialog.remove();
  el(dialog, "h2", tokenMode ? "粘贴衍生随从属性" : "粘贴文本填卡");
  el(
    dialog,
    "p",
    tokenMode
      ? "每次填写一个衍生随从。支持攻血、战斗标签和多条技能。空行保留原值，图片保持不变。"
      : "一次填一张。每行一个字段，留空沿用原值。系列、战斗标签和获取方式等列表会整项替换，图片保持不变。",
  );
  const help = el(dialog, "details");
  el(help, "summary", "查看技能写法和可用选项");
  el(
    help,
    "p",
    "每条效果写一行。前三项依次为触发、效果、目标，后续参数按需填写。一个技能可写多行效果，另起技能请再写技能名称。",
  );
  const guide = el(
    help,
    "pre",
    [
      sampleEffects,
      "技能效果：登场时｜沉默｜敌方随从｜选择=稀有度最高｜数量=1",
      "技能效果：登场时｜持续光环｜其他己方随从｜目标标签=武官｜数值=2｜持续=来源存活",
      "触发　" + state.engine.triggers.join("、"),
      "效果　" + state.engine.effects.filter((v) => v !== "免疫").join("、"),
      "目标　" + state.engine.targets.join("、"),
      "选择　" + state.engine.orders.join("、"),
      "持续　" + state.engine.durations.join("、"),
      "战斗 V2　" + Object.keys(state.engine.v2.fields).join("、"),
      "可选参数　数值、数量、选择、持续、时长、概率、技能概率、失败概率增量、最大概率、成功后重置、仅自身存活、每场上限、回合、阈值、登场标签、目标标签、目标星级、目标类型、目标系列、目标卡名、己方存在、敌方存在、双方存在、衍生随从、反制效果",
      ...(tokenMode
        ? []
        : [
            "获取方式　" + wayLabels.map(([v]) => v).join("、"),
            "其他字段　卡池、DLC、抽卡权重、内部备注",
          ]),
      "默认选择全部。指定顺序后默认选 1 名。每场上限默认 1，每回合首次类默认 0（不限）。整场表示本场永久。",
    ].join("\n\n"),
  );
  guide.style.overflowWrap = "anywhere";
  const bar = box(dialog, "bar"),
    input = el(dialog, "textarea");
  input.setAttribute("aria-label", "完整卡牌文本");
  input.style.cssText = "width:100%;height:30vh;resize:vertical;margin-top:8px";
  input.placeholder = "把完整文本粘贴到这里，或点击「填入空白模板」。";
  input.onpaste = (ev) => ev.stopPropagation();
  const settings = { replace: false };
  const replace = field(
    dialog,
    settings,
    "replace",
    "替换原有技能（默认追加）",
    "checkbox",
    reset,
  );
  if (!original.effects?.length) replace.parentElement.style.display = "none";
  const actions = box(dialog, "bar");
  const output = el(dialog, "pre");
  output.style.cssText =
    "background:#f7f5f2;padding:12px;border-radius:10px;overflow-wrap:anywhere";
  let result;
  function reset() {
    result = null;
    apply.hidden = true;
    output.hidden = true;
  }
  input.oninput = reset;
  btn(bar, "填入空白模板", () => {
    if (input.value.trim() && !confirm("用模板替换文本框中的内容吗？")) return;
    input.value = template;
    reset();
    input.focus();
  });
  btn(bar, "复制模板", async () => {
    reset();
    await navigator.clipboard.writeText(template);
    output.hidden = false;
    output.textContent = "模板已复制";
    output.className = "";
  });
  btn(bar, "插入文武联动示例", () => {
    input.value =
      input.value.replace(/技能效果[：:]\s*$/u, "").trimEnd() +
      "\n" +
      sampleEffects;
    reset();
    input.scrollTop = input.scrollHeight;
  });
  btn(
    actions,
    "预览解析结果",
    () => {
      reset();
      output.hidden = false;
      try {
        result = parseCardText(
          input.value,
          original,
          settings.replace,
          tokenMode,
        );
        output.className = "";
        output.textContent = result.changes.join("\n");
        apply.hidden = false;
      } catch (error) {
        output.className = "danger";
        output.textContent = error.message;
      }
    },
    true,
  );
  const apply = btn(
    actions,
    "填入表单",
    async () => {
      if (!result) return;
      const next = result.card;
      dialog.close();
      await onApply(next);
    },
    true,
  );
  btn(actions, "取消", () => dialog.close());
  reset();
  dialog.showModal();
  input.focus();
}
function edit(original, imported = false) {
  const context = { s, test };
  let saving = Promise.resolve();
  let a = copy(original),
    key = "draft:" + test + ":" + s + ":" + (a.id || "new"),
    draft = localStorage.getItem(key);
  main.replaceChildren();
  el(
    main,
    "h2",
    a.id ? "修订 · " + (state.numbers?.[a.id] || "草稿") : "新建卡牌",
  );
  let split = box(main, "split"),
    form = section(split),
    right = section(split, "卡面预览");
  right.className = "sticky";
  const display = { battle: false };
  field(right, display, "battle", "预览战斗版", "checkbox", () => preview());
  let img = el(right, "img", "", "preview"),
    warn = el(right, "p", "", "danger"),
    seq = 0,
    delay;
  function change() {
    localStorage.setItem(key, JSON.stringify(a));
    clearTimeout(delay);
    delay = setTimeout(() => {
      saving = saving
        .catch(() => {})
        .then(() => api("draft", { ...context, card: a }));
      if (img.isConnected) preview();
    }, 260);
  }
  async function preview() {
    let n = ++seq;
    let data = await api("preview", { card: a, battle: display.battle });
    if (n === seq) img.src = "data:image/png;base64," + data;
    warn.textContent = (a.ways.includes("发现") ? a.words : [])
      .filter(
        (w) =>
          w.length < 2 ||
          Object.values(state.cards).some(
            (b) => b.id !== a.id && b.words.includes(w),
          ),
      )
      .map((w) => "短词或冲突：" + w)
      .join("，");
  }
  btn(form, "粘贴文本填卡", () => {
    for (const input of form.querySelectorAll(".term-picker input"))
      input.finishTerm();
    openCardImport(a, async (next) => {
      clearTimeout(delay);
      await saving.catch(() => {});
      if (!form.isConnected) return;
      edit(next, true);
      note("已填入表单，核对后再保存。");
    });
  });
  if (draft) btn(form, "恢复自动暂存", () => edit(JSON.parse(draft)));
  else
    api("resume", { ...context, card: a }).then((row) => {
      if (row && form.isConnected) btn(form, "恢复上次暂存", () => edit(row));
    });
  btn(form, "撤销本次修改", () => edit(state.cards[a.id] || blank()));
  async function store(status, again = false) {
    if (status === "回收站" && !confirm("将草稿移入回收站？")) return;
    for (const input of form.querySelectorAll(".term-picker input"))
      input.finishTerm();
    clearTimeout(delay);
    await saving;
    const clean = await saveTerms(a, context);
    let saved = await api("save", {
      ...context,
      card: { ...clean, state: status },
    });
    localStorage.removeItem(key);
    note(
      saved.displayCode
        ? "保存成功 · " + saved.displayCode
        : "已保存草稿，发布后分配编号",
    );
    await go("卡库");
    if (again) edit(blank());
  }
  let bar = box(form, "bar");
  btn(bar, "保存", () => store(a.state), true);
  btn(bar, "保存并发布", () => store("发布"));
  if (!a.published) {
    btn(bar, "存为草稿", () => store("草稿"));
    btn(bar, "存草稿并新建", () => store("草稿", true));
  }
  btn(bar, "复制为新卡", () => {
    let b = { ...a, state: "草稿", announce: "" };
    for (let k of ["id", "rev", "published", "num"]) delete b[k];
    edit(b);
  });
  fields(
    form,
    a,
    [
      ["type", "卡牌类型", ["角色", "场地", "事件"]],
      ["name", "卡名"],
      ["star", "稀有度", cfg.levels.map((l, i) => [i + 1, l.name])],
      ["source", "来源"],
    ],
    change,
  );
  termPicker(form, a, "series", change, form);
  el(form, "small", "新增系列和标签在保存卡牌或草稿时写入当前分区。");
  let battleBox = section(form, "对战设置");
  function battleForm() {
    battleBox.replaceChildren();
    if (a.type === "事件")
      field(battleBox, a, "sticker", "贴纸类事件", "checkbox", change);
    combatFields(battleBox, a, change, form);
  }
  battleForm();
  let starInput = form.querySelectorAll("select")[1];
  starInput.oninput = () => {
    a.star = Number(starInput.value);
    change();
    battleForm();
  };
  let typeInput = form.querySelector("select");
  let typeChange = typeInput.oninput;
  typeInput.oninput = () => {
    typeChange();
    battleForm();
  };
  async function art(f) {
    a.art = await upload(f);
    change();
  }
  file(form, "原图 · 可拖入或粘贴", art);
  form.ondragover = (e) => e.preventDefault();
  form.ondrop = (e) => {
    e.preventDefault();
    if (e.dataTransfer.files[0]) art(e.dataTransfer.files[0]);
  };
  document.onpaste = (e) => {
    if (e.clipboardData.files[0]) art(e.clipboardData.files[0]);
  };
  let controls = fields(
    form,
    a,
    [
      ["zoom", "缩放 %", "number"],
      ["panX", "水平 %", "number"],
      ["panY", "垂直 %", "number"],
      ["fullCrop", "普通卡启用裁切和平移（默认保留全图）", "checkbox"],
    ],
    change,
  );
  let start;
  img.draggable = false;
  img.onpointerdown = (e) => {
    if (!a.fullCrop || a.star === 6) return;
    start = [e.clientX, e.clientY, a.panX, a.panY];
    img.setPointerCapture(e.pointerId);
  };
  img.onpointermove = (e) => {
    if (!start) return;
    let inputs = controls.querySelectorAll("input");
    for (let j of [0, 1]) {
      inputs[j + 1].value = Math.min(
        100,
        Math.max(
          0,
          Math.round(
            start[j + 2] - (e[["clientX", "clientY"][j]] - start[j]) * 0.5,
          ),
        ),
      );
      inputs[j + 1].oninput();
    }
  };
  img.onpointerup = img.onpointercancel = () => (start = null);
  field(form, a, "desc", "背景描述", "area", change);
  field(
    form,
    a,
    "dlc",
    "所属 DLC（选填）",
    [["", "不属于任何扩展包"], ...opts("dlc")],
    change,
  );
  field(
    form,
    a,
    "consent",
    "已获得群友本人同意（群友系列必选）",
    "checkbox",
    change,
  );
  acquisition(form, a, change);
  fields(
    form,
    a,
    [
      ["line", "普通获得文案", "area"],
      ["memo", "内部备注", "area"],
      ["announce", "发布公告 · 留空静默", "area"],
      [
        "state",
        "状态",
        a.published
          ? ["发布", "停用", "归档"]
          : ["草稿", "发布", "停用", "归档", "回收站"],
      ],
      ["start", "发布时间 · 留空立即", "datetime-local"],
      ["end", "截止时间", "datetime-local"],
    ],
    change,
  );
  btn(right, "导出高清卡面", async () =>
    download(await api("preview", { card: a }), a.name + ".png"),
  );
  btn(right, "导出战斗版", async () =>
    download(
      await api("preview", { card: a, battle: true }),
      a.name + "-战斗.png",
    ),
  );
  btn(right, "导出原图", async () => {
    if (a.art) download(await api("art", { key: a.art }), a.name + "-原图");
  });
  if (a.id) {
    el(
      form,
      "p",
      "首获记录　" +
        (state.found[a.id]
          ? Object.values(state.found[a.id]).slice(-3).join(" · ")
          : "暂无"),
    );
    btn(form, "历史版本", async () => {
      let rows = await api("history", { id: a.id });
      for (let r of rows)
        btn(form, "载入 v" + r.rev + " · " + r.updated, () =>
          edit({ ...r, rev: state.cards[a.id].rev }),
        );
    });
  }
  if (imported) change();
  else preview();
}
async function gallery() {
  const area = box(main, "grid");
  const names =
    "卡牌包首页 系列收藏册 通用卡背 旧版起点 旧版黑化 旧版白化 旧版黄化 旧版红化 旧版奇点 系列封面 抽卡结果 交换契约 成就册 收藏排行榜 战斗卡组 胜利 失败 平局 竞技场 无尽之塔 卡牌市场".split(
      " ",
    );
  const data = await api("resources");
  data.forEach((v, i) => {
    const a = el(area, "article"),
      pic = el(a, "img");
    pic.src = "data:image/webp;base64," + v;
    el(a, "strong", String(i + 1).padStart(2, "0") + "　" + names[i]);
    btn(a, "查看", () => showFullImage(pic));
  });
}
function layout() {
  let split = box(main, "split"),
    form = section(split, "模板设置"),
    right = section(split, "卡面预览");
  right.className = "sticky";
  let l = cfg.fullArt,
    selection = { id: "", star: 5, battle: false },
    img = el(right, "img", "", "preview"),
    seq = 0,
    delay;
  async function render() {
    let n = ++seq;
    let data = await api("preview", {
      battle: selection.battle,
      code: selection.id ? state.numbers?.[selection.id] || "" : "001",
      badge: cfg.first,
      card: state.cards[selection.id] || {
        ...blank(),
        name: "卡名占位",
        desc: "描述占位",
        star: selection.star,
      },
      cfg,
    });
    if (n === seq) img.src = "data:image/png;base64," + data;
  }
  function update() {
    clearTimeout(delay);
    delay = setTimeout(render, 300);
  }
  field(
    right,
    selection,
    "id",
    "预览对象",
    [["", "空白占位"], ...opts("cards")],
    update,
  );
  field(
    right,
    selection,
    "star",
    "占位星级",
    cfg.levels.map((l, i) => [i + 1, l.name]),
    update,
  );
  field(right, selection, "battle", "预览战斗版", "checkbox", update);
  el(right, "small", "正式卡显示统一编号，空白占位的 001 和徽章仅作示例。");
  if (!l) {
    el(form, "p", "请重启卡牌管理服务以载入新版模板。");
    return;
  }
  btn(form, "应用全库", apply, true);
  el(
    form,
    "p",
    "一张原图生成收藏版和战斗版。更改模板只影响后续渲染，不改原图和库存。",
  );
  for (const [heading, descriptors] of [
    [
      "普通卡 · 竖版",
      [
        ["width", "宽度 760–1800"],
        ["height", "高度 1100–2600"],
      ],
    ],
    [
      "奇点 · 横版",
      [
        ["wideWidth", "宽度 1280–2600"],
        ["wideHeight", "高度 840–1800"],
        ["iridescent", "静态虹彩描边", "checkbox"],
      ],
    ],
    [
      "卡面排版",
      [
        ["radius", "圆角 0–90"],
        ["edge", "描边 2–14"],
        ["opacity", "渐变深度 170–255"],
        ["titleSize", "卡名字号 40–84"],
        ["bodySize", "正文字号 26–44"],
        ["font", "正文字体", ["微软雅黑", "中宋", "楷体"]],
        ["badges", "显示收藏徽章", "checkbox"],
      ],
    ],
    [
      "横版界面与输出",
      [
        ["screen", "画布基准宽度 1920–3600"],
        ["compression", "PNG 无损压缩等级 0–9"],
      ],
    ],
  ]) {
    el(form, "h3", heading);
    fields(
      form,
      l,
      descriptors.map(([key, label, t]) => [key, label, t || "number"]),
      update,
    );
  }
  fields(
    form,
    cfg.sheet,
    [
      ["bg", "背景", "color"],
      ["ink", "正文", "color"],
      ["accent", "装饰", "color"],
      ["size", "界面字号 18–44", "number"],
    ],
    update,
  );
  fields(
    form,
    cfg,
    [
      ["first", "首次抽取徽章"],
      ["secret", "首次发现徽章"],
    ],
    update,
  );
  file(form, "留白背景图（可选）", async (f) => {
    cfg.layout.template = await upload(f);
    update();
  });
  btn(form, "恢复自动留白", () => {
    cfg.layout.template = "";
    update();
  });
  render();
}
function numbers(p, o, k, n) {
  let b = { v: o[k].join(" ") };
  field(
    p,
    b,
    "v",
    n,
    "text",
    () =>
      (o[k] = b.v
        .trim()
        .split(/[,，\s]+/)
        .map(Number)),
  );
}
function rarity() {
  btn(main, "保存设置", apply, true);
  el(
    main,
    "p",
    "内部等级固定为 1 至 6。保底填 0 表示关闭，限额填 0 表示不限。",
  );
  cfg.levels.forEach((l, i) => {
    const part = section(main, l.name + " · 内部等级 " + (i + 1));
    file(part, "留白背景图 · 可选", async (f) => {
      l.template = await upload(f);
      note("已上传，保存设置后应用");
    });
    btn(part, "恢复全局底图", () => {
      l.template = "";
      note("保存设置后应用");
    });
    fields(part, l, [
      ["name", "显示名"],
      ["color", "卡面描边颜色", "color"],

      ["line", "获得演出文案"],
      ["bg", "独立背景色（可空）"],
      ["chance", "基础概率 %", "number"],
      ["pity", "第几抽保底", "number"],
      ["limit", "每日交易上限", "number"],
    ]);
  });
  numbers(main, cfg, "weights", "持有 / 未持有 / 系列已解锁权重");
  btn(main, "保存设置", apply, true);
}
function rules() {
  let a = section(main, "功能开关");
  for (let k in cfg.switches) field(a, cfg.switches, k, k, "checkbox");
  fields(
    section(main, "次数与显示"),
    cfg,
    [
      ["daily", "每日临时"],
      ["streak", "连续天数"],
      ["extra", "活跃额外"],
      ["new", "新人永久"],
      ["cap", "四榜每日上限"],
      ["offset", "UTC 时差"],
      ["reset", "刷新小时"],
      ["minutes", "交易有效分钟"],
      ["page", "每页 1–12"],
      ["maximum", "单次抽卡上限 ≤200"],
      ["target", "制作目标"],
    ].map(([k, n]) => [k, n, "number"]),
  );
  for (let [k, n] of [
    ["regular", "前三榜 1–5 名"],
    ["leisure", "闲人榜 1–5 名"],
    ["tiers", "系列奖励 · 1、6、11、21、31、51、101 张起"],
    ["types", "三类目标"],
    ["stars", "六级目标"],
  ])
    numbers(main, cfg, k, n);
  fields(main, cfg, [
    ["first", "首现标识"],
    ["secret", "秘藏标识"],
    ["lines", "通用发现文案 · 每行一条", "area"],
  ]);
  btn(main, "保存设置", apply, true);
}
function sectionMenu(saveLabel) {
  const save = btn(main, saveLabel, apply, true);
  save.classList.add("top-save");
  const nav = box(main, "section-menu");
  nav.addEventListener("click", (event) => {
    if (event.target.tagName !== "BUTTON") return;
    nav.querySelector(".current")?.classList.remove("current");
    event.target.classList.add("current");
  });
  return nav;
}
const rewardDrafts = new WeakMap();
function rewardEditor(parent, code) {
  const panel = section(parent, "奖励卡清单");
  const cards = Object.entries(state.cards);
  const number = (id) => state.numbers?.[id] || state.cards[id]?.num;
  const label = (id) => (number(id) ? "#" + number(id) : state.cards[id]?.name);
  const bar = box(panel, "bar");
  const pick = field(bar, {}, "id", "选卡追加", [
    ["", "请选择"],
    ...cards.map(([id, c]) => [
      id,
      c.name +
        " · " +
        label(id) +
        (c.ways.includes("活动") ? "" : "（未开活动）"),
    ]),
  ]);
  btn(bar, "添加一张", () => {
    if (!pick.value) return;
    input.value = [input.value.trim(), label(pick.value)]
      .filter(Boolean)
      .join("\n");
    input.oninput();
  });
  const initial = code.rewardCards ?? (code.card ? [code.card] : []);
  const input = field(
    panel,
    { text: rewardDrafts.get(code)?.text ?? initial.map(label).join("\n") },
    "text",
    "粘贴卡名或图鉴编号",
    "area",
    () => parse(true),
  );
  input.rows = 5;
  input.placeholder = "每行一张，或用中英文逗号分隔。例如 001，002，002";
  el(
    panel,
    "small",
    "重复填写同一张会发多份。留空只发抽数。奖励卡需已发布并允许活动获取，整份清单只计一次兑换。",
  );
  const status = el(panel, "p");
  const summary = el(panel, "div", "", "bar");
  function parse(update) {
    const ids = [],
      errors = [];
    for (const line of input.value.split(/\r?\n/)) {
      const raw = line.trim();
      if (!raw) continue;
      const parts = cards.some(([, c]) => c.name === raw)
        ? [raw]
        : raw.split(/[,，、；;\t]/u);
      for (const value of parts) {
        const word = value.trim();
        if (!word) continue;
        const num = word.replace(/^#/, "");
        const exact = word.startsWith("#")
          ? []
          : cards.filter(([, c]) => c.name === word);
        const matches = exact.length
          ? exact
          : cards.filter(
              ([id, c]) =>
                /^\d+$/.test(num) &&
                (Number(state.numbers?.[id]) === Number(num) || c.num === num),
            );
        if (matches.length !== 1) {
          errors.push(
            word + (matches.length ? " 重名，请用 #编号" : " 未找到"),
          );
        } else ids.push(matches[0][0]);
      }
    }
    const counts = new Map();
    for (const id of ids) counts.set(id, (counts.get(id) || 0) + 1);
    summary.replaceChildren();
    const unavailable = [];
    for (const [id, n] of counts) {
      const c = state.cards[id];
      if (c.state !== "发布" || !c.ways.includes("活动"))
        unavailable.push(c.name);
      el(summary, "span", c.name + " ×" + n, "tag");
    }
    status.textContent = errors.length
      ? errors.join("、")
      : "共 " +
        counts.size +
        " 种，" +
        ids.length +
        " 张" +
        (unavailable.length
          ? "。尚未发布或未开放活动获取，暂无法兑换：" + unavailable.join("、")
          : "");
    status.className = errors.length || unavailable.length ? "danger" : "guide";
    if (update) {
      rewardDrafts.set(code, { text: input.value, error: errors.join("、") });
      if (!errors.length) {
        code.rewardCards = ids;
        delete code.card;
      }
    }
  }
  btn(bar, "复制奖励清单", async () => {
    await navigator.clipboard.writeText(input.value);
    note("已复制奖励清单");
  });
  parse(false);
}
function collections() {
  let nav = sectionMenu("保存所有分组"),
    body = box(main);
  function display(k) {
    body.replaceChildren();
    let data = cfg[k],
      obj = { id: Object.keys(data)[0] || "" },
      editBox;
    let selector = field(body, obj, "id", groups[k], opts(k), () => draw());
    btn(body, "新增" + groups[k], () => {
      obj.id = crypto.randomUUID();
      data[obj.id] = {
        name: "",
        enabled: true,
        amount: k === "series" ? -1 : 0,
        per: 1,
        total: 0,
        count: k === "milestones" ? 1 : true,
        time: "00:00",
        regular: true,
        抽卡: true,
        发现: true,
        reward: true,
        honor: true,
      };
      el(selector, "option", "新建").value = obj.id;
      selector.value = obj.id;
      draw();
    });
    editBox = section(body);
    function draw() {
      editBox.replaceChildren();
      let a = data[obj.id];
      if (!a) return;
      let name = field(
        editBox,
        a,
        "name",
        k === "codes" ? "兑换码" : "名称",
        "text",
        (i) => (selector.selectedOptions[0].textContent = i.value),
      );
      field(editBox, a, "enabled", "启用", "checkbox");
      if (k === "series") {
        for (let [key, n] of [
          ["friend", "群友系列 · 无集齐奖项"],
          ["growing", "持续扩充"],
          ["reward", "集齐奖励"],
          ["honor", "荣誉"],
          ["count", "计入里程碑"],
          ["抽卡", "允许随机"],
          ["发现", "允许发现"],
        ])
          field(editBox, a, key, n, "checkbox");
        file(editBox, "系列封面", async (f) => {
          a.cover = await upload(f);
          note("已上传，保存后生效");
        });
      }
      if (k === "dlc") field(editBox, a, "regular", "加入常驻", "checkbox");
      if (k === "pools") field(editBox, a, "hidden", "隐藏池", "checkbox");
      if (["series", "dlc", "pools", "milestones"].includes(k))
        field(editBox, a, "desc", "介绍", "area");
      if (["pools", "codes", "dlc"].includes(k))
        fields(editBox, a, [
          ["start", "开始", "datetime-local"],
          ["end", "结束", "datetime-local"],
        ]);
      if (k === "holidays")
        fields(editBox, a, [
          ["when", "日期 · 01-01 / 农01-01 / 2027-01-01 / 清明"],
          ["time", "发放时间", "time"],
          ["line", "祝词", "area"],
          ["pool", "当日专属池", ["", ...opts("pools")]],
          ["announce", "群公告", "checkbox"],
        ]);
      if (["milestones", "series"].includes(k))
        field(editBox, a, "card", "可选奖励卡 · 须开放对应获取方式", [
          "",
          ...opts("cards"),
        ]);
      if (k === "milestones") field(editBox, a, "count", "累计种类", "number");
      if (k === "codes") {
        btn(editBox, "生成随机码", () => {
          name.value = crypto.randomUUID().replaceAll("-", "").slice(0, 16);
          name.oninput();
        });
        fields(editBox, a, [
          ["total", "人数上限 · 0 不限", "number"],
          ["per", "每人次数", "number"],

          ["line", "成功文案"],
        ]);
        btn(editBox, "复制兑换码", async () => {
          await navigator.clipboard.writeText(a.name);
          note("已复制兑换码");
        });
        rewardEditor(editBox, a);
      }
      if (["milestones", "series", "codes", "holidays"].includes(k))
        field(
          editBox,
          a,
          "amount",
          "奖励永久抽数" + (k === "series" ? " · -1 按规模" : ""),
          "number",
        );
      if (["holidays", "codes"].includes(k))
        btn(editBox, "删除", () => {
          if (confirm("确认删除？")) {
            delete data[obj.id];
            display(k);
          }
        });
      btn(editBox, "保存所有分组", apply, true);
    }
    draw();
  }
  for (let k in groups) btn(nav, groups[k], () => display(k));
  nav.firstElementChild.classList.add("current");
  display("series");
}
function players() {
  let a = section(main, "按平台 ID 或昵称查找"),
    o = {
      q: "",
      user: "",
      action: "调整抽数",
      amount: 0,
      reason: "",
      pity: [0, 0, 0, 0, 0, 0],
      card: "",
    };
  field(a, o, "q", "搜索", "text", () => show());
  let list = box(a, "bar"),
    details = section(main, "玩家详情");
  function show() {
    list.replaceChildren();
    for (let u of state.users
      .filter((u) => (u.id + u.name).includes(o.q))
      .slice(0, 50))
      btn(list, (u.name || "玩家") + " " + u.id, async () => {
        o.user = u.id;
        id.value = u.id;
        let data = await api("user", { user: u.id });
        details.replaceChildren();
        el(
          details,
          "pre",
          JSON.stringify(
            {
              账户: u,
              库存: data.items.map((x) => ({
                ...x,
                卡名: state.cards[x.c].name,
              })),
              交易: data.trades,
            },
            null,
            2,
          ),
        );
        table(details, await api("logs", { user: u.id }));
      });
  }
  let form = section(a, "人工调整");
  let id = field(form, o, "user", "平台用户 ID");
  fields(form, o, [
    [
      "action",
      "操作",
      [
        "调整抽数",
        "发卡",
        "重试待发奖励",
        "撤回管理发卡",
        "修正保底",
        "封禁",
        "解封",
        "限制交易",
        "恢复交易",
      ],
    ],
    ["amount", "永久次数 · 扣减用负数", "number"],
    ["card", "发放卡牌", ["", ...opts("cards")]],
    ["item", "撤回实例号"],
    ["reason", "操作原因"],
  ]);
  numbers(form, o, "pity", "保底计数 · 起点至奇点");
  btn(
    form,
    "核对并执行",
    async () => {
      if (
        confirm(
          o.user +
            " · " +
            o.action +
            " · " +
            (o.action === "发卡"
              ? state.cards[o.card]?.name
              : o.action === "撤回管理发卡"
                ? o.item +
                  " 将从库存、展示、挂牌及缺卡卡组移除。保留发现与历史奖励。"
                : o.amount) +
            "\n" +
            o.reason,
        )
      ) {
        await api("operate", o);
        await go();
      }
    },
    true,
  );
  show();
}
async function logs() {
  let o = { kind: "", before: 0 };
  field(
    main,
    o,
    "kind",
    "类型",
    [
      "",
      "修订",
      "配置",
      "操作",
      "抽卡",
      "奖励",
      "发现",
      "转出",
      "申请",
      "恢复",
      "分群",
      "战斗",
      "战斗中止",
      "新手保护",
    ],
    () => {
      o.before = 0;
      list.replaceChildren();
      more();
    },
  );
  let list = box(main);
  async function more() {
    let rows = await api("logs", o);
    for (let r of rows) {
      table(list, [r]);
      if (r.kind === "配置")
        btn(list, "载入此版配置并应用", async () => {
          if (confirm("恢复此版本的全部运营设置？")) {
            cfg = r.body.after;
            await apply();
          }
        });
    }
    if (rows.length) o.before = rows.at(-1).id;
    else note("没有更多了");
  }
  btn(main, "更早记录", more);
  await more();
}
function storage() {
  let a = section(main, "群分区"),
    o = {};
  el(
    a,
    "pre",
    Object.entries(state.groups)
      .map(([g, v]) => g + " → " + v)
      .join("\n") || "未指定的群使用共享服务器",
  );
  field(a, o, "name", "新服务器名");
  btn(a, "创建空服务器", async () => {
    s = await api("create", o);
    await go();
  });
  field(a, o, "group", "群号");
  btn(a, "划入当前服务器", async () => {
    if (
      confirm(
        "群 " +
          o.group +
          " 将切换到 " +
          s +
          "。原库存仍留在旧服，不合并。系统会先备份。",
      )
    ) {
      await api("assign", o);
      await go();
    }
  });
  let b = section(main, "完整备份与恢复");
  el(b, "p", "备份包含所有分区与原图。恢复会替换当前环境全部卡牌数据。");
  btn(
    b,
    "生成本地 ZIP",
    async () => {
      note(await api("backup"));
      await go();
    },
    true,
  );
  for (let name of state.backups.slice(0, 40))
    btn(b, name, async () => {
      let v = await api("restore", { name });
      if (
        confirm(
          "校验通过。服务器 " +
            v.servers +
            " · 卡牌 " +
            v.cards +
            " · 玩家 " +
            v.players +
            " · 实例 " +
            v.items +
            "。恢复前自动备份，是否恢复？",
        )
      ) {
        await api("restore", { name, apply: true });
        s = "共享";
        await go();
      }
    });
}
function lab() {
  el(
    main,
    "p",
    "隔离库只在本机运行，不向群聊发送消息。可切换至玩家管理配置试验账号。",
  );
  btn(
    main,
    "复制当前正式卡库至新隔离区",
    async () => {
      s = await api("lab", { test: true, s: test ? "共享" : s });
      test = true;
      await go();
    },
    true,
  );
  if (!test) return;
  btn(main, "清空本区试验玩家与流水", async () => {
    if (confirm("只清除当前隔离分区的玩家、记录和发现数据，保留卡库。")) {
      await api("clear");
      await go();
    }
  });
  let o = { user: "10001", text: "抽卡", n: 10000 },
    a = section(main, "模拟群消息"),
    out = el(a, "pre");
  fields(a, o, [
    ["user", "测试用户"],
    ["text", "群指令或聊天原文"],
  ]);
  btn(
    a,
    "执行",
    async () =>
      (out.textContent = JSON.stringify(await api("run", o), null, 2)),
  );
  field(a, o, "n", "基础概率样本量", "number");
  btn(a, "抽样", async () => {
    let counts = await api("sample", o);
    out.textContent = counts
      .map(
        (n, j) =>
          cfg.levels[j].name +
          "　" +
          n +
          "　" +
          ((100 * n) / o.n).toFixed(3) +
          "%",
      )
      .join("\n");
  });
  let boards = {};
  fields(a, boards, [
    ["pictures", "斗图榜 · ID 用空格分开"],
    ["characters", "字数榜"],
    ["messages", "消息榜"],
    ["leisure", "闲人榜"],
  ]);
  btn(a, "结算四榜", async () => {
    await api("rank", { boards });
    note("测试结算完成");
  });
  btn(a, "检查节日发放", async () => {
    await api("holiday");
    note("检查完成");
  });
}
if (reviewOnly) {
  document.body.className = "lab";
  el(side, "h1", "旧卡平衡");
  el(side, "p", "仅编辑隔离候选库");
  btn(side, "候选卡池", () => balancePanel());
  btn(side, "单卡沙盒", () => { main.replaceChildren(); return manualTrial(); });
  balancePanel();
} else if (trialOnly) {
  main.replaceChildren();
  document.body.className = "lab";
  el(side, "h1", "伊菈 · 平衡试验");
  el(side, "p", "仅在内存运行 · 不连接收藏库");
  manualTrial();
} else go();

function options(data) {
  return Object.entries(data).map(([v, d]) => [v, d.name]);
}
const wayLabels = [
  ["抽卡", "随机抽卡", "玩家可以从下方勾选的卡池抽到这张卡。"],
  [
    "发现",
    "聊天发现",
    "任何途径获得都会刷新本服该卡的发现冷却。本服从未通过关键词发现过的卡，在冷却外首次有效命中必得，此后按概率判定。发现不扣抽数，成功后本人随机冷却 6～12 小时，期间不能发现其他卡。每条消息最多发现一张，优先检查较长的匹配词。",
  ],
  [
    "活动",
    "活动奖励",
    "可作为兑换码或关卡首通奖励。还要在对应活动里选中这张卡。",
  ],
  ["管理员", "管理员发放", "允许你在「玩家管理」里直接把这张卡发给指定玩家。"],
  ["成就", "收藏成就奖励", "可在「系列与活动 → 收藏里程碑」里设为达标奖励。"],
  [
    "系列集齐",
    "集齐系列奖励",
    "可在「系列与活动 → 系列」里设为集齐奖励。加入系列不等于设为奖励。",
  ],
];
function acquisition(form, a, change) {
  const area = section(form, "玩家怎么获得这张卡？");
  area.classList.add("acquisition");
  el(
    area,
    "p",
    "可以多选。勾选只开放获取途径，保存为草稿时不会发卡。",
    "guide",
  );
  const choices = box(area, "choice-grid");
  const feedback = el(area, "p", "", "guide");
  const poolBox = box(area, "subpanel"),
    discovery = box(area, "subpanel");
  function update() {
    poolBox.hidden = !a.ways.includes("抽卡");
    discovery.hidden = !a.ways.includes("发现");
    const warnings = [];
    if (!a.ways.length) warnings.push("发布前至少选一种获取方式。");
    if (!poolBox.hidden && !a.pools.length)
      warnings.push("请为随机抽卡选择至少一个卡池。");
    if (!discovery.hidden && !a.words.length)
      warnings.push("请在下方填写发现关键词。");
    feedback.textContent = warnings.join(" ");
    feedback.hidden = !warnings.length;
  }
  function choice(parent, key, value, title, help) {
    const label = el(parent, "label", "", "choice"),
      input = el(label, "input");
    input.type = "checkbox";
    input.checked = a[key].includes(value);
    input.setAttribute("aria-label", title);
    const desc = box(label);
    el(desc, "strong", title);
    if (help) el(desc, "small", help);
    input.onchange = () => {
      a[key] = input.checked
        ? [...new Set([...a[key], value])]
        : a[key].filter((x) => x !== value);
      update();
      change();
    };
  }
  for (const [key, name, detail] of wayLabels)
    choice(choices, "ways", key, name, detail);
  field(area, a, "commemorative", "纪念卡（所有副本禁止分解）", "checkbox", change);
  el(poolBox, "strong", "从哪个卡池抽到？");
  const poolList = box(poolBox, "choice-grid");
  choice(poolList, "pools", "", "常驻池", "日常抽卡会从这里抽。");
  for (const [id, n] of opts("pools"))
    choice(poolList, "pools", id, n, "指定卡池开放时可抽取。");
  const weight = field(
    poolBox,
    a,
    "weight",
    "同稀有度抽中权重",
    "number",
    change,
  );
  weight.min = "0.01";
  weight.step = "any";
  el(
    poolBox,
    "small",
    "通常填 1。其他条件相同时，填 2 的卡比填 1 的卡容易抽中一倍，不改变稀有度概率。",
  );
  const words = field(
    discovery,
    { w: a.words.join("\n") },
    "w",
    "发现关键词 · 每行一个",
    "area",
    (i) => {
      a.words = i.value
        .split("\n")
        .map((w) => w.trim())
        .filter(Boolean);
      update();
      change();
    },
  );
  words.placeholder = "群聊原文里包含任意一个词就能命中，不需要艾特。";
  btn(discovery, "追加完整卡名", () => {
    words.value = [...new Set([...a.words, a.name.trim()])]
      .filter(Boolean)
      .join("\n");
    words.oninput();
  });
  const test = el(discovery, "small");
  const trial = field(
    discovery,
    {},
    "text",
    "试一句群聊消息（只测文字，不发卡）",
    "text",
    (i) => {
      const hits = a.words.filter((w) => i.value.includes(w));
      test.textContent = hits.length ? "命中 " + hits.join("、") : "没有命中";
    },
  );
  discovery.append(test);
  words.addEventListener("input", () => {
    if (trial.value) trial.oninput();
  });
  field(discovery, a, "discovery", "全服首次发现文案（选填）", "area", change);
  update();
}
const timings = {
  战斗开始: "双方场地生效后，第一回合抽牌前",
  回合开始: "每回合抽牌前",
  回合结束: "每回合攻击结算后",
  打出时: "这张牌被打出时",
  打出卡牌时: "我方打出任意牌时",
  登场时: "这个随从登场时",
  死亡时: "这个随从死亡时",
  友方登场: "我方随从登场时（含自己）",
  每回合首次友方登场: "每回合首个符合条件的己方随从登场时",
  每回合首次敌方登场: "每回合首个符合条件的敌方随从登场时",
  敌方登场: "敌方随从登场时",
  友方死亡: "我方随从死亡时（含自己）",
  敌方死亡: "敌方随从死亡时",
  攻击前: "每回合双方随从攻击前",
  攻击后: "每回合双方随从攻击后",
  生命条件: "我方玩家受伤后，剩余生命不高于指定值时",
};
const passives = ["外卡免疫", "汇总攻击", "相邻光环", "冻结攻变", "共同分摊"];
const effects = {
  外卡免疫: ["免受其他卡的牌效，仍受普攻伤害", "", "自身不受其他卡牌效果影响"],
  汇总攻击: [
    "以其他随从攻击力之和设定攻击",
    "",
    "自身攻击力等于全场其他随从攻击力之和",
  ],
  相邻光环: [
    "强化左右紧邻的友方随从",
    "相邻攻击变化",
    "左右紧邻的友方随从攻击力变化 #",
  ],
  冻结攻变: [
    "冻结攻击增减，期满场地退出",
    "回合数",
    "双方随从攻击力增减无效，# 回合结束后场地退出",
  ],
  共同分摊: [
    "平分双方玩家的伤害与治疗",
    "",
    "双方平分玩家伤害与治疗，余数归原目标",
  ],
  星级召唤: [
    "召唤总星级恰好等于预算的角色",
    "星级预算",
    "为@随机召唤合计 # 星的随从",
  ],
  空白出牌: ["强制打出此角色的无技能副本", "", "@立即打出此角色的无技能副本"],
  无法行动: ["下回合正常抽牌，不能出牌和攻击", "", "@下回合无法出牌或攻击"],
  跳过回合: ["下回合无常规抽牌、出牌和攻击", "", "@跳过下回合"],
  玩家伤害: ["伤害由护盾先抵挡", "伤害点数", "对@造成#点伤害"],
  随从伤害: ["只打场上的随从", "伤害点数", "对@造成#点伤害"],
  百分比伤害: [
    "按目标最大生命计算伤害",
    "最大生命的百分比（%）",
    "对@造成其最大生命#%的伤害",
  ],
  治疗: ["恢复生命，最多回到生命上限", "恢复点数", "为@恢复#点生命"],
  护盾: ["先消耗护盾，再扣生命", "护盾点数", "给@增加#点护盾"],
  减伤: ["每次受伤时少扣固定点数", "每次少受的伤害", "使@每次少受#点伤害"],
  丢弃: ["直接移出战场，忽略免疫，不触发死亡且无法复活", "", "丢弃@"],
  消灭: ["直接消灭随从，可被免疫消灭阻挡", "", "消灭@"],
  攻击变化: [
    "正数提高攻击，负数降低攻击",
    "攻击增减（可填负数）",
    "使@的攻击力变化#点",
  ],
  生命变化: [
    "同时调整当前生命和上限",
    "生命增减（可填负数）",
    "使@的生命和上限变化#点",
  ],
  抽牌: ["从剩余卡组抽牌并自动打出", "抽几张", "让@额外抽#张牌"],
  检索: ["只抽符合下方条件的牌", "最多抽几张", "让@抽取最多#张符合条件的牌"],
  召唤: ["让预设的衍生随从上场", "召唤几个", "为@召唤#个$"],
  复制随从: ["按原始属性在我方召唤复制体", "", "在我方场上复制@"],
  复活: ["让最近阵亡的随从重新上场", "最多复活几个", "为@复活最多#个随从"],
  禁攻: ["随从暂时不能攻击玩家", "", "使@无法攻击"],
  沉默: ["阻止后续特殊牌效，基础属性保留", "", "沉默@"],
  免疫伤害: ["挡住伤害，仍可被直接消灭", "", "使@免疫伤害"],
  免疫消灭: ["挡住直接消灭，仍会受伤、阵亡或被牺牲", "", "使@免疫直接消灭"],
  夺取随从: [
    "将敌方随从转到我方，保留生命和状态，不触发登场或死亡",
    "",
    "将@转为我方随从",
  ],
  免疫: ["旧版，阻止伤害和直接消灭", "", "使@免疫伤害和直接消灭"],
  反制: ["取消对方符合条件的牌效，保留随从", "", "让@反制对方的$"],
  驱散: ["清除目标身上的增益、减益和护盾", "", "清除@身上的状态"],
  变形: ["替换成衍生随从，不触发原随从死亡", "", "将@变为$"],
  牺牲: ["使随从死亡，忽略免疫", "", "牺牲@"],
  回收: [
    "将用过的魔法或阵亡随从放回牌库底",
    "最多回收几张",
    "让@回收最多#张牌",
  ],
  复制牌效: ["重复我方上一次非复制效果", "", "重复我方上一次非复制效果"],
  条件强化: [
    "我方符合条件的随从够多时改变攻击",
    "攻击增减（可填负数）",
    "使@的攻击力变化#点",
  ],
  生命窃取: [
    "攻击造成的实际伤害会治疗己方玩家",
    "",
    "让@攻击时为所属玩家恢复等量生命",
  ],
  额外攻击: ["每回合增加攻击次数", "多攻击几次", "让@额外攻击#次"],
  触发登场: ["再执行登场效果，不重新召唤", "", "再次触发@的登场效果"],
  触发死亡: ["执行死亡效果，随从不会因此死亡", "", "触发@的死亡效果"],
  持续光环: [
    "持续改变符合条件的随从攻击，来源死亡后失效",
    "攻击增减（可填负数）",
    "使@的攻击力变化#点",
  ],
};
const targetText = {
  己方玩家: "我方玩家",
  敌方玩家: "敌方玩家",
  双方玩家: "双方玩家",
  己方随从: "我方随从",
  其他己方随从: "其他己方随从",
  敌方随从: "敌方随从",
  双方随从: "双方随从",
  自身: "自身",
  触发随从: "引发这次效果的随从",
};
const durations = {
  本回合: "只在本回合有效",
  下一回合: "延迟到下一回合开始生效",
  指定回合数: "持续若干回合（含本回合）",
  整场: "持续到战斗结束",
  来源存活: "只在来源随从存活时有效",
  指定次数: "生效若干次后结束",
};
function showFullImage(pic) {
  const dialog = el(main, "dialog");
  const full = el(dialog, "img");
  full.src = pic.src;
  full.alt = pic.alt;
  full.style.cssText = "display:block;max-height:80vh;max-width:80vw";
  btn(dialog, "关闭", () => dialog.close());
  dialog.onclose = () => dialog.remove();
  dialog.showModal();
}
async function tokenPicture(container, token) {
  container.replaceChildren();
  if (!token) return;
  if (!token.art) {
    el(container, "small", "◆　使用通用标记");
    return;
  }
  const status = el(container, "small", "图片加载中…");
  try {
    const data = await api("art", { key: token.art });
    if (!status.isConnected) return;
    const pic = new Image();
    pic.alt = token.name || "衍生随从";
    pic.src =
      "data:image/" +
      (data.startsWith("/9j/")
        ? "jpeg"
        : data.startsWith("UklGR")
          ? "webp"
          : "png") +
      ";base64," +
      data;
    await pic.decode();
    if (!status.isConnected) return;
    status.remove();
    pic.style.cssText = "max-height:220px;max-width:100%;cursor:zoom-in";
    pic.onclick = () => showFullImage(pic);
    container.append(pic);
    btn(container, "查看大图", () => showFullImage(pic));
  } catch (error) {
    status.textContent = "图片无法显示，请重新上传。" + error.message;
  }
}
function effectEditor(block, e, a, engine, changed) {
  setupV2();
  const summary = el(block, "div", "", "effect-preview");
  summary.setAttribute("aria-live", "polite");
  const content = box(block, "effect-content");
  if (!engine.triggers.includes("每回合首次友方登场"))
    el(
      block,
      "small",
      "当前面板服务仍为旧版。请先保存原有工作，关闭管理服务后重新启动「伊菈卡牌包」，再编辑新版牌效。",
      "danger",
    );
  const filters = ["type", "star", "name", "tag", "series"];
  function draw() {
    e.star = Number(e.star || 0);
    const open = content.querySelector(".probability")?.open;
    const showFilter = content.querySelector(".filters")?.open;
    content.replaceChildren();
    const [help, unit, phrase] = effects[e.op];
    const passive = passives.includes(e.op);
    const playerOnly = [
      "星级召唤",
      "空白出牌",
      "无法行动",
      "跳过回合",
      "玩家伤害",
      "反制",
      "抽牌",
      "检索",
      "生成卡牌",
      "复活",
      "召唤",
      "回收",
    ].includes(e.op);
    const both =
      (engine.v2.ops.includes(e.op) &&
        !["生成卡牌", "策略光环", "攻击策略", "强制攻击"].includes(e.op)) ||
      [
        "治疗",
        "护盾",
        "减伤",
        "免疫",
        "免疫伤害",
        "驱散",
        "百分比伤害",
      ].includes(e.op);
    const status =
      ["伤害转移", "施加状态", "攻击策略", "策略光环", "状态免疫"].includes(
        e.op,
      ) ||
      [
        "护盾",
        "减伤",
        "攻击变化",
        "生命变化",
        "禁攻",
        "沉默",
        "免疫",
        "免疫伤害",
        "免疫消灭",
        "反制",
        "条件强化",
        "生命窃取",
        "额外攻击",
        "持续光环",
      ].includes(e.op);
    const triggerOptions = engine.triggers.filter(
      (t) =>
        (t === "常驻") === passive &&
        !(
          (t === "战斗开始" && a.type !== "场地") ||
          (t === "打出时" && a.type === "场地") ||
          (["登场时", "死亡时"].includes(t) && a.type !== "角色")
        ),
    );
    if (!triggerOptions.includes(e.when))
      e.when = passive ? "常驻" : a.type === "场地" ? "战斗开始" : "打出时";
    const entry = /[友敌]方登场$/.test(e.when);
    const firstEntry = e.when.startsWith("每回合首次");
    const targets = engine.targets.filter((t) => {
      if (passive) return t === (e.op === "冻结攻变" ? "双方随从" : "自身");
      if (t === "自身" && (a.type !== "角色" || e.when === "死亡时"))
        return false;
      if (
        t === "触发随从" &&
        e.when !== "登场时" &&
        !entry &&
        !["打出卡牌时", "生命条件", ...engine.v2.events].includes(e.when)
      )
        return false;
      if (t === "其他己方随从" && a.type !== "角色") return false;
      if (e.op === "夺取随从")
        return (
          t === "敌方随从" || (t === "触发随从" && e.when.endsWith("敌方登场"))
        );
      if (["持续光环", "策略光环"].includes(e.op))
        return [
          "己方随从",
          "其他己方随从",
          "敌方随从",
          "双方随从",
          "自身",
        ].includes(t);
      return both || playerOnly === t.endsWith("玩家");
    });
    if (e.op !== "复制牌效" && !targets.includes(e.target))
      e.target = targets[0];
    const individual = ["自身", "触发随从"].includes(e.target);
    const group =
      !passive &&
      !e.target.endsWith("玩家") &&
      !individual &&
      !["持续光环", "策略光环"].includes(e.op) &&
      e.op !== "复制牌效";
    const filtering =
      group ||
      (individual && filters.some((k) => !!e[k])) ||
      [
        "生成卡牌",
        "检索",
        "复活",
        "回收",
        "持续光环",
        "策略光环",
        "条件强化",
      ].includes(e.op);
    const isQuantity = [
      "生成卡牌",
      "抽牌",
      "检索",
      "召唤",
      "复活",
      "回收",
      "额外攻击",
    ].includes(e.op);
    const basic = box(content, "easy-fields");
    function control(p, k, title, type, description = "", rebuild = false) {
      const f = field(p, e, k, title, type, () => {
        if (k === "when") {
          if (e.when === "战斗开始") e.round = 0;
          if (!/[友敌]方登场$/.test(e.when)) delete e.triggerTag;
          if (!firstEntry && e.when.startsWith("每回合首次") && e.limit === 1)
            e.limit = 0;
        }
        if (k === "order" && e.order === "自身") {
          e.target = "自身";
          e.order = "全部";
        }
        if (k === "target" && ["触发随从", "自身"].includes(e.target))
          e.order = "全部";
        if (k === "op") {
          if (e.op !== "生成卡牌") delete e.anyTags;
          if (engine.v2.ops.includes(e.op)) e.value = 0;
          for (const k of [...engine.v2.route, "允许重复", "生成方式"])
            if (e.v && k !== "优先级") delete e.v[k];
          if (e.op === "生成卡牌") {
            e.value = 1;
            if (e.type === "场地") e.type = "";
          }
          if (e.op === "伤害转移") {
            e.duration = a.type === "角色" ? "来源存活" : "整场";
            e.v = {
              ...e.v,
              转移目标: "敌方玩家",
              转移方式: e.v?.公式 ? "动态" : "全部",
            };
          }
          if (e.v && e.op !== "相邻光环") delete e.v.同名相邻改为;
          if (passives.includes(e.op)) {
            Object.assign(e, {
              when: "常驻",
              v: {},
              chance: 100,
              round: 0,
              limit: 1,
              order: "全部",
              duration: "立即",
              presence: "",
              value: e.op === "冻结攻变" ? 2 : 1,
            });
            for (const k of filters) delete e[k];
          }
          if (e.op === "星级召唤") e.value = 6;
          const defaultTargets = {
            星级召唤: "己方玩家",
            空白出牌: "敌方玩家",
            无法行动: "敌方玩家",
            跳过回合: "己方玩家",
            生成卡牌: "己方玩家",
            伤害转移: "己方玩家",
            治疗: "己方玩家",
            护盾: "己方玩家",
            减伤: "己方玩家",
            免疫: "己方玩家",
            免疫消灭:
              a.type === "角色" && e.when !== "死亡时" ? "自身" : "己方随从",
            免疫伤害: "己方玩家",
            玩家伤害: "敌方玩家",
            百分比伤害: "敌方玩家",
            抽牌: "己方玩家",
            检索: "己方玩家",
            反制: "己方玩家",
            复活: "己方玩家",
            召唤: "己方玩家",
            回收: "己方玩家",
            攻击变化: "己方随从",
            生命变化: "己方随从",
            条件强化: "己方随从",
            生命窃取: "己方随从",
            额外攻击: "己方随从",
            持续光环: "己方随从",
            牺牲: "己方随从",
            触发死亡: "己方随从",
            触发登场: "己方随从",
          };
          e.target = defaultTargets[e.op] || "敌方随从";
          if (e.op === "持续光环" && a.type === "角色") {
            if (e.when === "打出时") e.when = "登场时";
            if (e.duration === "立即") e.duration = "来源存活";
          }
          if (e.op === "夺取随从") {
            e.order = "随机";
            e.count = 1;
          }
          if (e.target === "自身") e.order = "全部";
          if (
            ["抽牌", "检索", "召唤", "复活", "回收", "额外攻击"].includes(
              e.op,
            ) &&
            !(e.value >= 1 && e.value <= 50)
          )
            e.value = 1;
          if (
            ![
              "施加状态",
              "伤害转移",
              "攻击策略",
              "策略光环",
              "状态免疫",
              "护盾",
              "减伤",
              "攻击变化",
              "生命变化",
              "禁攻",
              "沉默",
              "免疫",
              "免疫伤害",
              "免疫消灭",
              "反制",
              "条件强化",
              "生命窃取",
              "额外攻击",
              "持续光环",
            ].includes(e.op) &&
            e.duration !== "下一回合"
          )
            e.duration = "立即";
        }
        if (rebuild) draw();
        else preview();
        changed();
      });
      f.setAttribute("aria-label", title);
      if (description) el(f.parentElement, "small", description);
      return f;
    }
    control(
      basic,
      "when",
      "什么时候触发？",
      triggerOptions.map((t) => [
        t,
        {
          打出时: "打出时 · 只看这张牌",
          打出卡牌时: "打出卡牌时 · 看我方所有牌",
          生命条件: "生命条件 · 我方受伤后",
          战斗开始: "战斗开始 · 开局抽牌前",
          友方登场: "友方登场 · 包括自己",
          友方死亡: "友方死亡 · 包括自己",
        }[t] || t + (timings[t] ? " · " + timings[t] : ""),
      ]),
      e.when === "打出卡牌时"
        ? "这张牌和之后我方打出的牌都能触发，受每场次数限制。"
        : (timings[e.when] || e.when + "时，事件数值为实际数量") + "。",
      true,
    );
    if (entry)
      control(
        basic,
        "triggerTag",
        "登场随从的战斗标签",
        [["", "不限"], ...termOptions("tags", a)],
        "只检查刚登场的随从，效果可以给其他目标。",
      ).dataset.term = "tags";
    control(
      basic,
      "presence",
      "判定条件",
      [
        ["", "无条件 · 到时就触发"],
        ["己方", "己方场上存在指定随从"],
        ["敌方", "敌方场上存在指定随从"],
        ["双方", "任意一方场上存在指定随从"],
      ],
      "触发时检查，只计算存活随从。",
      true,
    ).disabled = passive || !engine.effects.includes("夺取随从");
    if (e.presence) {
      const nameInput = control(
        basic,
        "presenceName",
        "需要在场的随从",
        "text",
        "可选已有随从或输入完整卡名，不用加引号。不会限制效果目标。",
      );
      const names = el(content, "datalist");
      names.id = "presence-" + crypto.randomUUID();
      nameInput.setAttribute("list", names.id);
      nameInput.placeholder = "输入或选择随从名称";
      const all = [
        ...Object.values(state.cards),
        ...Object.values(cfg.battle.tokens),
        a,
      ];
      for (const name of new Set(
        all.filter((c) => c.type === "角色" && c.name).map((c) => c.name),
      ))
        el(names, "option").value = name;
    }
    if (e.when === "生命条件" && e.v?.生命阈值 === undefined)
      control(
        basic,
        "threshold",
        "我方剩余生命不高于",
        "number",
        "例如填 10，剩余生命为 10 或更少时才触发。",
      );
    control(
      basic,
      "op",
      "做什么？",
      engine.effects
        .filter(
          (t) =>
            (t !== "免疫" || e.op === "免疫") &&
            (t === "冻结攻变"
              ? a.type === "场地"
              : passives.includes(t) || t === "空白出牌"
                ? a.type === "角色"
                : true),
        )
        .map((t) => [t, t + " · " + effects[t][0]]),
      help + "。",
      true,
    );
    if (e.op !== "复制牌效")
      control(
        basic,
        "target",
        e.op === "伤害转移" ? "保护谁（原承伤者）？" : "对谁生效？",
        targets.map((t) => [
          t,
          t === "自身" ? "自身 · 只选这张随从" : targetText[t],
        ]),
        e.target === "其他己方随从"
          ? "排除发动技能的随从自己，同名的其他随从仍可生效。"
          : e.target === "自身"
            ? "只对发动此效果的随从生效。"
            : e.target.endsWith("玩家")
              ? "玩家指对战者本人，不包括场上的随从。"
              : "随从就是上场后的角色卡。",
        true,
      );
    if (
      unit &&
      (e.op !== "伤害转移" || ["固定", "百分比"].includes(e.v?.转移方式))
    ) {
      const val = control(
        basic,
        "value",
        unit,
        "number",
        isQuantity
          ? "填写 1 到 50 的整数。"
          : unit.includes("负数")
            ? "填 2 表示增加 2 点，填 -2 表示减少 2 点。"
            : e.op === "百分比伤害"
              ? "填 10 表示最大生命的 10%。"
              : engine.v2.ops.includes(e.op)
                ? "按上方单位填写。"
                : "填写实际点数，0 表示没有效果。",
      );
      if (isQuantity || ["星级召唤", "冻结攻变"].includes(e.op)) {
        val.min = 1;
        val.max = 50;
      }
    }
    if (group) {
      control(
        basic,
        "order",
        "怎么选随从？",
        [...(targets.includes("自身") ? ["自身"] : []), ...engine.orders].map(
          (t) => [
            t,
            {
              自身: "自身 · 改为只选这张随从",
              全部: "全部符合条件的随从",
              最早: "最早登场",
              最晚: "最晚登场",
            }[t] || t,
          ],
        ),
        e.order.startsWith("稀有度")
          ? "按稀有度选择，同级优先选先登场的随从。无稀有度随从不参与。"
          : "",
        true,
      );
      if (e.order !== "全部")
        control(basic, "count", "最多选几个随从", "number").min = 1;
    }
    if (
      e.op === "条件强化" &&
      e.when !== "生命条件" &&
      e.v?.数量阈值 === undefined
    )
      control(basic, "threshold", "我方至少有几个符合条件的随从", "number");
    if (["召唤", "变形"].includes(e.op)) {
      control(
        basic,
        "token",
        "选哪个衍生随从？",
        [["", "请选择"], ...options(cfg.battle.tokens)],
        "可在「战斗运营 → 衍生随从」创建。",
        true,
      );
      tokenPicture(box(basic, "token-picture bar"), cfg.battle.tokens[e.token]);
    }
    if (e.op === "反制")
      control(
        basic,
        "counter",
        "要取消哪种效果？",
        [["", "任意一种"], ...engine.effects],
        "默认只取消一次牌效。",
      );
    function duration(p) {
      const valid = engine.durations.filter(
        (t) =>
          t === "立即" ||
          t === "下一回合" ||
          (status && (t !== "来源存活" || a.type === "角色")),
      );
      if (!valid.includes(e.duration)) valid.push(e.duration);
      control(
        p,
        "duration",
        status ? "效果保持多久？" : "何时执行？",
        valid
          .filter((t) => e.op !== "伤害转移" || t !== "立即")
          .filter((t) => !(t === "指定次数" && e.op === "施加状态"))
          .map((t) => [
            t,
            t === "立即"
              ? status
                ? e.op === "施加状态"
                  ? "按状态库预设时长"
                  : "立即生效 · 不限回合"
                : "立即执行"
              : durations[t],
          ]),
        e.duration === "下一回合" && status
          ? "下回合开始生效，该回合结束时失效。"
          : "",
        true,
      );
      if (["指定回合数", "指定次数"].includes(e.duration))
        control(
          p,
          "span",
          e.duration === "指定次数" ? "生效几次" : "持续几回合",
          "number",
        ).min = 1;
    }
    const aura = e.op === "持续光环";
    function tagPicker(parent) {
      control(
        parent,
        "tag",
        aura ? "光环生效所需标签" : "战斗标签",
        [["", "不限"], ...termOptions("tags", a)],
        aura ? "只给带该标签的目标加成，之后登场的随从也会生效。" : "",
      ).dataset.term = "tags";
    }
    if (aura) tagPicker(basic);
    if (status) duration(basic);
    if (filtering) {
      const more = el(content, "details", "", "filters");
      more.open =
        showFilter ??
        (!!e.anyTags?.length ||
          filters.some((k) => !!e[k] && !(aura && k === "tag")));
      el(more, "summary", "只选特定的卡（可选）");
      el(more, "small", "留空表示不限。填写多项时，必须同时满足。");
      const grid = box(more, "easy-fields");
      control(grid, "type", "卡牌类型", [
        ["", "不限"],
        "角色",
        ...(e.op === "生成卡牌" ? [] : ["场地"]),
        "事件",
      ]);
      control(grid, "star", "稀有度", [
        [0, "不限"],
        ...cfg.levels.map((l, i) => [i + 1, l.name]),
      ]);
      control(grid, "name", "完整卡名", "text");
      if (!aura) tagPicker(grid);
      if (e.op === "生成卡牌") {
        const pick = box(more, "bar"),
          opt = { tag: "" };
        const list = () => termOptions("tags", a);
        const selector = field(
          pick,
          opt,
          "tag",
          "任选标签 · 命中一个即可",
          [["", "添加标签"], ...list()],
          (i) => {
            if (!i.value) return;
            e.anyTags = [...new Set([...(e.anyTags || []), i.value])];
            i.value = opt.tag = "";
            refresh();
          },
        );
        selector.dataset.term = "tags";
        const chips = box(more, "bar");
        function refresh(notify = true) {
          chips.replaceChildren();
          for (const id of e.anyTags || [])
            btn(
              chips,
              (list().find((q) => q[0] === id)?.[1] || "无效标签") + " ×",
              () => {
                e.anyTags = e.anyTags.filter((k) => k !== id);
                if (!e.anyTags.length) delete e.anyTags;
                refresh();
              },
            );
          if (notify) {
            preview();
            changed();
          }
        }
        refresh(false);
      }
      control(grid, "series", "所属系列", [
        ["", "不限"],
        ...termOptions("series", a),
      ]).dataset.term = "series";
    }
    const advanced = el(content, "details", "", "probability");
    advanced.hidden = passive;
    advanced.open =
      open ??
      (e.limit !== (firstEntry ? 0 : 1) ||
        e.chance !== 100 ||
        !!e.round ||
        (!status && e.duration === "下一回合"));
    el(advanced, "summary", "调整概率、次数和回合（可选）");
    const grid = box(advanced, "easy-fields");
    control(
      grid,
      "chance",
      "触发概率（%）",
      "number",
      "初始概率。失败递增与技能共享可在下方「战斗 V2 → 概率与次数」设置。",
    );
    control(
      grid,
      "limit",
      "每场最多触发几次",
      "number",
      "填 1 表示只触发一次，填 0 表示不限次数。",
    );
    if (e.when !== "战斗开始")
      control(
        grid,
        "round",
        "只在第几回合触发",
        "number",
        "填 0 表示不限回合。",
      );
    if (!status) duration(grid);
    advancedEditor(content, e, a, (key) => {
      if (e.op === "伤害转移" && ["转移方式", "转移目标"].includes(key)) {
        if (key === "转移方式" && e.v.转移方式 !== "动态") delete e.v.公式;
        if (key === "转移目标" && !e.v.转移目标?.endsWith("随从"))
          for (const n of ["承接卡名", "承接选择", "承接标签"]) delete e.v[n];
        draw();
        changed();
        return;
      }
      preview();
      changed();
    });
    function preview() {
      const getName = (key, id) =>
        termOptions(key, a).find(([v]) => v === id)?.[1];
      const selected = filtering
        ? [
            e.type,
            e.star && cfg.levels[e.star - 1]?.name,
            e.name,
            !aura && getName("tags", e.tag),
            getName("series", e.series),
            e.anyTags?.length
              ? "任一标签 " +
                e.anyTags.map((k) => getName("tags", k)).join(" 或 ")
              : "",
          ].filter(Boolean)
        : [];
      let who = targetText[e.target];
      if (group)
        who =
          e.order === "全部"
            ? who.replace("随从", "所有随从")
            : who + "中" + e.order + "的 " + e.count + " 个";
      if (group && e.order.startsWith("稀有度"))
        who = targetText[e.target].replace(
          /随从$/,
          e.order + "的" + (e.count === 1 ? "一" : e.count) + "名随从",
        );
      const what =
        e.op === "反制"
          ? e.counter || "下一项牌效"
          : cfg.battle.tokens[e.token]?.name || "待选随从";
      const value =
        unit?.includes("负数") && e.value > 0 ? "+" + e.value : e.value;
      let action = phrase
        .replace("@", who)
        .replace("#", value)
        .replace("$", () => what);
      if (e.op === "生成卡牌")
        action =
          who +
          "从卡库生成 " +
          (e.v?.公式 || value) +
          " 张并立即打出" +
          (e.v?.允许重复 === "是" ? "（可重复）" : "（单次不重复）");
      if (e.op === "伤害转移")
        action =
          "将" +
          who +
          "受到的伤害转给" +
          (e.v?.转移目标 || "待选目标") +
          "，" +
          ({
            固定: "最多 " + value + " 点",
            百分比: value + "%",
            动态: e.v?.公式 || "待填公式",
          }[e.v?.转移方式] || "全部转移");
      if (aura) {
        const tag = getName("tags", e.tag);
        if (tag)
          who = who.endsWith("随从")
            ? who.replace(/随从$/, "拥有「" + tag + "」标签的随从")
            : who + "（需有「" + tag + "」标签）";
        action =
          (e.duration === "来源存活" ? "自身存活期间，" : "") +
          who +
          "攻击力" +
          (e.value < 0 ? "减少" : "增加") +
          Math.abs(e.value) +
          "点";
      }
      const entryTag = entry && getName("tags", e.triggerTag);
      if (e.op === "攻击变化") {
        if (e.target === "触发随从" && entry) who = "该" + (entryTag || "随从");
        if (group && e.order === "攻击最高")
          who = targetText[e.target].replace(
            /随从$/,
            "攻击力最高的" + (e.count === 1 ? "一" : e.count) + "名随从",
          );
        action =
          "使" +
          who +
          "的攻击力" +
          (e.value < 0 ? "降低" : "增加") +
          Math.abs(e.value) +
          "点";
      }
      if (e.v?.公式 && !["伤害转移", "生成卡牌"].includes(e.op))
        action = "对" + who + "执行" + e.op + "，数值按公式计算";
      if (e.op === "施加状态" && !e.v?.公式) {
        const d = cfg.battle.statuses[e.v?.状态];
        action =
          "使" +
          who +
          "获得" +
          (e.value || d?.initial || 1) +
          "层「" +
          (d?.name || "请选择状态") +
          "」";
        if (d && e.duration === "立即")
          action += d.turns ? "，持续" + d.turns + "回合" : "，持续整场";
      }
      const when = entry
        ? (firstEntry ? "每回合" : "") +
          (e.when.endsWith("友方登场") ? "己方" : "敌方") +
          (firstEntry ? "首次有" : "有") +
          (entryTag ? "「" + entryTag + "」" : "") +
          "随从登场时"
        : e.when === "生命条件"
          ? (e.v?.生命对象 || "己方玩家") +
            (e.v?.生命属性 || "生命") +
            (e.v?.比较 || "≤") +
            (e.v?.生命阈值 ?? e.threshold) +
            " 时"
          : timings[e.when] || e.when;
      const limit = passive
        ? ""
        : aura && e.limit === 1
          ? "光环只开启一次，生效期间持续判定"
          : e.limit
            ? "每场最多触发 " + e.limit + " 次"
            : firstEntry
              ? ""
              : "每场不限次数";
      const durationText = {
        指定次数: "生效 " + e.span + " 次",
        指定回合数: "持续 " + e.span + " 回合",
        下一回合: "下一回合开始执行",
        本回合: "本回合有效",
        来源存活: "来源随从存活时有效",
        整场: "整场有效",
      }[e.duration];
      summary.textContent =
        (e.round ? "第 " + e.round + " 回合，" : "") +
        when +
        "，" +
        (e.presence
          ? "若" +
            (e.presence === "双方" ? "任意一方" : e.presence) +
            "场上存在「" +
            (e.presenceName?.trim() || "待填随从名") +
            "」，则"
          : "") +
        (e.chance === 100 ? "" : "有 " + e.chance + "% 的概率") +
        (e.op === "条件强化"
          ? "若我方有至少 " +
            (e.v?.数量阈值 ?? e.threshold) +
            " 个符合条件的随从，"
          : "") +
        action +
        "。" +
        [
          aura && e.duration === "来源存活" ? "" : durationText,
          limit,
          selected.length ? "只选 " + selected.join("、") : "",
        ]
          .filter(Boolean)
          .join(" · ") +
        advancedText(e);
    }
    preview();
  }
  draw();
}

function skillExport(card) {
  const lines = [];
  let last = null;
  const term = (key, id) => termOptions(key, card).find(([v]) => v === id)?.[1];
  for (const e of card.effects) {
    if (!e.skillId || last !== e.skillId) {
      lines.push("技能名称：" + (e.skillName || "未命名技能"));
      if (e.skillDesc) lines.push("技能描述：" + e.skillDesc);
    }
    last = e.skillId;
    const row = [e.when, e.op, e.target];
    const add = (k, v) => {
      if (v !== undefined && v !== null && v !== "") row.push(k + "=" + v);
    };
    if (effects[e.op][1] && !e.v?.公式) add("数值", e.value);
    if (e.order !== "全部") {
      add("选择", e.order);
      add("数量", e.count);
    }
    if (e.duration !== "立即") add("持续", e.duration);
    if (["指定回合数", "指定次数"].includes(e.duration)) add("时长", e.span);
    if (e.chance !== 100) add("概率", e.chance);
    add("每场上限", e.limit);
    if (e.round) add("回合", e.round);
    if (e.threshold !== 1) add("阈值", e.threshold);
    if (e.star) add("目标星级", e.star);
    add("目标类型", e.type);
    add("目标卡名", e.name);
    if (e.tag) add("目标标签", term("tags", e.tag));
    if (e.series) add("目标系列", term("series", e.series));
    if (e.triggerTag) add("登场标签", term("tags", e.triggerTag));
    if (e.anyTags?.length)
      add("任选标签", e.anyTags.map((id) => term("tags", id)).join(","));
    if (e.token) add("衍生随从", cfg.battle.tokens[e.token]?.name);
    if (e.counter) add("反制效果", e.counter);
    if (e.presence) add(e.presence + "存在", e.presenceName);
    for (const [k, x] of Object.entries(e.v || {})) {
      const t = state.engine.v2.fields[k];
      add(
        k,
        t === "标签"
          ? term("tags", x)
          : t === "系列"
            ? term("series", x)
            : t === "状态"
              ? cfg.battle.statuses[x]?.name
              : x,
      );
    }
    lines.push("技能效果：" + row.join("｜"));
  }
  return lines.join("\n");
}

function combatFields(p, a, changed, scope) {
  let b = cfg.battle,
    engine = state.engine;
  a.tags ??= [];
  a.effects ??= [];
  let budget = el(p, "small");
  function update() {
    budget.textContent =
      a.type === "角色"
        ? "攻血合计 " +
          ((a.atk || 0) + (a.hp || 0)) +
          "　参考 " +
          (b.budget[a.star - 1] ?? "衍生随从")
        : "";
    changed();
  }
  if (a.type === "角色") {
    fields(
      p,
      a,
      [
        ["atk", "攻击力", "number"],
        ["hp", "生命值", "number"],
      ],
      update,
    );
    budget.textContent = "攻血参考 " + (b.budget[a.star - 1] ?? "衍生随从");
  } else {
    delete a.atk;
    delete a.hp;
    el(p, "h3", a.type === "事件" ? "魔法 · 抽到即打出" : "场地 · 开局激活");
  }
  const renderTags = termPicker(p, a, "tags", changed, scope);
  fields(p, a, [["noArena", "禁止参加竞技场", "checkbox"]], changed);
  el(p, "h3", "技能");
  btn(p, "复制技能导入文本", async () => {
    if (!a.effects.length) throw Error("还没有技能效果");
    await navigator.clipboard.writeText(skillExport(a));
    note("已复制，可粘贴到同类型卡牌的文本填卡框");
  });
  el(
    p,
    "small",
    "技能可以留空。同一时机从上到下执行。代价、联动和状态可在战斗 V2 中设置。",
  );
  const list = box(p);
  const skills = [];
  // Keep the battle engine's flat effect order, including legacy unnamed effects.
  for (const e of a.effects) {
    let skill = skills.at(-1);
    if (!e.skillId || skill?.id !== e.skillId) {
      skill = {
        id: e.skillId || crypto.randomUUID(),
        name: e.skillName || "",
        description: e.skillDesc || "",
        effects: [],
      };
      skills.push(skill);
    }
    skill.effects.push(e);
  }
  function newEffect() {
    return {
      op: "玩家伤害",
      when: a.type === "场地" ? "战斗开始" : "打出时",
      target: "敌方玩家",
      order: "全部",
      count: 1,
      value: 0,
      duration: "立即",
      span: 1,
      round: 0,
      threshold: 1,
      chance: 100,
      limit: 1,
    };
  }
  function sync() {
    a.effects = skills.flatMap((skill) =>
      skill.effects.map((e) =>
        Object.assign(e, {
          skillId: skill.id,
          skillName: skill.name,
          skillDesc: skill.description,
        }),
      ),
    );
    changed();
  }
  function refresh() {
    sync();
    draw();
  }
  function reorder(bar, items, i, block, key) {
    function move(from, to) {
      if (from === to) return;
      items.splice(to, 0, items.splice(from, 1)[0]);
      refresh();
    }
    if (i > 0) btn(bar, "上移", () => move(i, i - 1));
    if (i + 1 < items.length) btn(bar, "下移", () => move(i, i + 1));
    if (items.length < 2) return;
    const handle = el(bar, "span", "⠿");
    handle.title = "拖动排序";
    handle.style.cursor = "grab";
    handle.draggable = true;
    handle.ondragstart = (ev) => ev.dataTransfer.setData(key, String(i));
    block.ondragover = (ev) => {
      if (ev.dataTransfer.types.includes(key)) ev.preventDefault();
    };
    block.ondrop = (ev) => {
      const raw = ev.dataTransfer.getData(key);
      if (!raw) return;
      ev.preventDefault();
      ev.stopPropagation();
      const from = Number(raw);
      if (Number.isInteger(from) && from >= 0 && from < items.length)
        move(from, i);
    };
  }
  function draw() {
    list.replaceChildren();
    skills.forEach((skill, i) => {
      const card = section(list),
        bar = box(card, "bar");
      card.classList.add("skill-editor");
      el(bar, "strong", "技能 " + (i + 1));
      reorder(bar, skills, i, card, "application/x-skill");
      btn(bar, "复制技能", () => {
        skills.splice(i + 1, 0, { ...copy(skill), id: crypto.randomUUID() });
        refresh();
      });
      if (i)
        btn(bar, "并入上一技能", () => {
          if (
            (skill.name || skill.description) &&
            !confirm(
              "合并后只保留上一技能的名称和描述，所有效果都会保留。继续合并吗？",
            )
          )
            return;
          skills[i - 1].effects.push(...skill.effects);
          skills.splice(i, 1);
          refresh();
        });
      btn(bar, "删除技能", () => {
        if (!confirm("删除这个技能和它的所有效果吗？")) return;
        skills.splice(i, 1);
        refresh();
      });
      field(card, skill, "name", "技能名称", "text", sync).placeholder =
        "选填，留空时按顺序显示技能编号";
      field(card, skill, "description", "技能描述", "area", sync).placeholder =
        "选填，可以写招式表现或台词。实际规则由下方效果自动生成。";
      skill.effects.forEach((e, j) => {
        const block = section(card),
          tools = box(block, "bar");
        block.classList.add("easy-effect");
        el(tools, "strong", "效果 " + (j + 1) + " · 规则自动生成");
        reorder(tools, skill.effects, j, block, "application/x-effect-" + i);
        btn(tools, "复制效果", () => {
          skill.effects.splice(j + 1, 0, copy(e));
          refresh();
        });
        if (skill.effects.length > 1)
          btn(tools, "移除效果", () => {
            skill.effects.splice(j, 1);
            refresh();
          });
        effectEditor(block, e, a, engine, changed);
      });
      btn(card, "＋ 增加牌效", () => {
        skill.effects.push(newEffect());
        refresh();
      });
    });
  }
  draw();
  btn(
    p,
    "＋ 新增技能",
    () => {
      skills.push({
        id: crypto.randomUUID(),
        name: "",
        description: "",
        effects: [newEffect()],
      });
      refresh();
      list.lastElementChild.querySelector("input").focus();
    },
    true,
  );
  if (engine.triggers.includes("每回合首次友方登场")) {
    btn(p, "＋ 文官／武官登场联动", () => {
      function entryEffect(name, target, value, order) {
        let key = termOptions("tags", a).find(
          ([, label]) => label.trim() === name,
        )?.[0];
        if (!key) {
          key = crypto.randomUUID();
          if (scope) {
            a._newTerms ??= {};
            a._newTerms.tags ??= {};
            a._newTerms.tags[key] = newTerm("tags", key, name);
          } else termStore("tags")[key] = newTerm("tags", key, name);
        }
        return {
          ...newEffect(),
          op: "攻击变化",
          when: "每回合首次友方登场",
          triggerTag: key,
          limit: 0,
          duration: "整场",
          target,
          order,
          value,
        };
      }
      skills.push({
        id: crypto.randomUUID(),
        name: "",
        description: "",
        effects: [
          entryEffect("文官", "敌方随从", -2, "攻击最高"),
          entryEffect("武官", "触发随从", 2, "全部"),
        ],
      });
      renderTags();
      refresh();
      list.lastElementChild.querySelector("input").focus();
    });
  }
}
function operations() {
  let b = cfg.battle;
  let nav = sectionMenu("保存战斗设置"),
    body = box(main);
  function global() {
    body.replaceChildren();
    for (let key in b.switches) field(body, b.switches, key, key, "checkbox");
    fields(
      section(body, "对战与卡组"),
      b,
      [
        ["hp", "玩家生命"],
        ["rounds", "最多回合"],
        ["opening", "首回合抽牌"],
        ["draw", "后续每回合"],
        ["decks", "卡组套数"],
        ["minimum", "最少张数"],
        ["maximum", "最多张数"],
        ["characters", "最低角色 %"],
        ["fields", "场地上限"],
        ["steps", "结算步数上限"],
        ["units", "来源数上限"],
      ].map(([k, n]) => [k, n, "number"]),
    );
    const area = section(body, "卡组星级总预算"),
      boxStats = box(area);
    function audit() {
      boxStats.replaceChildren();
      let over = 0,
        invalid = 0,
        total = 0;
      const details = el(boxStats, "details");
      const summary = el(details, "summary");
      for (const u of state.users)
        for (const [name, deck] of Object.entries(u.decks || {})) {
          total++;
          const cards = deck.map((k) => state.cards[k] || {}),
            cost = cards.reduce((s, c) => s + (c.star || 0), 0),
            why = [];
          if (b.starEnabled && cost > b.starLimit) {
            over++;
            why.push("超出 " + (cost - b.starLimit) + " 点");
          }
          if (state.deckIssues?.[u.id]?.[name])
            why.push(state.deckIssues[u.id][name]);
          if (deck.length < b.minimum || deck.length > b.maximum)
            why.push("张数不符");
          if (
            cards.filter((c) => c.type === "角色").length * 100 <
            b.characters * deck.length
          )
            why.push("角色不足");
          if (cards.filter((c) => c.type === "场地").length > b.fields)
            why.push("场地过多");
          if (cards.some((c) => c.state !== "发布" || c.noBattle || c.testOnly))
            why.push("含不可用卡");
          if (new Set(cards.map((c) => c.name)).size !== deck.length)
            why.push("同名重复");
          if (why.length) invalid++;
          el(
            details,
            "div",
            u.id +
              " · " +
              name +
              " · " +
              cost +
              " 点 · " +
              (why.join("，") || "构筑合规"),
          );
        }
      summary.textContent =
        "共 " +
        total +
        " 套 · 超预算 " +
        over +
        " 套 · 构筑不合规 " +
        invalid +
        " 套（展开明细）";
    }
    field(area, b, "starEnabled", "启用星级总预算", "checkbox", audit);
    field(area, b, "starLimit", "每套上限（点）", "number", audit).min = 1;
    el(
      area,
      "small",
      "角色、事件、场地合计。超限保留原卡组，可逐步降星。系统敌方豁免。",
    );
    btn(area, "重新检查卡组", audit);
    audit();
    numbers(body, b, "budget", "各稀有度攻血参考");
    fields(
      section(body, "竞技场与塔"),
      b,
      [
        ["daily", "每日挑战"],
        ["elo", "初始积分"],
        ["range", "匹配分差 · 0 不限"],
        ["k", "Elo 系数"],
        ["days", "赛季天数"],
        ["qualify", "最低主动场次"],
        ["reset", "保留分差 %"],
        ["towerSize", "塔卡组大小"],
        ["growth", "后续每层增长 %"],
      ].map(([k, n]) => [k, n, "number"]),
    );
    for (let [k, n] of [
      ["limits", "赛季分界"],
      ["rewards", "分段奖励"],
      ["floors", "塔区间终点"],
      ["power", "塔起点及各段终点倍率 %"],
      ["tower", "里程碑楼层"],
      ["prizes", "里程碑抽数"],
    ])
      numbers(body, b, k, n);
  }
  btn(nav, "全局规则", global).classList.add("current");
  global();
  btn(nav, "状态管理", () => stateManager(body, b));
  for (let [k, n] of Object.entries({
    tags: "战斗标签",
    tokens: "衍生随从",
    stages: "关卡",
    floorTeams: "固定塔层",
    achievements: "对战成就",
  })) {
    btn(nav, n, () => {
      body.replaceChildren();
      let data = b[k],
        selector = box(body),
        editor = box(body);
      function select(id) {
        selector.replaceChildren();
        editor.replaceChildren();
        let o = { id };
        field(selector, o, "id", n, [["", "请选择"], ...options(data)], () =>
          select(o.id),
        );
        btn(selector, "新增" + n, () => {
          let id = crypto.randomUUID();
          data[id] = {
            id,
            name: "",
            enabled: true,
            ...(k === "tokens"
              ? { type: "角色", effects: [], tags: [] }
              : k === "achievements"
                ? { condition: "首次胜利", level: 156, amount: 0, hidden: true }
                : { deck: [], power: 100, amount: 0, repeat: 0, level: 1 }),
          };
          select(id);
        });
        if (!id) return;
        let a = data[id],
          form = section(editor, n);
        if (k === "tags") {
          const chips = box(form, "bar");
          function showTags() {
            chips.replaceChildren();
            for (const name of splitTags(a.name))
              el(chips, "span", name, "tag");
          }
          const input = field(
            form,
            a,
            "name",
            "标签名称 · 可用中文或英文逗号分隔",
            "text",
            showTags,
          );
          input.placeholder = "圣职，机械,魔法";
          el(
            form,
            "small",
            "保存时拆成独立标签，修改已有标签时第一项沿用原编号。",
          );
          showTags();
        } else field(form, a, "name", "名称");
        if (k === "tokens") {
          btn(form, "粘贴文本填属性", () => {
            if (pendingTokenUploads) throw Error("请等待衍生随从图片上传完成");
            openCardImport(
              a,
              (next) => {
                Object.assign(b.tags, next._newTerms?.tags || {});
                delete next._newTerms;
                Object.assign(a, next);
                select(id);
                note("衍生随从属性已填入，请点击「保存战斗设置」");
              },
              true,
            );
          });
          const picture = box(form, "token-picture bar");
          tokenPicture(picture, a);
          const input = file(form, "独立图片 · 留空使用通用标记", async (f) => {
            pendingTokenUploads++;
            input.disabled = true;
            try {
              a.art = await upload(f);
              tokenPicture(picture, a);
              note("图片已暂存，请点击「保存战斗设置」");
            } finally {
              pendingTokenUploads--;
              input.disabled = false;
              input.value = "";
            }
          });
          combatFields(form, a, () => {});
        } else if (k !== "tags") {
          field(form, a, "enabled", "启用", "checkbox");
          if (k === "achievements")
            fields(form, a, [
              [
                "condition",
                "达成条件",
                [
                  "首次胜利",
                  ["越星胜利", "击败平均稀有度更高的对手"],
                  ["一星竞技", cfg.levels[0].name + "竞技"],
                  "无人阵亡",
                  "独存获胜",
                  "塔层",
                ],
              ],
              ["level", "目标层数", "number"],
              ["desc", "描述"],
              ["amount", "永久次数", "number"],
              ["hidden", "未达成隐藏", "checkbox"],
            ]);
          else {
            field(form, a, "deck", "敌方卡组 · Ctrl 多选", opts("cards")).size =
              14;
            field(form, a, "power", "攻血倍率 %", "number");
            if (k === "floorTeams") field(form, a, "level", "楼层", "number");
            else
              fields(form, a, [
                ["desc", "关卡介绍"],
                [
                  "requires",
                  "前置关卡",
                  ["", ...options(data).filter((x) => x[0] !== id)],
                ],
                ["start", "开始", "datetime-local"],
                ["end", "结束", "datetime-local"],
                ["amount", "首次奖励抽数", "number"],
                ["card", "首次奖励卡", ["", ...opts("cards")]],
                ["repeat", "重玩胜利奖励", "number"],
              ]);
          }
        }
        btn(form, "保存战斗设置", apply, true);
        btn(form, "删除此项", () => {
          if (confirm("确定移除 " + a.name + "？")) {
            delete data[id];
            select("");
          }
        });
      }
      select("");
    });
  }
}
function simulation() {
  btn(main, "手动战斗 · 牌效沙盒", () => {
    main.replaceChildren();
    return manualTrial();
  });
  let o = { left: [], right: [], seed: 1, n: 10 },
    form = section(main, "只读取卡牌定义 · 不写库存和战绩");
  let sides = box(form, "fields");
  for (let [k, n] of [
    ["left", "左方"],
    ["right", "右方"],
  ])
    field(sides, o, k, n + " · 可单卡或 Ctrl 多选", opts("cards")).size = 12;
  fields(form, o, [
    ["seed", "起始种子", "number"],
    ["n", "场数 1–1000", "number"],
    ["replace", "左方原卡", ["", ...opts("cards")]],
    ["with", "对照替换卡", ["", ...opts("cards")]],
  ]);
  let out = el(main, "pre");
  btn(
    form,
    "开始模拟",
    async () => {
      out.textContent = "结算中…";
      const report = await api("simulate", o);
      window.lastStatusTest = report.原组.状态触发;
      out.textContent = JSON.stringify(report, null, 2);
    },
    true,
  );
  field(form, o, "id", "历史战斗编号");
  btn(
    form,
    "用快照复算",
    async () =>
      (out.textContent = JSON.stringify(await api("replay", o), null, 2)),
  );
}

function setupV2() {
  for (const op of state.engine.v2.ops) {
    const unit =
      {
        生成卡牌: "生成张数",
        伤害转移: "固定点数或百分比（全额、动态忽略）",
        施加状态: "层数 · 0 用状态初始值",
        移除状态: "层数 · 0 全部",
        状态增加: "增加层数",
        状态引爆: "每层数值",
        状态延长: "延长回合",
        状态缩短: "缩短回合",
        状态消耗: "消耗层数 · 0 全部",
        状态转移: "转移层数 · 0 全部",
        状态复制: "复制层数 · 0 全部",
        状态扩散: "扩散层数 · 0 全部",
        状态夺取: "夺取层数 · 0 全部",
        状态转换: "转换层数 · 0 全部",
        净化: "层数 · 0 全部",
      }[op] || "";
    effects[op] = [
      {
        生成卡牌: "从正式卡库生成并立即打出",
        伤害转移: "将原目标的伤害交给其他对象承受",
      }[op] || "在下方「战斗 V2」选择状态或规则",
      unit,
      "对@执行" + op + (unit ? " #" : ""),
    ];
  }
}
function checkV2(e, a, ok) {
  const v = e.v || {},
    s = state.engine.v2;
  if (v.左标签 || v.右标签 || v.数量关系)
    ok(
      e.when === "打出时" &&
        v.左标签 &&
        v.右标签 &&
        v.左标签 !== v.右标签 &&
        v.数量关系,
      "标签比较仅用于打出时，请选择两个不同的标签和数量关系",
    );
  if (
    [
      "施加状态",
      "状态增加",
      "状态转换",
      "状态延长",
      "状态缩短",
      "状态刷新",
    ].includes(e.op)
  )
    ok(v.状态, "请选择状态");
  if (e.op === "状态转换")
    ok(v.转为 && v.状态 !== v.转为, "请指定不同的转换状态");
  if (["策略光环", "攻击策略"].includes(e.op)) ok(v.策略, "请选择攻击策略");
  const k = {
    指定单位: "指定单位",
    指定标签: "策略标签",
    指定状态: "策略状态",
  }[v.策略];
  if (k) ok(v[k], "请填写" + k);
  if (e.op !== "生成卡牌")
    ok(
      !v.生成方式 && (!v.允许重复 || e.op === "星级召唤"),
      "允许重复只用于生成卡牌或星级召唤",
    );
  ok(passives.includes(e.op) === (e.when === "常驻"), "常驻只能搭配常驻组件");
  if (e.when === "常驻")
    ok(
      e.chance === 100 &&
        !e.round &&
        !e.presence &&
        e.duration === "立即" &&
        Object.keys(v).every((k) => k === "同名相邻改为"),
      "常驻不设触发条件、延迟、持续时间或概率",
    );
  if (["星级召唤", "冻结攻变"].includes(e.op))
    ok(
      Number.isInteger(e.value) && e.value >= 1 && e.value <= 50,
      "星级或回合数填1～50",
    );
  if (e.op === "空白出牌") ok(a.type === "角色", "空白出牌仅用于角色");
  if (v.同名相邻改为 !== undefined)
    ok(e.op === "相邻光环", "同名相邻改为仅用于相邻光环");
  if (v.锁定数值 === "是")
    ok(
      v.公式 &&
        (v.延迟 || e.duration === "下一回合") &&
        v.计算 !== "持续" &&
        ["自身", "己方玩家", "敌方玩家"].includes(e.target),
      "锁定数值需延迟公式，目标选自身或单方玩家，不能持续计算",
    );
  if (e.op !== "伤害转移")
    ok(
      !s.route.some((k) => k !== "优先级" && Object.hasOwn(v, k)),
      "转移参数只用于伤害转移",
    );
  if (e.op === "生成卡牌") {
    ok(v.公式 || (e.value >= 1 && e.value <= 50), "生成数量填1～50");
    ok(e.type !== "场地", "场地仅开局激活");
    ok(v.生成方式 !== "指定" || e.name, "指定生成请填目标卡名");
  }
  if (e.op === "伤害转移") {
    ok(v.转移目标 && e.duration !== "立即", "请指定转移目标和持续时间");
    ok(
      v.转移目标?.endsWith("随从") || !(v.承接选择 || v.承接标签 || v.承接卡名),
      "承接筛选只能用于随从组",
    );
    ok(v.转移目标 !== "自身" || a.type === "角色", "自身必须为角色");
    ok((v.转移方式 === "动态") === !!v.公式, "动态转移与公式须一起设置");
    if (["固定", "百分比"].includes(v.转移方式))
      ok(
        e.value > 0 && (v.转移方式 !== "百分比" || e.value <= 100),
        "转移数值无效",
      );
  }
  if (v.公式) ok(effects[e.op][1], "此效果不能使用数值公式");
  if (v.共享目标 === "攻击对象")
    ok(
      ["目标确定", "普攻命中"].includes(e.when),
      "攻击对象用于目标确定或普攻命中",
    );
  if (v.共享目标 === "攻击来源")
    ok(
      ["随从受伤", "受到攻击"].includes(e.when),
      "攻击来源用于随从受伤或受到攻击",
    );
  if (v.策略)
    ok(
      ["攻击策略", "策略光环", "强制攻击"].includes(e.op),
      "策略与当前组件不符",
    );
  if (v.转为) ok(e.op === "状态转换", "转为仅用于状态转换");
  if (v.引爆效果) ok(e.op === "状态引爆", "引爆效果仅用于状态引爆");
  if (v.去向)
    ok(
      ["状态转移", "状态夺取", "状态复制", "状态扩散"].includes(e.op),
      "此操作不需要去向",
    );
  if (v.事件方) ok(s.events.includes(e.when), "事件方仅用于战斗事件");
  if (v.计算 === "持续")
    ok(
      ["攻击变化", "减伤", "持续光环"].includes(e.op) && v.公式,
      "持续计算需要攻击变化、减伤或持续光环及公式",
    );
  if (v.等待) ok(v.延迟, "等待次数需设置延迟");
  if (v.延迟 === "状态到期") ok(v.事件状态 || v.状态, "请选择事件状态");
  if (v.代价) {
    const keys = new Set();
    for (const part of v.代价.split("+")) {
      const [name, n, ...rest] = part.trim().split(":");
      ok(
        !keys.has(name) &&
          !rest.length &&
          s.costs.includes(name) &&
          (n === "全部" || /^[1-9]\d{0,4}$/.test(n)),
        "代价格式例如 自身生命:1+牺牲其他:1",
      );
      keys.add(name);
      if (name.includes("状态"))
        ok(v.计数状态 || v.状态, "状态代价需选择计数状态");
      if (a.type !== "角色")
        ok(
          ["玩家生命", "玩家护盾", "牺牲其他", "玩家状态"].includes(name),
          "非角色不能支付随从自身属性",
        );
    }
  }
  function formula(f) {
    const terms = f.split(/加|减|乘|除|取小|取大/);
    ok(
      terms.length <= 16 &&
        terms.every(
          (t) =>
            s.values.includes(t.trim()) ||
            /^-?\d{1,5}(\.\d{1,4})?%?$/.test(t.trim()),
        ),
      "公式请使用列表中的中文来源或数字，按加减乘除从左向右计算",
    );
  }
  if (v.公式) formula(v.公式);
  if (v.条件)
    for (const r of v.条件.split(/[且或]/)) {
      let m = r.trim().match(/^非?(.+?)(<=|>=|==|!=|<|>)(.+)$/);
      ok(m, "条件例如 自身生命<=3");
      formula(m[1]);
      formula(m[3]);
    }
  if (e.op === "施加状态") {
    ok(e.duration !== "指定次数", "请在状态管理设置生效次数");
    let d = cfg.battle.statuses[v.状态];
    ok(
      d &&
        (d.scope === "通用" ||
          e.target.endsWith("玩家") === (d.scope === "玩家")),
      "状态适用对象与目标不符",
    );
  }
}
function advancedText(e) {
  const parts = Object.entries(e.v || {}).map(([k, v]) => {
    const type = state.engine.v2.fields[k];
    return (
      k +
      " " +
      (type === "状态"
        ? cfg.battle.statuses[v]?.name
        : type === "系列"
          ? cfg.series[v]?.name
          : type === "标签"
            ? cfg.battle.tags[v]?.name
            : v)
    );
  });
  return parts.length ? " · " + parts.join(" · ") : "";
}
function advancedEditor(root, e, a, change) {
  const spec = state.engine.v2,
    v = (e.v ??= {}),
    op = e.op;
  const outer = el(root, "details", "", "filters");
  outer.open = spec.ops.includes(op) || Object.keys(v).length > 0;
  el(outer, "summary", "战斗 V2 · 状态、代价与效果联动");
  const rendered = new Set();
  function group(name, keys, hint, open = false) {
    const panel = el(outer, "details");
    const fields = keys.split(" ");
    panel.open = open || fields.some((k) => Object.hasOwn(v, k));
    el(panel, "summary", name);
    if (hint) el(panel, "small", hint);
    const grid = box(panel, "easy-fields"),
      inputs = {};
    for (const k of fields) {
      rendered.add(k);
      const t = spec.fields[k],
        num = Array.isArray(t) && typeof t[0] === "number";
      const type = num
        ? "number"
        : t === "文本"
          ? "text"
          : [
              ["", "不设置"],
              ...(t === "状态"
                ? options(cfg.battle.statuses)
                : t === "标签"
                  ? termOptions("tags", a)
                  : t === "系列"
                    ? termOptions("series", a)
                    : t),
            ];
      const i = field(grid, v, k, k, type, (f) => {
        if (f.value === "") delete v[k];
        change(k);
      });
      i.setAttribute("aria-label", k);
      inputs[k] = i;
      if (num) {
        i.min = t[0];
        i.max = t[1];
        i.placeholder = t.join(" 至 ");
      }
    }
    return [panel, inputs];
  }
  if (passives.includes(op)) {
    if (op === "相邻光环") {
      outer.open = true;
      group(
        "相邻强化",
        "同名相邻改为",
        "若自身紧邻同名随从，以此值替换基础加成，不叠加。",
        true,
      );
    } else outer.hidden = true;
    return;
  }
  if (op === "星级召唤")
    group("星级预算", "允许重复", "默认不重复。只召唤，不触发打出。", true);
  if (op === "生成卡牌")
    group(
      "从正式卡库生成",
      "生成方式 允许重复",
      "默认随机、不重复。指定生成请在上方筛选填写完整卡名。生成后立即打出，不扣卡组。",
      true,
    );
  else if (op === "伤害转移") {
    group(
      "将上方目标的伤害转给谁",
      "转移目标 转移方式 优先级 转移概率 转移回合上限 转移总上限",
      "默认全部转移。优先级高的先转，次数填 0 不限。动态模式在公式区填写。",
      true,
    );
    group(
      "只转移这些来源的伤害",
      "来源方 来源类型 来源卡名 来源技能 来源系列 来源标签 来源状态 伤害类型",
      "各项同时满足，留空不限。生命支付不转移。",
    );
    if (v.转移目标?.endsWith("随从"))
      group(
        "由随从承接时的筛选",
        "承接选择 承接卡名 承接标签",
        "默认最早登场的一名，找不到时保留原伤害。",
        true,
      );
  } else if (spec.ops.includes(op) || op === "驱散") {
    if (["攻击策略", "策略光环", "强制攻击"].includes(op))
      group(
        "攻击方式",
        "策略 优先级 回退 指定单位 策略标签 策略状态",
        "数值越高越优先。守护 75、嘲讽 90。指定对象不存在时按回退执行。",
        true,
      );
    else {
      let keys = ["状态"];
      if (op === "状态转换") keys.push("转为");
      if (["状态转移", "状态复制", "状态扩散", "状态夺取"].includes(op))
        keys.push("去向");
      if (op === "状态引爆") keys.push("引爆效果");
      if (
        ![
          "净化",
          "施加状态",
          "状态增加",
          "状态转换",
          "状态延长",
          "状态缩短",
          "状态刷新",
        ].includes(op)
      )
        keys.push("类别");
      if (["移除状态", "净化", "驱散"].includes(op)) keys.push("清除数量");
      group(
        "状态操作",
        keys.join(" "),
        "按状态名称选择。施加时填 0 使用初始层数，消耗时填 0 消耗全部。",
        true,
      );
    }
  }
  if (e.when === "打出时" || v.左标签 || v.右标签 || v.数量关系)
    group(
      "双方随从标签数量比较",
      "左标签 数量关系 右标签",
      "打出时统计双方存活随从，比较左、右标签的人数。本次打出锁定结果，同一分支的每条效果都填相同三项。",
    );
  if (spec.events.includes(e.when))
    group(
      "事件范围",
      "事件方 事件状态 事件技能",
      "默认只看自身。状态伤害可用事件状态过滤。",
      true,
    );
  if (e.when === "生命条件")
    group(
      "生命判断",
      "生命对象 生命属性 比较 生命阈值",
      "默认沿用我方玩家受伤后的生命上限条件。新阈值优先。",
      true,
    );
  if (op === "条件强化")
    group(
      "数量判断",
      "数量阈值",
      "单独设置随从数量条件，不与生命条件共用。",
      true,
    );
  group(
    "成功与失败",
    "依赖 引用项 共享目标 失效 失败",
    "默认引用上一项。引用项从本次实际结算的第 1 项起算。锁定使用首次选中的目标。",
  );
  group(
    "概率与次数",
    "技能概率 失败概率增量 最大概率 成功后重置 技能上限 技能回合上限 每回合上限 每隔事件 仅自身存活",
    "单条效果用上方触发概率。整组共享时，在第一条填技能概率和递增参数，各条触发概率保留 100%。失败增量和上限均填 0～100，默认每次加 0 个百分点，最高 100%，成功重置。次数上限 0 不限。友方死亡选仅自身存活，可排除自身及同时死亡。",
  );
  const [cost, ci] = group(
    "先支付代价",
    "代价 支付失败 致死 代价选择 祭品标签",
    "默认必须足额并保留 1 点生命。用下方按钮添加代价，状态支付请选择计数状态。",
  );
  let co = { name: "自身生命", n: 1, all: false };
  let cr = box(cost, "bar");
  field(cr, co, "name", "支付项目", spec.costs);
  field(cr, co, "n", "支付数量", "number");
  field(cr, co, "all", "全部", "checkbox");
  function set(i, str) {
    i.value = str;
    i.dispatchEvent(new Event("input"));
  }
  btn(cr, "添加代价", () =>
    set(
      ci.代价,
      [v.代价, co.name + ":" + (co.all ? "全部" : co.n)]
        .filter(Boolean)
        .join("+"),
    ),
  );
  btn(cr, "清空代价", () => set(ci.代价, ""));
  const [f, fi] = group(
    "公式与多条件",
    "公式 条件 计算 取整 下限 上限 计数标签 计数状态 目标状态 状态阈值",
    "公式替代固定数值，按从左到右运算。连续属性选持续。条件支持且、或、非。",
  );
  let term = {
    src: "自身攻击",
    op: "乘",
    n: 2,
    cmp: ">=",
    join: "且",
    neg: false,
  };
  const bar = box(f, "bar");
  field(bar, term, "src", "数值来源", spec.values);
  field(bar, term, "op", "运算", ["乘", "除", "加", "减", "取小", "取大"]);
  field(bar, term, "n", "系数或比较值", "number").step = "any";
  btn(bar, "生成公式", () => set(fi.公式, term.src + term.op + term.n));
  btn(bar, "追加来源", () =>
    set(fi.公式, (v.公式 ? v.公式 + term.op : "") + term.src),
  );
  btn(bar, "追加数字", () =>
    set(fi.公式, (v.公式 ? v.公式 + term.op : "") + term.n),
  );
  field(bar, term, "cmp", "属性比较", spec.fields.比较);
  field(bar, term, "join", "条件关系", ["且", "或"]);
  field(bar, term, "neg", "取反", "checkbox");
  btn(bar, "添加条件", () =>
    set(
      fi.条件,
      (v.条件 ? v.条件 + term.join : "") +
        (term.neg ? "非" : "") +
        term.src +
        term.cmp +
        term.n,
    ),
  );
  btn(bar, "清空条件", () => set(fi.条件, ""));
  group(
    "延迟执行",
    "延迟 等待 来源死亡 控制变化 锁定延迟 锁定数值" +
      (rendered.has("事件状态") ? "" : " 事件状态"),
    "等待默认 1。锁定数值选是会在触发时保存公式值，限自身或单方玩家。默认在执行时计算。",
  );
  const other = Object.keys(v).filter((k) => !rendered.has(k));
  if (other.length)
    group(
      "其他已保存参数",
      other.join(" "),
      "切换效果后请检查这些参数是否仍适用。",
    );
}

function stateManager(body, b, id = "") {
  const spec = state.engine.v2,
    list = b.statuses;
  body.replaceChildren();
  let top = box(body, "bar");
  field(
    top,
    { id },
    "id",
    "选择状态",
    [["", "请选择"], ...options(list)],
    (i) => stateManager(body, b, i.value),
  );
  function add(d) {
    const key = crypto.randomUUID();
    list[key] = {
      ...copy(d),
      id: key,
      name: d.name ? d.name + "（副本）" : "",
    };
    stateManager(body, b, key);
  }
  btn(top, "新建状态", () => add(spec.blank), true);
  if (!id) {
    el(
      body,
      "p",
      "从上方选择一种状态进行编辑，或建立新状态。编号自动生成，更改名字不会断开已保存的引用。",
    );
    for (let kind of ["正面", "负面", "中立"]) {
      let group = section(body, kind);
      let bar = box(group, "bar");
      for (const [k, d] of Object.entries(list))
        if (d.kind === kind) btn(bar, d.name, () => stateManager(body, b, k));
    }
    return;
  }
  const d = list[id];
  btn(top, "复制状态", () => add(d));
  const info = section(body, "基本资料");
  fields(info, d, [
    ["name", "状态名称"],
    ["kind", "类别", ["正面", "负面", "中立"]],
    ["scope", "可施加给", ["通用", "玩家", "随从"]],
    ["desc", "说明", "area"],
    ["enabled", "启用", "checkbox"],
  ]);
  const image = el(info, "img");
  image.width = 56;
  image.hidden = !d.icon;
  if (d.icon)
    api("art", { key: d.icon }).then(
      (x) => (image.src = "data:image/png;base64," + x),
    );
  file(info, "上传图标", async (f) => {
    d.icon = await upload(f);
    stateManager(body, b, id);
  });
  btn(info, "移除图标", () => {
    d.icon = "";
    image.hidden = true;
  });
  const life = section(body, "层数与持续时间");
  fields(life, d, [
    ["initial", "初始层数", "number"],
    ["cap", "最大层数", "number"],
    ["turns", "持续回合 · 0 整场", "number"],
    ["stack", "重复获得", ["增加", "覆盖", "较高", "独立"]],
    ["refresh", "持续时间", ["刷新", "延长", "保持"]],
    [
      "decay",
      "衰减时机",
      ["无", "回合开始", "回合结束", "攻击后", "受击后", "生效后"],
    ],
    ["loss", "每次减少", "number"],
    ["percent", "按百分比衰减", "checkbox"],
    ["uses", "最大生效次数 · 0 不限", "number"],
    ["threshold", "达标触发层数", "number"],
    ["bound", "施加者死亡时消失", "checkbox"],
  ]);
  const red = section(body, "持有者受到伤害时转移");
  if (!d.redirect)
    btn(red, "添加伤害转移", () => {
      d.redirect = { 转移目标: "敌方玩家", 转移方式: "全部" };
      stateManager(body, b, id);
    });
  else {
    el(
      red,
      "small",
      "原目标为状态持有者，己方按施加者阵营。时长和次数沿用状态设置。动态模式填写公式。",
    );
    field(red, d, "redirectValue", "固定点数或百分比", "number");
    const grid = box(red, "fields");
    for (const k of [...spec.route, "公式"]) {
      const t = spec.fields[k],
        type =
          t === "文本"
            ? "text"
            : typeof t[0] === "number"
              ? "number"
              : [
                  ["", "不设置"],
                  ...(t === "标签"
                    ? options(b.tags)
                    : t === "系列"
                      ? options(cfg.series)
                      : t === "状态"
                        ? options(b.statuses)
                        : t),
                ];
      field(grid, d.redirect, k, k, type, (f) => {
        if (!f.value) delete d.redirect[k];
      });
    }
    btn(red, "移除伤害转移", () => {
      delete d.redirect;
      delete d.redirectValue;
      stateManager(body, b, id);
    });
  }
  const perms = section(body, "交互权限");
  fields(
    perms,
    d,
    Object.entries({
      dispel: "允许驱散",
      clean: "允许净化",
      copy: "允许复制与扩散",
      move: "允许转移与夺取",
      burst: "允许引爆",
      immune: "允许被免疫",
    }).map(([k, l]) => [k, l, "checkbox"]),
  );
  let props = section(body, "状态存在期间 · 每层属性");
  el(
    props,
    "small",
    "攻击变化等数值按层数累加。禁攻、免疫等开关填 1，留空或 0 关闭。",
  );
  let grid = box(props, "easy-fields");
  for (const k of spec.traits)
    field(grid, d.mods, k, k, "number", (i) => {
      if (!i.value || !+i.value) delete d.mods[k];
    });
  fields(props, d, [
    ["block", "沉默仅限制哪些触发 · 逗号分隔，留空全部"],
    ["protect", "庇护免疫对象", [["", "所有负面状态"], ...options(list)]],
    ["pierce", "穿透去向", ["敌方玩家", "下一随从"]],
    ["plan", "普通攻击策略", [["", "无"], ...spec.plans]],
    ["priority", "策略优先级", "number"],
    ["chance", "策略概率 %", "number"],
    ["策略状态", "策略状态", [["", "不指定"], ...options(list)]],
    ["策略标签", "策略标签", [["", "不指定"], ...options(b.tags)]],
    ["指定单位", "指定单位"],
  ]);
  const boxH = section(body, "状态触发效果");
  el(
    boxH,
    "small",
    "数值乘以当前层数。受击后可以指定事件来源。反击以持有者攻击力为基准。",
  );
  d.hooks.forEach((h, i) => {
    const row = box(boxH, "bar");
    field(row, h, "when", "时机", spec.times);
    field(row, h, "op", "执行", spec.actions, () => stateManager(body, b, id));
    field(row, h, "to", "作用对象", [
      "持有者",
      "事件来源",
      "施加者",
      "己方玩家",
      "敌方玩家",
    ]);
    field(row, h, "n", "每层数值", "number");
    if (["施加状态", "消耗状态"].includes(h.op))
      field(row, h, "state", "联动状态", [["", "请选择"], ...options(list)]);
    btn(row, "移除", () => {
      d.hooks.splice(i, 1);
      stateManager(body, b, id);
    });
  });
  btn(boxH, "新增状态效果", () => {
    d.hooks.push({ when: "回合结束", op: "伤害", n: 1, to: "持有者" });
    stateManager(body, b, id);
  });
  const links = section(body, "使用记录");
  const refs = [...Object.values(state.cards), ...Object.values(b.tokens)]
    .filter((a) => JSON.stringify(a.effects || []).includes(id))
    .map((a) => a.name);
  el(links, "p", "引用卡牌 · " + (refs.join("、") || "无"));
  el(
    links,
    "p",
    "最近一次本窗口模拟 · " +
      (window.lastStatusTest?.[d.name] ?? "暂无触发记录"),
  );
  btn(links, "保存战斗设置", apply, true);
  if (!refs.length)
    btn(links, "删除未引用状态", () => {
      if (confirm("确定删除 " + d.name + "？")) {
        delete list[id];
        stateManager(body, b);
      }
    });
}

async function manualTrial() {
  const example = await api("manualTrial");
  const form = section(main, "手动战斗 · 牌效沙盒");
  el(form, "p", "单卡按 V2.1 技能效果行填写。局面中用「测试卡」引用左侧卡，先手为 0。修改输入后从头试验。");
  el(form, "p", "预置卡有 " + example.names.join("、") + "。先激活苦命鸳鸯，再对附魔蚂蚁出牌，可测试反制嵌套。");
  const cols = box(form, "fields");
  const data = { text: example.text, scene: JSON.stringify(example.scene, null, 2), seed: 1 };
  const draft = field(cols, data, "text", "测试卡 · 战斗字段", "area");
  const scene = field(cols, data, "scene", "初始局面 · JSON", "area");
  draft.style.minHeight = scene.style.minHeight = "245px";
  field(form, data, "seed", "随机种子", "number");
  const bar = box(form, "fields");
  const status = el(form, "pre");
  const actions = box(form, "fields");
  const log = el(form, "pre");
  const detail = el(form, "details");
  el(detail, "summary", "查看解析结果与当前局面");
  const parsed = el(detail, "pre");
  let steps = [], revision = 0;
  form.oninput = () => {
    revision++;
    steps = [];
    actions.replaceChildren();
    status.textContent = "已修改，请重新校验";
    log.textContent = parsed.textContent = "";
  };
  async function run(next) {
    const id = ++revision;
    actions.replaceChildren();
    log.textContent = parsed.textContent = "";
    try {
      const text = draft.value.replace(/^(技能效果[：:])(.+)$/gmu, (_, k, v) => k + regularizeEffect(v.trim()));
      const result = await api("manualTrial", { text, seed: Number(data.seed), scene: JSON.parse(scene.value), steps: next });
      if (revision !== id) return;
      steps = next;
      const v = result.view;
      const line = row => row.map(c => c.name + (c.hp == null ? "" : " " + (c.atk == null ? "" : c.atk + "/") + c.hp) +
        (c.shield ? " 盾" + c.shield : "") +
        (c.bonuses?.持续光环 ? " 光环" + c.bonuses.持续光环 : "") +
        (c.quest ? " "+c.quest.metric+" "+c.quest.progress+"/"+c.quest.threshold : "") +
        (c.skill ? " 主动 " + c.skill.cost + "费 " + c.casts + "/" + c.skill.perTurn : "") +
        Object.entries(c.statuses || {}).map(([k,n]) => " " + k + "×" + n).join("") + (c.armed ? " 已激活" : "")).join("　") || "空";
      status.textContent = [
        result.name + " · " + result.kind + "　｜　第 " + v.turn + " 回合　席位 " + v.active + "　费用 " + v.mana + "/" + v.cap,
        "对方　" + line(v.rows[0]), "前线　" + line(v.rows[1]), "我方　" + line(v.rows[2]),
        "手牌　" + line(v.hand), v.result ? v.result.reason + (v.result.winner == null ? " · 平局" : " · 胜方 " + v.result.winner) : "选择下一步",
      ].join("\n");
      result.options.forEach((name, i) => btn(actions, name, () => run([...steps, i])));
      log.textContent = v.events.map(e => "第 " + e.turn + " 回合　" + e.card.owner + " · " + e.card.name + " " + e.action +
        (e.target ? " → " + e.target : "") + (e.damage ? " 伤害 " + e.damage : "") + (e.amount != null ? " +" + e.amount : "")).join("\n");
      parsed.textContent = JSON.stringify(result, null, 2);
    } catch (e) {
      if (id === revision) status.textContent = "校验失败 · " + e.message;
    }
  }
  function loadTrial(sample) {
    draft.value = sample.text;
    scene.value = JSON.stringify(sample.scene, null, 2);
    return run([]);
  }
  btn(bar, "载入场地与光环", () => loadTrial(example.tactics));
  btn(bar, "载入反制连锁", () => loadTrial(example));
  btn(bar, "校验并重置试验", () => run([]), true);
  btn(bar, "撤回一步", () => run(steps.slice(0, -1)));
  await run([]);
}

async function balancePanel(focusId) {
  const data = await api("manualBalance");
  const rows = Object.entries(data.cards).sort((a,b) => a[1].code.localeCompare(b[1].code));
  const series = [...new Set(rows.flatMap(([,a]) => a.series))];
  const send = (action, opts={}) => api("manualBalance",{action,rev:data.rev,base:data.base,...opts});
  main.replaceChildren();
  el(main,"h2","旧卡平衡 · 候选版 "+data.rev);
  el(main,"p",rows.length+" 张原卡 · "+series.length+" 个系列 · 已停用 "+rows.filter(([,a])=>a.disabled).length+
    " 张。保存后刷新全卡试战大厅，新局复核，已开局保持原快照。");
  const settings = {search:"",faction:"",category:"",left:series[0],right:series[1],seed:202,games:2,version:"0"};
  const utilities = el(main,"details");
  el(utilities,"summary","模拟对战与历史回滚");
  fields(utilities,settings,[["left","左方预设",series],["right","右方预设",series],["games","场次 1～1000","number"],["seed","种子","number"]]);
  const result = el(utilities,"pre");
  btn(utilities,"运行模拟",async()=>{
    result.textContent="按合法行动随机抽选，统计中…";
    try {
      const r=await send("simulate",settings);
      result.textContent=JSON.stringify(r,null,2);
    } catch(e) { result.textContent=e.message; }
  });
  field(utilities,settings,"version","历史版本",[["0","初始候选"],...data.versions.map(([n,t])=>[String(n),"版本 "+n+" · "+t])]);
  btn(utilities,"恢复为新版本",async()=>{
    if(!confirm("将整个候选池恢复到所选版本？当前版本仍可恢复。"))return;
    await send("restore",{version:Number(settings.version)});
    await balancePanel();
  });
  const split=box(main,"split");
  split.style.gridTemplateColumns="minmax(260px, 1fr) minmax(350px, 1.6fr)";
  const left=section(split,"筛选与批量编辑"),right=section(split);
  const selected=new Set();
  const types=["常规","突击","远程","狙击"];
  field(left,settings,"search","卡名、编号、标签","search",draw);
  fields(left,settings,[["faction","系列",[["","全部系列"],...series]],["category","类别",[["","全部类别"],...types,"场地","事件","反制","停用","禁带"]]],draw);
  const count=el(left,"small"), list=box(left);
  list.style.cssText="max-height:47vh;overflow:auto";
  let editing=focusId||rows[0][0];
  const batch=el(left,"details");
  el(batch,"summary","修改勾选项 · 空白不变");
  const patch={cost:"",atk:"",hp:"",type:"",guard:"",disabled:"",limit:""};
  const toggle=[["","不变"],["1","是"],["0","否"]];
  fields(batch,patch,[["cost","部署费用"],["atk","攻击力"],["hp","生命值"],["type","基础类型",["",...types]],
    ["guard","守护",toggle],["disabled","紧急停用",toggle],["limit","携带限制",[["","不变"],["0","禁带"],["1","限一"],["2","限二"],["4","按星级"]]]]);
  btn(batch,"校验并批量保存",async()=>{
    const changes={};
    for(const [k,v] of Object.entries(patch)){
      if(v==="")continue;
      if(["cost","atk","hp"].includes(k)&&!/^\d+$/.test(v))throw Error("数值应为非负整数");
      changes[k]=k==="type"?v:["guard","disabled"].includes(k)?v==="1":Number(v);
    }
    if(!selected.size||!Object.keys(changes).length)throw Error("先勾选卡片并填写修改项");
    const plan={ids:[...selected],patch:changes};
    await send("check",plan);
    if(!confirm("保存勾选的 "+selected.size+" 张卡？包含切换筛选前的勾选。"))return;
    await send("save",plan);
    await balancePanel(editing);
  },true);
  function draw(){
    list.replaceChildren();
    for(const [id,a] of rows){
      if(settings.faction&&!a.series.includes(settings.faction))continue;
      if(settings.category==="停用"?!a.disabled:settings.category==="禁带"?a.limit!==0:settings.category&&a.type!==settings.category)continue;
      if(!(a.name+a.num+a.code+a.definition.tags.join(" ")).includes(settings.search.trim()))continue;
      const row=box(list,"bar");
      const check=el(row,"input");
      check.type="checkbox";
      check.checked=selected.has(id);
      check.setAttribute("aria-label","选择"+a.name);
      check.onchange=()=>{
        if(check.checked)selected.add(id);else selected.delete(id);
        count.textContent="已勾选 "+selected.size+" 张";
      };
      btn(row,a.code+" · "+a.name+(a.disabled?" [停用]":a.limit===0?" [禁带]":""),()=>{
        editing=id;draw();edit();
      },id===editing);
      el(row,"small",a.type+(a.definition.cost==null?"":" "+a.definition.cost+"费"));
    }
    count.textContent="已勾选 "+selected.size+" 张";
  }
  function edit(){
    right.replaceChildren();
    const card=data.cards[editing],old=card.old;
    el(right,"h3",card.code+" · "+card.name+"　"+card.star+"★");
    el(right,"p",card.series.join(" / ")+" · "+card.num+" · "+card.definition.tags.join("、"));
    const legacy=el(right,"details");
    el(legacy,"summary","旧版 "+old.kind+(old.atk!=null?" · "+old.atk+" 攻 / "+old.hp+" 血":"")+" · "+old.effects.length+" 个组件");
    for(const e of old.effects)el(legacy,"p",[e.skillName,e.when,e.op,e.target,e.value,e.skillDesc].join(" · "));
    el(legacy,"pre",JSON.stringify(old.effects,null,2));
    const draft={text:card.text,disabled:card.disabled,limit:card.limit};
    const input=field(right,draft,"text","候选战斗定义","area");
    input.style.minHeight="260px";
    field(right,draft,"disabled","紧急停用，移出候选池","checkbox");
    field(right,draft,"limit","构筑限制",[[4,"按星级"],[2,"限二"],[1,"限一"],[0,"禁带"]]);
    const bar=box(right,"bar"),preview=el(right,"pre");
    function plan(){return {ids:[editing],text:draft.text,patch:{limit:draft.limit,disabled:draft.disabled}};}
    right.oninput=()=>{preview.textContent="修改后请校验";};
    btn(bar,"预览解析",async()=>{
      try{preview.textContent=JSON.stringify((await send("check",plan()))[0].parsed,null,2);}
      catch(e){preview.textContent=e.message;}
    });
    btn(bar,"保存候选",async()=>{
      const next=plan();
      await send("check",next);
      await send("save",next);
      await balancePanel(next.ids[0]);
      note("已保存至隔离候选库");
    },true);
    btn(bar,"复制填卡文本",()=>navigator.clipboard.writeText(draft.text));
  }
  draw();edit();
}

