#!/usr/bin/env python3
"""親エリアのリストを保存済みの子エリアから、保存 (フォロー) を外す。

保存済みリストが増えすぎると Google マップアプリで一部のリストが表示されなくなるため、減らす。

方針:
- 先に端末の保存済みリストを全件スキャンし、削除対象を決めてから削除する。
- 祖先エリア (銀座なら中央区) のリストが 1 件でも保存済みなら、そのエリアのリストを削除する。
- 都道府県・都市圏 (東京都・東京・京都都市圏) は親として扱わない。
  扱うと 23 区まで消えてしまうため。
- トレンド / 地元で人気 を保存済みのエリアはよく行くエリアなので、削除しない。
- 同名の区 (北区等) は端末上で見分けられないため、候補の所在地すべてで祖先が保存済みのときだけ削除する。
- 所在地を決められないエリア (locations.py に無い海外エリア等) は削除しない。

削除は不可逆 (確認ダイアログも Undo も無い)。
復旧は共有 URL からの再フォローのみ。
Firestore には触らない。

`DRY=1` で削除対象の表示だけ行う。
`python3 scripts/collect/delete_lists.py check` で判定ロジックの自己チェックが走る (端末不要)。
"""
import os
import re
import sys
import time

# locations は親ディレクトリ (scripts/) にある。
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fetch_share_urls as g  # noqa: E402
import locations as L  # noqa: E402

g.DEV = os.environ.get("DEV", g.DEV)
LIMIT = int(os.environ.get("LIMIT", "0"))  # 0 なら全件。削除件数の上限
DRY = os.environ.get("DRY") == "1"
KEEP_KINDS = ("トレンド", "地元で人気")  # これを保存済みのエリアは削除しない

# エリア自身の住所 (所在地 + エリア名) -> エリア名。親を引くのに使う。
# 都道府県・都市圏はここに入れないので親にならない。
# 区は WARDS に無くても繁華街の親として DISTRICTS に出てくる (名古屋市中村区等) ので両方から拾う。
ADDR = {L.full(c): c for c in L.city_pref}
ADDR.update({L.full(c) + w: w for c, ws in L.WARDS.items() for w in ws})
ADDR.update({L.full(c) + w: w for c, w in L.DISTRICTS if c != w})


def candidate_locs(area):
    """エリアの所在地の候補。同名の区は複数になる。"""
    if area in L.AMBIGUOUS:
        return [L.full(c) for c, ws in L.WARDS.items() if area in ws]
    loc = L.resolve(area)
    return [loc] if loc else []


def ancestors(loc):
    """所在地から祖先エリア名を近い順に返す。"""
    out = []
    while loc in ADDR:
        p = ADDR[loc]
        out.append(p)
        loc = loc[:-len(p)]
    return out


def plan(names):
    """保存済みリスト名の集合から、削除するリスト名の集合を返す。"""
    areas = {n.split(": ", 1)[0] for n in names if ": " in n}
    keep = {n.split(": ", 1)[0] for n in names if n.endswith(KEEP_KINDS)}
    drop = set()
    for a in areas - keep:
        locs = candidate_locs(a)
        if locs and all(any(p in areas for p in ancestors(loc)) for loc in locs):
            drop.add(a)
    return {n for n in names if n.split(": ", 1)[0] in drop}


def scroll_to_end(y1, y2, ms, on_dump=None):
    """画面の中身が変わらなくなるまでスワイプを繰り返す。dump のたびに on_dump(xml) を呼ぶ。

    保存済みタブはフォロー中リストの下に「付近の保存した場所」等が続くので、リスト項目の有無では端を判定できない。
    テキストの並びが 2 回続けて変わらなければ端とみなす。
    """
    prev, stable = None, 0
    for _ in range(400):  # 画面を見失ったときの無限ループ除け
        xml = g.dump()
        if xml:  # 空振りした dump は判定に使わない
            if on_dump:
                on_dump(xml)
            sig = [(t, d) for t, d, _b in g.iter_nodes(xml)]
            stable = stable + 1 if sig == prev else 0
            if stable >= 2:
                return
            prev = sig
        g.swipe(540, y1, 540, y2, ms)
        time.sleep(1)
    sys.exit("端に到達できないため中止 (スキャンが不完全なまま削除しない)")


def scan():
    """保存済みリストの名前を全件集める。

    オプションボタンの content-desc から直接拾うので、画面端やナビ帯の項目も取りこぼさない。
    """
    scroll_to_end(500, 1900, 300)  # 先頭へ。上方向は慣性で飛んでも困らないので速く送る
    seen = set()

    def collect(xml):
        for _t, d, _b in g.iter_nodes(xml):
            m = re.match(r"^(.*?)\s*に関するオプション$", d)
            if m:
                seen.add(m.group(1).strip())

    scroll_to_end(1900, 1300, 800, collect)
    return seen


def delete_one(name, pt):
    """1 件をフォロー解除する。成功なら (True, "")。"""
    g.tap(pt)
    time.sleep(2)
    dele = g.find_text(g.dump(), "リストを削除")
    if not dele:
        return False, "メニューが開かない"
    before = sum(n == name for n, _ in g.list_options(g.dump()))
    g.tap(dele)
    # フォロー解除中はリストが一時的に 0 件になり、数秒後に再表示されて先頭へ戻る。
    # 0 件の瞬間を「消えた」と誤判定しないよう、再表示されてから対象の消失を確認する。
    # 同名の区は複数並ぶことがあるので、見えている件数が減ったかで判定する。
    for _ in range(12):
        time.sleep(1)
        items = g.list_options(g.dump())
        if items and sum(n == name for n, _ in items) < max(before, 1):
            return True, ""
    return False, "削除確認できず"


def main():
    if not g.ensure_list_screen():
        print("リスト画面を用意できなかったため中止")
        return 1
    names = scan()
    targets = plan(names)
    # locations.py に無いエリアは親を辿れず黙って残るので、判定から漏れたことを知らせる。
    unknown = sorted({n.split(": ", 1)[0] for n in names if ": " in n and not candidate_locs(n.split(": ", 1)[0])})
    if unknown:
        print(f"警告: 所在地を決められず判定できないエリア (locations.py に追加すること): {', '.join(unknown)}")
    print(f"保存済み {len(names)} 件 / 削除対象 {len(targets)} 件")
    for n in sorted(targets):
        print(f"  {n}")
    if DRY or not targets:
        return 0

    remaining = set(targets)
    fails = {}
    deleted = 0
    prev = None
    just_deleted = False
    g.ensure_list_screen()
    for _loop in range(20000):
        xml = g.dump()
        if not xml:
            continue
        items = g.list_options(xml)
        if not items and just_deleted:
            # フォロー解除直後の一時的な 0 件かもしれない。
            # am start を連打すると ANR を招くので、まず待って再 dump する。
            time.sleep(5)
            if not g.list_options(g.dump()) and not g.ensure_list_screen():
                print("リスト画面を復元できないため終了")
                break
            continue
        just_deleted = False

        todo = [(n, p) for n, p in items if n in remaining and fails.get(n, 0) < 2]
        if not todo:
            # 対象が離れて並ぶと、スワイプ回数の上限で打ち切ったときに途中で止まってしまう。
            # リスト項目が画面から消えたか、スワイプしても画面が変わらなければ最下部とみなす。
            sig = [(t, d) for t, d, _b in g.iter_nodes(xml)]
            if not items or sig == prev:
                print("最下部に到達")
                break
            prev = sig
            g.swipe(540, 1900, 540, 1300, 800)
            time.sleep(1)
            continue

        prev = None
        name, pt = todo[0]
        ok, reason = delete_one(name, pt)
        just_deleted = ok
        if ok:
            deleted += 1
            print(f"[{deleted}] delete {name}")
            # 同名の区が複数あれば残りも対象なので remaining からは外さない。
            if name.split(": ", 1)[0] not in L.AMBIGUOUS:
                remaining.discard(name)
        else:
            fails[name] = fails.get(name, 0) + 1
            print(f"[FAIL {fails[name]}/2] {name}: {reason}")
            if not g.ensure_list_screen():
                print("リスト画面を復元できないため終了")
                break
        if LIMIT and deleted >= LIMIT:
            print(f"LIMIT={LIMIT} に到達したため終了")
            break

    print(f"完了: 削除 {deleted} 件 / 未削除 {len(remaining)} 件")
    return 0


def check():
    names = {
        "中央区: トップリスト", "銀座: トップリスト",                  # 中央区は同名 (大阪) の祖先が無いので残る
        "港区: トップリスト", "六本木: トップリスト",
        "墨田区: トップリスト", "墨田区: トレンド", "両国: トップリスト",  # 墨田区は例外だが両国は消える
        "五反田: トレンド", "五反田: トップリスト", "品川区: トップリスト",  # 五反田自身が例外
        "東京都: トップリスト", "江東区: トップリスト",                   # 東京都は親にならない
        "京都市: トップリスト", "北区: トップリスト", "東山区: トップリスト", "祇園: トップリスト",
        "名古屋市: トップリスト", "伏見: トップリスト",                   # 祖父母 (名古屋市) が保存済み
        "名駅: トップリスト",                                           # 中村区は DISTRICTS にしか無い
        "新北: トップリスト", "行った",
    }
    got = plan(names)
    assert got == {"銀座: トップリスト", "六本木: トップリスト", "東山区: トップリスト",
                   "祇園: トップリスト", "伏見: トップリスト", "両国: トップリスト",
                   "名駅: トップリスト"}, sorted(got)
    assert ancestors("愛知県名古屋市中区") == ["中区", "名古屋市"]
    assert ancestors("東京都中央区") == ["中央区"]
    print("delete_lists.py の自己チェック OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        check()
    else:
        sys.exit(main())
