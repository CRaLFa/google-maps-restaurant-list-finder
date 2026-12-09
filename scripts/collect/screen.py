"""端末の Google マップを 1 手ずつ動かし、そのたびに画面をダンプする。

自動の収集スクリプトでは開けないエリアのページ (台湾など) を、画面を見ながら手で辿るために使う。
台湾では検索で開くページによってリストのカードが出ないので、カードが出る場所ページの共有 URL を open で開くのが確実。

  python3 scripts/collect/screen.py                      # 今の画面をダンプする
  python3 scripts/collect/screen.py geo 25.04,121.56 台北  # その座標を起点に検索する
  python3 scripts/collect/screen.py search 25.13,121.74 基隆  # 検索ボックスに貼り付けて候補を出す
  python3 scripts/collect/screen.py open https://maps.app.goo.gl/...  # 共有 URL を開く
  python3 scripts/collect/screen.py tap 370 615
  python3 scripts/collect/screen.py swipe 540 2000 540 600  # 縦に送る。横は 900 y 200 y
  python3 scripts/collect/screen.py back | enter
  python3 scripts/collect/screen.py record "台北: トレンド"   # 開いているリストの共有 URL を Firestore に記録する

ダンプは、文字か説明の付いた要素を「(中心の x, y) 文字 | 説明」の形で 1 行ずつ出す。
"""
import sys
import time
import urllib.parse

sys.path[:0] = ["scripts", "scripts/collect"]
import fetch_missing_lists as m  # noqa: E402

SEARCH_BOX = (355, 140)  # 地図の画面の「ここで検索」


def view(uri):
    m.adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", f"'{uri}'")


def show():
    for t, d, b in m.iter_nodes(m.dump()):
        s = " | ".join(x for x in (t, d) if x)
        if s and b:
            print(m.center(b), s[:90])


def record(name):
    import locations
    import store

    if not m.find_text(m.dump(), name):
        sys.exit(f"画面に {name} が出ていない。リストの画面を開いてから実行すること")
    loc = locations.resolve(name.rsplit(": ", 1)[0])
    if not loc:
        sys.exit(f"{name} の所在地が locations.py に無い")
    known = {r["url"] for r in store.all_lists() if r.get("url")}
    url, reason = m.share_url_here(known)
    if not url:
        sys.exit(f"共有 URL が取れない: {reason}")
    store.upsert([(store.doc_id(loc, name), store.build(name, url, loc))])
    m.key(4)  # 共有の後に開いたままのリストの画面を閉じ、エリアのページに戻る
    print(f"{loc} {name}\t{url}")


def main(a):
    if not a:
        return show()
    cmd = a[0]
    if cmd == "record":
        return record(a[1])
    if cmd == "geo":
        # geo:0,0 だと現在地 (日本) の近くを探すので、目的地の座標を起点にする。
        view(f"geo:{a[1]}?q={urllib.parse.quote(a[2])}")
        time.sleep(8)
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
        view(a[1])  # ユーザーが共有した場所の URL (maps.app.goo.gl) を開く
        time.sleep(8)
    elif cmd == "tap":
        m.tap((int(a[1]), int(a[2])))
        time.sleep(5)
    elif cmd == "swipe":
        m.swipe(*map(int, a[1:5]), 300)
        time.sleep(2)
    elif cmd == "back":
        m.key(4)
        time.sleep(3)
    elif cmd == "enter":
        m.key(66)
        time.sleep(6)
    else:
        sys.exit(__doc__)
    show()


if __name__ == "__main__":
    main(sys.argv[1:])
