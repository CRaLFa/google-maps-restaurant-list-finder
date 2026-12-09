// web/index.html のツリー構築 (buildAreas / buildTree) を実データで検証する。
// 所在地からの階層の組み立ては壊れても画面が出てしまうため、形を機械的に確かめる。
// 実行: node cmd/server/tree_check.js (リポジトリ直下から)
const fs = require("fs");
const vm = require("vm");

// index.html の <script> をそのまま読み込んで動かす。DOM と fetch はスタブで足りる。
const src = fs.readFileSync("cmd/server/web/index.html", "utf8").match(/<script>([\s\S]*)<\/script>/)[1];
const stub = new Proxy({}, { get: (t, k) => (k === "value" ? "" : () => stub), set: () => true });
const ctx = vm.createContext({
  document: { getElementById: () => stub, createElement: () => stub, head: stub },
  fetch: () => new Promise(() => {}),
  setTimeout, clearTimeout, console,
});
// let 宣言は vm のグローバルに載らないので、取り出す口を足しておく。
vm.runInContext(src + "\nglobalThis.getRoots = () => roots;\nglobalThis.getAreas = () => areas;", ctx);

// サーバの muniRank と同じ表を組む。こちらは絞り込まず全件を渡す。
const order = {};
for (const line of fs.readFileSync("cmd/server/muni-order.txt", "utf8").trim().split("\n")) {
  const [code, path] = line.split("\t");
  if (!(path in order)) order[path] = +code;   // 同名パスはコードの小さい方を採る
}

// /api/lists 相当の行をフィクスチャとして埋め込む。
// 実データ (data/) は公開リポジトリに載せないので、検証したい形だけを持つ作り物にしている。
// 地名と階層は本物だが、座標と URL は並び順を確かめるための作り物。
// 各行は [エリア名, 所在地, 緯度, リストの種類...]。
const FIXTURE = [
  ["札幌市", "北海道", 43.06],
  ["東京都", "東京都", 35.69],
  ["東京", "東京都", 35.68],
  ["中央区", "東京都", 35.67],
  ["八王子市", "東京都", 35.66],
  // 種類をわざと崩した順に並べ、トップリスト → 地元で人気 → トレンド に並べ直されるかを見る。
  ["池袋", "東京都豊島区", 35.73, "トレンド", "トップリスト", "地元で人気"],
  ["上野", "東京都台東区", 35.71],
  ["名古屋市", "愛知県", 35.18],
  ["中区", "愛知県名古屋市", 35.20],
  ["千種区", "愛知県名古屋市", 35.17],
  ["名駅", "愛知県名古屋市中村区", 35.15],
  ["伏見", "愛知県名古屋市中区", 35.172],
  ["大須", "愛知県名古屋市中区", 35.160],
  ["栄", "愛知県名古屋市中区", 35.150],
  ["那覇市", "沖縄県", 26.21],
  ["新北", "台湾", 25.09],
  ["台北", "台湾", 25.05],
  ["西門", "台湾台北", 25.04],
];
const PREF = /^(北海道|東京都|大阪府|京都府|台湾|.{2,3}?県)/;
const rows = FIXTURE.flatMap(([area, loc, lat, ...kinds]) =>
  (kinds.length ? kinds : ["トップリスト"]).map(kind => ({
    name: `${area}: ${kind}`, area, kind, loc, pref: PREF.exec(loc)[0],
    url: "https://example.com/" + encodeURIComponent(area + kind), lat, lng: 135,
  })));

ctx.buildAreas({ lists: rows, order });
const roots = ctx.getRoots();

const count = n => (n.area ? 1 : 0) + n.children.reduce((s, c) => s + count(c), 0);
const depth = n => 1 + Math.max(0, ...n.children.map(depth));
// エリア名を根から辿って "東京都 > 豊島区 > 池袋" の形にする。
const pathOf = (nodes, area, trail = []) => {
  for (const n of nodes) {
    const t = [...trail, n.label];
    if (n.area && n.area.area === area) return t.join(" > ");
    const found = pathOf(n.children, area, t);
    if (found) return found;
  }
  return null;
};

const total = roots.reduce((s, r) => s + count(r), 0);
const fail = [];
const eq = (got, want, what) => { if (got !== want) fail.push(`${what}: ${got} (期待 ${want})`); };

eq(total, FIXTURE.length, "エリア数");
eq(roots.length, 5, "都道府県・国の数");
eq(pathOf(roots, "池袋"), "東京都 > 豊島区 > 池袋", "池袋の階層");
eq(pathOf(roots, "栄"), "愛知県 > 名古屋市 > 中区 > 栄", "栄の階層");
eq(pathOf(roots, "上野"), "東京都 > 台東区 > 上野", "上野の階層 (台東区はリスト無しの中間ノード)");
// 東京都 のリストは 東京 のリストとパスが前方一致するため、素朴な推測だと 東京 > 都 に化ける。
eq(pathOf(roots, "東京都"), "東京都", "東京都のリストの階層 (根の都道府県ノードそのもの)");
eq(pathOf(roots, "東京"), "東京都 > 東京", "東京のリストの階層");
// リストの並びは トップリスト → 地元で人気 → トレンド の固定順。
const kindOrder = ["トップリスト", "地元で人気", "トレンド"];
const badOrder = ctx.getAreas().filter(a => {
  const r = a.lists.map(l => kindOrder.indexOf(l.kind));
  return r.some((v, i) => i > 0 && v < r[i - 1]);
});
eq(badOrder.length, 0, `リストの並び順が崩れているエリア (例: ${badOrder[0]?.area})`);
eq(roots[0].label, "北海道", "先頭の都道府県");
// 台湾は全国地方公共団体コードを持たないので、都道府県の後に並ぶ。
eq(roots.at(-2).label, "沖縄県", "末尾の都道府県");
eq(roots.at(-1).label, "台湾", "都道府県の後の国");
eq(pathOf(roots, "西門"), "台湾 > 台北 > 西門", "西門の階層");

// 都道府県・市区町村は全国地方公共団体コード順。
// フィクスチャの緯度は、緯度順に並べるとコード順と食い違うように選んである。
// 同名の区 (中区・北区) があるのでフルパスで引く。
const childrenOf = (nodes, path) => {
  for (const n of nodes) {
    if (n.path === path) return n.children.map(c => c.label);
    const found = childrenOf(n.children, path);
    if (found) return found;
  }
  return null;
};
eq(childrenOf(roots, "東京都").join(" "), "中央区 台東区 豊島区 八王子市 東京",
  "東京都の子 (特別区 → 市 のコード順、表に無い 東京 は末尾)");
eq(childrenOf(roots, "愛知県名古屋市").join(" "), "千種区 中村区 中区",
  "名古屋市の子 (政令市の区のコード順)");
// 表に無い繁華街などのエリアは従来どおり北から南。
eq(childrenOf(roots, "愛知県名古屋市中区").join(" "), "伏見 大須 栄",
  "名古屋市中区の子 (エリアは緯度の降順)");

// 収集直後で座標がまだ無いエリアが混じっても、並び順が NaN 汚染されないこと。
// (混じると resolveLat の Math.max が NaN になり、その枝から上の並びが全部壊れた)
const extra = { name: "新エリア: トップリスト", area: "新エリア", kind: "トップリスト",
                loc: "三重県", pref: "三重県", url: "https://example.com/x" };
ctx.buildAreas({ lists: [...rows, extra], order });
const roots2 = ctx.getRoots();
eq(roots2[0].label, "北海道", "座標なしエリア混在時の先頭の都道府県");
eq(roots2.at(-2).label, "沖縄県", "座標なしエリア混在時の末尾の都道府県");
eq(roots2.filter(r => Number.isNaN(r.lat)).length, 0, "代表緯度が NaN になった都道府県");

if (fail.length) {
  console.error("NG\n" + fail.join("\n"));
  process.exit(1);
}
console.log(`OK エリア ${total} / 都道府県 ${roots.length} / 最大深さ ${Math.max(...roots.map(depth))}`);
