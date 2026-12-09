"""Firestore の所在地を locations.py に合わせる。

locations.py でエリアの置き場所を変えた (台湾に縣の段を入れたなど) 後に流す。
所在地はドキュメント ID に入っているので、食い違うドキュメントは新しい ID に写してから古い方を消す。

  python3 scripts/restore/relocate.py          # 食い違いを一覧するだけ。何も書き換えない
  python3 scripts/restore/relocate.py --apply  # 写して消す
"""
import sys

sys.path.insert(0, "scripts")
import locations  # noqa: E402
import store  # noqa: E402


def plan(rows, resolve):
    """(古い ID, 新しい ID, 新しい本体) の列と、所在地が決まらないエリアの集合を返す。"""
    moves, unknown = [], set()
    for r in rows:
        # 同名の区は今の所在地を手掛かりにしないと決まらない。
        loc = resolve(r["area"], r["loc"])
        if not loc:
            unknown.add(r["area"])
        elif loc != r["loc"]:
            body = {k: v for k, v in r.items() if k != "id"} | {"loc": loc, "pref": store.pref_of(loc)}
            moves.append((r["id"], store.doc_id(loc, r["name"]), body))
    return moves, unknown


def main(apply):
    moves, unknown = plan(store.all_lists(), locations.resolve)
    for old, new, _ in moves:
        print(f"{old} -> {new}")
    print(f"食い違い {len(moves)} 件 / 所在地が決まらないエリア {len(unknown)} 件")
    if unknown:
        print("  " + ", ".join(sorted(unknown)))
    if not apply or not moves:
        return
    # 先に新しい方を書き、書けてから古い方を消す。途中で落ちても消えるリストは出ない。
    store.upsert((new, body) for _, new, body in moves)
    for old, _, _ in moves:
        store.db().collection(store.LISTS).document(old).delete()
    print(f"写して消した: {len(moves)} 件")


def check():
    rows = [
        {"id": "台湾|彰化市: トレンド", "name": "彰化市: トレンド", "area": "彰化市", "loc": "台湾", "url": "u"},
        {"id": "台湾宜蘭県|礁渓: トレンド", "name": "礁渓: トレンド", "area": "礁渓", "loc": "台湾宜蘭県", "url": "u"},
        {"id": "東京都|北区: トレンド", "name": "北区: トレンド", "area": "北区", "loc": "東京都", "url": "u"},
        {"id": "台湾|謎: トレンド", "name": "謎: トレンド", "area": "謎", "loc": "台湾", "url": "u"},
    ]
    moves, unknown = plan(rows, locations.resolve)
    assert [(o, n) for o, n, _ in moves] == [("台湾|彰化市: トレンド", "台湾彰化県|彰化市: トレンド")], moves
    assert moves[0][2]["loc"] == "台湾彰化県" and moves[0][2]["pref"] == "台湾" and "id" not in moves[0][2]
    assert unknown == {"謎"}, unknown
    print("relocate.py の自己チェック OK")


if __name__ == "__main__":
    check()
    main("--apply" in sys.argv[1:])
