"""端末の Google マップを 1 手ずつ動かし、そのたびに画面をダンプする。

自動の収集スクリプトでは開けないエリアのページ (台湾など) を、画面を見ながら手で辿るために使う。
台湾では検索で開くページによってリストのカードが出ないので、カードが出る場所ページの共有 URL を open で開くのが確実。

  python3 scripts/collect/screen.py                      # 今の画面をダンプする
  python3 scripts/collect/screen.py add https://maps.app.goo.gl/...  # リストの URL からそのエリアの 3 種類を記録する
  python3 scripts/collect/screen.py geo 25.04,121.56 台北  # その座標を起点に検索する
  python3 scripts/collect/screen.py search 25.13,121.74 基隆  # 検索ボックスに貼り付けて候補を出す
  python3 scripts/collect/screen.py open https://maps.app.goo.gl/...  # 共有 URL を開く
  python3 scripts/collect/screen.py tap 370 615
  python3 scripts/collect/screen.py swipe 540 2000 540 600  # 縦に送る。横は 900 y 200 y
  python3 scripts/collect/screen.py back | enter
  python3 scripts/collect/screen.py record "台北: トレンド"   # 開いているリストの共有 URL を Firestore に記録する

ダンプは、文字か説明の付いた要素を「(中心の x, y) 文字 | 説明」の形で 1 行ずつ出す。
"""
import re
import sys
import time
import urllib.parse

sys.path[:0] = ["scripts", "scripts/collect"]
import fetch_missing_lists as m  # noqa: E402

SEARCH_BOX = (355, 140)  # 地図の画面の「ここで検索」
LIST_TITLE = re.compile(r"^.+: (?:%s)$" % "|".join(m.TYPES))


def view(uri):
    m.adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", f"'{uri}'")


def list_title(xml):
    """リスト詳細画面の見出し (「台北: トップリスト」など) を返す。"""
    return next((t for t, _d, b in m.iter_nodes(xml) if b and LIST_TITLE.match(t)), None)


def settle():
    """ページかリストが開くまで待つ。直前の画面を取り違えないよう少し待ってから見始める。"""
    time.sleep(2)
    return m.wait_for(lambda x: m.on_place_page(x) or list_title(x), timeout=10)[0]


def show(xml=None):
    for t, d, b in m.iter_nodes(xml or m.dump()):
        s = " | ".join(x for x in (t, d) if x)
        if s and b:
            print(m.center(b), s[:90])


def record(name, xml=None):
    import locations
    import store

    xml = xml or m.dump()
    if not m.find_text(xml, name):
        sys.exit(f"画面に {name} が出ていない。リストの画面を開いてから実行すること")
    loc = locations.resolve(name.rsplit(": ", 1)[0])
    if not loc:
        sys.exit(f"{name} の所在地が locations.py に無い")
    url, reason = m.share_url_here(xml)
    if not url:
        sys.exit(f"共有 URL が取れない: {reason}")
    store.upsert([(store.doc_id(loc, name), store.build(name, url, loc))])
    m.key(4)  # 共有の後に開いたままのリストの画面を閉じ、エリアのページに戻る
    print(f"{loc} {name}\t{url}", flush=True)


def add(url):
    """リストの URL を開いて記録し、同じエリアの残りの種類もエリアのページから探して記録する。"""
    import locations
    import store

    view(url)
    time.sleep(2)
    xml, name = m.wait_for(list_title, timeout=12)
    if not name:
        show(xml)
        sys.exit("リストの見出しが出ない。上のダンプを見て、リストの URL か確かめること")
    area = name.rsplit(": ", 1)[0]
    loc = locations.resolve(area)
    if not loc:
        sys.exit(f"{name}: 所在地が決まらない。locations.py に {area} を足してから再実行すること")

    done = {(r["name"], r["loc"]) for r in store.all_lists()}
    if (name, loc) in done:
        print(f"{loc} {name}\t記録済み", flush=True)
    else:
        record(name, xml)
    for kind in m.TYPES:
        other = f"{area}: {kind}"
        if (other, loc) in done or other == name:
            continue
        got, reason = m.grab(other, loc)
        if got:
            store.upsert([(store.doc_id(loc, other), store.build(other, got, loc))])
            print(f"{loc} {other}\t{got}", flush=True)
        else:
            print(f"FAIL {loc} {other}: {reason}", flush=True)
            if reason == m.NO_CAROUSEL:
                break


def main(a):
    if not a:
        return show()
    cmd = a[0]
    xml = None
    if cmd == "record":
        return record(a[1])
    if cmd == "add":
        return add(a[1])
    if cmd == "geo":
        # geo:0,0 だと現在地 (日本) の近くを探すので、目的地の座標を起点にする。
        view(f"geo:{a[1]}?q={urllib.parse.quote(a[2])}")
        xml = settle()
    elif cmd == "search":
        # 検索ボックスにしか出ない候補 (「基隆 / 台湾 基隆市 仁愛区」など) を出す。
        # adb の input text は日本語を打てないので、クリップボードから貼り付ける。
        for _ in range(3):
            m.key(4)
            time.sleep(1)
        view(f"geo:{a[1]}")
        time.sleep(6)
        m.clip_write(a[2])
        m.tap(SEARCH_BOX)
        time.sleep(2)
        m.key(279)  # KEYCODE_PASTE
        time.sleep(3)
    elif cmd == "open":
        view(a[1])  # ユーザーが共有した場所やリストの URL (maps.app.goo.gl) を開く
        xml = settle()
    elif cmd == "tap":
        m.tap((int(a[1]), int(a[2])))
        time.sleep(2)  # dump は画面が落ち着くまで待つので、ここは短くてよい
    elif cmd == "swipe":
        m.swipe(*map(int, a[1:5]), 300)
        time.sleep(1)
    elif cmd == "back":
        m.key(4)
        time.sleep(1)
    elif cmd == "enter":
        m.key(66)
        xml = settle()
    else:
        sys.exit(__doc__)
    show(xml)


if __name__ == "__main__":
    main(sys.argv[1:])
