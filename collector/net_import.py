
# -*- coding: utf-8 -*-
"""把 gate_mitm_local.py 抓到的 history_ntf.jsonl 转成桌面程序的 HistorySnapshot JSON。

输出（默认 <netdir>/net_snapshot.json）:
{
  "capturedAt": "2026-12-25T09:40:20+08:00",
  "uid": "14538756839",
  "player_id": 1653854951,
  "pools": {"弦定观测": [{"name": "..", "star": 3}, ...], ...},
  "counts": {"弦定观测": 110, ...}
}
pools 的键是 gacha_type 名（与 collector/data/capture-defaults.json 一致），
组内为 新→旧 顺序（与 OCR by_pool 的数组顺序一致）。
"""
import argparse
import collections
import datetime
import json
import os
import re

from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
from google.protobuf.json_format import MessageToDict

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
TYPE_TO_NAME = {1: "弦定观测", 2: "羁点观测", 8: "新手观测", 9: "角色常驻", 10: "灵子常驻"}


def _decoder():
    fds = descriptor_pb2.FileDescriptorSet()
    fds.ParseFromString(open(os.path.join(DATA, "net_proto.pb"), "rb").read())
    pool = descriptor_pool.DescriptorPool()
    for f in fds.file:
        pool.Add(f)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName("Protocal.Cs.SCGachaHistoryNtf"))


def _load_maps():
    hero = json.load(open(os.path.join(DATA, "net_hero.json"), encoding="utf-8"))
    soul = json.load(open(os.path.join(DATA, "net_soul.json"), encoding="utf-8"))
    gacha = json.load(open(os.path.join(DATA, "net_gacha.json"), encoding="utf-8"))
    hn = hero["texts"]["zh-CN"]; sn = soul["texts"]["zh-CN"]
    hero_map = {str(r["id"]): (hn.get(str(r.get("name")), str(r["id"])), r.get("rarity")) for r in hero["rows"]}
    soul_map = {str(r["id"]): (sn.get(str(r.get("name")), str(r["id"])), r.get("rarity")) for r in soul["rows"]}
    gmap = {int(r["gachaId"]): int(r["gachaType"]) for r in gacha["rows"]}
    return hero_map, soul_map, gmap


def _item_draw(it, hero_map, soul_map):
    typ = int(it.get("item_type", 0))
    iid = str(it.get("item_id", ""))
    if typ == 1:
        name, rarity = hero_map.get(iid, (iid, None))
    elif typ == 9:
        name, rarity = soul_map.get(iid, (iid, None))
    else:
        name, rarity = iid, None
    star = (rarity + 1) if isinstance(rarity, int) else None
    return {"name": name, "star": star}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("netdir", help="GACHA_NET_DIR (local_mitm.log / history_ntf.jsonl)")
    ap.add_argument("--out", default=None)
    opts = ap.parse_args()
    netdir = os.path.abspath(opts.netdir)
    out = opts.out or os.path.join(netdir, "net_snapshot.json")

    hist_path = os.path.join(netdir, "history_ntf.jsonl")
    if not os.path.exists(hist_path):
        print("NET_IMPORT_EMPTY no history_ntf.jsonl at", hist_path)
        return 2

    Ntf = _decoder()
    hero_map, soul_map, gmap = _load_maps()
    records = {}
    expected = {}
    last_type = None
    with open(hist_path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            h = json.loads(line)
            if h.get("gacha_type") is not None:
                last_type = int(h["gacha_type"])
            try:
                m = Ntf(); m.ParseFromString(bytes.fromhex(h["pt"]))
                d = MessageToDict(m, preserving_proto_field_name=True)
            except Exception:
                continue
            its = d.get("items", [])
            if its:
                tp = gmap.get(int(its[0].get("pool_id", 0)))
                if tp is not None:
                    expected[tp] = max(expected.get(tp, 0), int(h.get("total_count") or 0))
            for rec in its:
                records[rec["record_id"]] = rec
    if not records:
        print("NET_IMPORT_EMPTY no history records")
        return 2

    bytype = collections.defaultdict(list)
    unknown = 0
    for rec in records.values():
        pid = int(rec.get("pool_id", 0))
        gtype = gmap.get(pid)
        if gtype is None:
            # fallback: pool_id ranges from the known table (1001/1002 -> 1, 2001/2002 -> 2, 8001 -> 8, 9001 -> 9, 10001 -> 10)
            gtype = {1001:1,1002:1,2001:2,2002:2,8001:8,9001:9,10001:10}.get(pid)
        if gtype is None:
            unknown += 1; continue
        bytype[gtype].append(rec)

    pools = {}; counts = {}
    for gtype, name in TYPE_TO_NAME.items():
        arr = bytype.get(gtype, [])
        arr.sort(key=lambda r: (int(r["gacha_time"]), int(r["record_id"])), reverse=True)
        draws = []
        for rec in arr:
            for it in rec.get("item", []):
                draws.append(_item_draw(it, hero_map, soul_map))
        pools[name] = draws
        counts[name] = len(draws)

    uid = ""; pid = 0
    try:
        lg = open(os.path.join(netdir, "local_mitm.log"), encoding="utf-8", errors="ignore").read()
        mm = re.findall(r"PLAYER player_id=(\d+) UID=(\d+)", lg)
        if mm:
            pid = int(mm[-1][0]); uid = mm[-1][1]
    except Exception:
        pass

    complete = all(counts[name] > 0 and expected.get(gtype) == counts[name] for gtype, name in TYPE_TO_NAME.items())
    snap = {
        "capturedAt": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "uid": uid or None,
        "player_id": pid,
        "pools": pools,
        "counts": counts,
        "recordCount": len(records),
        "complete": complete,
        "expected": expected,
        "current": last_type,
    }
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(snap, fh, ensure_ascii=False, indent=1)
    shown_uid = ("*" * len(uid)) if len(uid) <= 5 else (uid[:3] + "*" * (len(uid) - 5) + uid[-2:]) if uid else ""
    print("NET_IMPORT_OK", out, "uid=" + shown_uid, "counts=" + json.dumps(counts, ensure_ascii=False), "unknown_pool=" + str(unknown), "complete=" + str(complete))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())