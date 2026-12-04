#!/usr/bin/env python3
"""壊れたモデルのパターン集（集約の中の壊れ a* / 集約のあいだの壊れ b* / 極端なモデル c*）。

test_dml_to_quint.py が、変換器の警告・生成物の型検査・TLC の結果を確かめるのに使う。
基準のモデルは「注文（Order）が支払われたら在庫（Stock）を出荷する」。在庫の登録は利用者の任意の操作なので、
基準でも liveness（支払い済みならいずれ出荷）は破れる（在庫が未登録なら引当が拒否される）。

使い方: build_pattern("b06_policy_cycle_hides_liveness") → DML の dict。PATTERNS は名前 → 説明。
書き出し: python3 broken_models.py <dir> で <dir>/<name>.dml.yaml を作る（手で dmlctl にかけるとき）。
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path


def base():
    return {
        "contexts": [{"name": "o", "aggs": ["Order", "Stock"]}],
        "narratives": [{"id": "happy", "kind": "happy", "entry": "客が注文する", "prose": "x"}],
        "aggregates": [
            {"name": "Order", "ctx": "o", "states": ["PLACED", "PAID", "CANCELLED"],
             "transitions": [{"from": "NONE", "to": "PLACED", "via": "PlaceOrder"},
                             {"from": "PLACED", "to": "PAID", "via": "PayOrder"},
                             {"from": "PLACED", "to": "CANCELLED", "via": "CancelOrder"}]},
            {"name": "Stock", "ctx": "o", "states": ["FREE", "RESERVED", "SHIPPED"],
             "transitions": [{"from": "NONE", "to": "FREE", "via": "OpenStock"},
                             {"from": "FREE", "to": "RESERVED", "via": "Reserve"},
                             {"from": "RESERVED", "to": "SHIPPED", "via": "Ship"}]},
        ],
        "scenarios": [
            {"name": "客が注文する", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "PlaceOrder", "evt": "OrderPlaced", "next": "客が支払う"},
            {"name": "客が支払う", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "PayOrder", "evt": "OrderPaid"},
            {"name": "客が取り消す", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "CancelOrder", "evt": "OrderCancelled"},
            {"name": "係が在庫を登録する", "ctx": "o", "actor": "U", "agg": "Stock", "cmd": "OpenStock", "evt": "StockOpened"},
            {"name": "システムが在庫を引き当てる", "ctx": "o", "actor": "System", "agg": "Stock", "cmd": "Reserve", "evt": "StockReserved"},
            {"name": "システムが出荷する", "ctx": "o", "actor": "System", "agg": "Stock", "cmd": "Ship", "evt": "StockShipped"},
        ],
        "policies": [
            {"name": "ReserveOnPlaced", "ctx": "o", "trg": "OrderPlaced", "agg": "Stock", "cmd": "Reserve"},
            {"name": "ShipOnPaid", "ctx": "o", "trg": "OrderPaid", "agg": "Stock", "cmd": "Ship"},
        ],
        "invariants": [
            {"name": "NoShipWithoutPay", "kind": "safety",
             "never": [{"agg": "Stock", "in": ["SHIPPED"]}, {"agg": "Order", "in": ["PLACED", "CANCELLED"]}]},
            {"name": "PaidEventuallyShipped", "kind": "liveness",
             "when": {"agg": "Order", "in": ["PAID"]}, "eventually": {"agg": "Stock", "in": ["SHIPPED"]}},
        ],
    }

P = {}
def pat(f):
    P[f.__name__] = f; return f

def sc(m, name): return next(s for s in m["scenarios"] if s["name"] == name)
def agg(m, name): return next(a for a in m["aggregates"] if a["name"] == name)
def pol(m, name): return next(p for p in m["policies"] if p["name"] == name)

@pat
def a00_base(m): "基準（在庫未登録だと引当が拒否され出荷できない → liveness 反例のはず）"
@pat
def a01_from_typo(m): "遷移の from が states に無い（綴り違い）"; agg(m,"Order")["transitions"][1]["from"]="PLACD"
@pat
def a02_to_typo(m): "遷移の to が states に無い"; agg(m,"Order")["transitions"][1]["to"]="PIAD"
@pat
def a03_via_typo(m): "遷移の via がどの CMD とも一致しない"; agg(m,"Order")["transitions"][1]["via"]="PayOdrer"
@pat
def a04_cmd_without_transition(m): "状態を持つ集約の CMD に遷移が無い（遷移の書き漏れ）"; agg(m,"Order")["transitions"].pop(1)
@pat
def a05_no_creation(m): "生成（from: NONE）の遷移が無い"; agg(m,"Stock")["transitions"].pop(0); m["scenarios"].pop(3)
@pat
def a06_missing_from(m): "遷移に from が無い"; del agg(m,"Order")["transitions"][1]["from"]
@pat
def a07_missing_to(m): "遷移に to が無い"; del agg(m,"Order")["transitions"][1]["to"]
@pat
def a08_dead_state(m): "どの遷移でも届かない状態"; agg(m,"Order")["states"].append("REFUNDED"); m["invariants"].append({"name":"X","kind":"safety","never":[{"agg":"Order","in":["REFUNDED"]},{"agg":"Stock","in":["SHIPPED"]}]})
@pat
def a09_scenario_agg_typo(m): "scenario の agg が存在しない集約"; sc(m,"客が支払う")["agg"]="Ordr"
@pat
def a10_scenario_no_agg(m): "scenario に agg が無い"; del sc(m,"客が支払う")["agg"]
@pat
def a11_dup_agg(m): "同名の集約が 2 つ"; m["aggregates"].append(copy.deepcopy(agg(m,"Order")))
@pat
def a12_states_empty(m): "states が空で transitions だけある"; agg(m,"Stock")["states"]=[]
@pat
def a13_self_loop_only(m): "自己遷移で抜けられない"; agg(m,"Order")["transitions"][1]={"from":"PLACED","to":"PLACED","via":"PayOrder"}
@pat
def a14_nondeterministic_same_from_via(m): "同じ from・via の遷移が 2 本（行き先違い）"; agg(m,"Order")["transitions"].append({"from":"PLACED","to":"CANCELLED","via":"PayOrder"})
@pat
def a15_initial_state_guess(m): "NONE 遷移なし・states[0] が実は途中の状態"; a=agg(m,"Stock"); a["transitions"].pop(0); a["states"]=["RESERVED","FREE","SHIPPED"]; m["scenarios"].pop(3)
@pat
def b01_trigger_never_emitted(m): "POLICY の起点 EVT を誰も出さない"; pol(m,"ShipOnPaid")["trg"]="OrderPayed"
@pat
def b02_policy_agg_typo(m): "POLICY の agg が存在しない"; pol(m,"ShipOnPaid")["agg"]="Stok"
@pat
def b03_policy_cmd_typo(m): "POLICY の cmd に遷移が無い"; pol(m,"ShipOnPaid")["cmd"]="Shipp"
@pat
def b04_policy_no_agg(m): "POLICY に agg が無い（scenario 側にはある）"; del pol(m,"ShipOnPaid")["agg"]
@pat
def b05_policy_cycle(m):
    "POLICY が輪になって止まらない（A→B→A）"
    agg(m,"Order")["transitions"] += [{"from":"PAID","to":"PAID","via":"Ping"}]
    agg(m,"Stock")["transitions"] += [{"from":"SHIPPED","to":"SHIPPED","via":"Pong"}]
    m["scenarios"] += [{"name":"システムがピンする","ctx":"o","actor":"System","agg":"Order","cmd":"Ping","evt":"Pinged"},
                       {"name":"システムがポンする","ctx":"o","actor":"System","agg":"Stock","cmd":"Pong","evt":"Ponged"}]
    m["policies"] += [{"name":"PingOnShipped","ctx":"o","trg":"StockShipped","agg":"Order","cmd":"Ping"},
                      {"name":"PongOnPinged","ctx":"o","trg":"Pinged","agg":"Stock","cmd":"Pong"},
                      {"name":"PingOnPonged","ctx":"o","trg":"Ponged","agg":"Order","cmd":"Ping"}]
@pat
def b06_policy_cycle_hides_liveness(m):
    "POLICY の輪が回り続けて静止せず、別の liveness 違反を隠す"
    m["scenarios"] += [{"name":"システムが時を刻む","ctx":"o","actor":"System","cmd":"Tick","evt":"Ticked"}]
    m["policies"] += [{"name":"TickOnPlaced","ctx":"o","trg":"OrderPlaced","cmd":"Tick"},
                      {"name":"TickOnTicked","ctx":"o","trg":"Ticked","cmd":"Tick"}]
    pol(m,"ShipOnPaid")["trg"]="NeverHappens"
@pat
def b07_dup_policy_name(m): "同名の POLICY が 2 つ"; m["policies"].append({"name":"ShipOnPaid","ctx":"o","trg":"OrderCancelled","agg":"Stock","cmd":"Ship"})
@pat
def b08_policy_no_name(m): "POLICY に name が無い"; del pol(m,"ShipOnPaid")["name"]
@pat
def b09_requires_unreachable(m): "requires の状態に決して届かない"; pol(m,"ShipOnPaid")["requires"]=[{"agg":"Order","in":["CANCELLED"]}]; sc(m,"システムが出荷する")["requires"]=[{"agg":"Order","in":["CANCELLED"]}]
@pat
def b10_requires_state_typo(m): "requires の状態名が綴り違い"; r=[{"agg":"Order","in":["PIAD"]}]; pol(m,"ShipOnPaid")["requires"]=r; sc(m,"システムが出荷する")["requires"]=r
@pat
def b11_requires_agg_typo(m): "requires の agg が存在しない"; r=[{"agg":"Ordr","in":["PAID"]}]; pol(m,"ShipOnPaid")["requires"]=r; sc(m,"システムが出荷する")["requires"]=r
@pat
def b12_all_mode_missing_event(m): "trgs（all）の片方の EVT が起きない"; p=pol(m,"ShipOnPaid"); del p["trg"]; p["trgs"]={"mode":"all","evts":["OrderPaid","Ghost"]}
@pat
def b13_inv_state_typo(m): "不変条件の状態名が綴り違い"; m["invariants"][0]["never"][0]["in"]=["SHIPED"]
@pat
def b14_inv_agg_typo(m): "不変条件の agg が存在しない"; m["invariants"][0]["never"][0]["agg"]="Stok"
@pat
def b15_inv_same_agg_twice(m): "不変条件が同じ集約の別状態を同時に要求（決して破れない）"; m["invariants"][0]["never"]=[{"agg":"Order","in":["PAID"]},{"agg":"Order","in":["PLACED"]}]
@pat
def b16_liveness_when_initial(m): "liveness の when が初期状態"; m["invariants"][1]["when"]={"agg":"Order","in":["NONE"]}
@pat
def b17_race_cancel_after_reserve(m): "取消と引当の競合（取消済みなのに引当済み）"; m["invariants"].append({"name":"NoReserveForCancelled","kind":"safety","never":[{"agg":"Order","in":["CANCELLED"]},{"agg":"Stock","in":["RESERVED"]}]})
@pat
def b18_ident_collision(m): "記号違いだけの名前（Stock_.MakeX / Stock._MakeX）"; \
    m["aggregates"].append({"name":"Stock_","ctx":"o","states":["X"],"transitions":[{"from":"NONE","to":"X","via":"MakeX"}]}); \
    m["scenarios"].append({"name":"X を作る","ctx":"o","actor":"U","agg":"Stock_","cmd":"MakeX","evt":"XMade"}); \
    m["scenarios"].append({"name":"X を作る2","ctx":"o","actor":"U","agg":"Stock","cmd":"_MakeX","evt":"XMade2"})
@pat
def b19_evt_name_shared(m): "別の集約の CMD が同じ EVT 名を出す（POLICY が誤発火）"; sc(m,"客が取り消す")["evt"]="OrderPaid"
@pat
def b20_brs_to_typo(m): "brs[].to が遷移先に無い"; s=sc(m,"客が支払う"); del s["evt"]; s["brs"]=[{"evt":"OrderPaid","to":"PIAD"},{"evt":"PayFailed"}]
@pat
def b21_policy_targets_user_flow(m): "次のシナリオが next と POLICY の両方で起動される"; m["policies"].append({"name":"PayOnPlaced","ctx":"o","trg":"OrderPlaced","agg":"Order","cmd":"PayOrder"})
@pat
def b22_system_scenario_as_next_target(m):
    "POLICY と同じ CMD の System シナリオが next の行き先（人の操作に化けると、支払い前に出荷できる偽の反例）"
    sc(m,"客が注文する")["next"]="システムが出荷する"
@pat
def b23_timer_policy(m):
    "出荷をタイマーにする（注文から一定時間後・支払い済みなら出荷。取消で取り消し）"
    p=pol(m,"ShipOnPaid"); p["trg"]="OrderPlaced"; p["timer"]={"after":"注文から3日","cancel_on":["OrderCancelled"]}
    p["requires"]=[{"agg":"Order","in":["PAID"]}]
@pat
def b24_timer_cancel_never_emitted(m):
    "タイマーの cancel_on の EVT を誰も出さない（取り消されない）"
    pol(m,"ShipOnPaid")["timer"]={"after":"1日","cancel_on":["OrderRefunded"]}
@pat
def b25_branch_requires_partial(m):
    "分岐の前提（brs[].requires）がすべての場合を覆わない"
    s=sc(m,"客が支払う"); del s["evt"]
    s["brs"]=[{"evt":"OrderPaid","to":"PAID","requires":[{"agg":"Stock","in":["FREE"]}]},
              {"evt":"PayDeferred","requires":[{"agg":"Stock","in":["NONE"]}]}]
@pat
def b26_from_list(m):
    "遷移元が配列（どの状態からでも取り消せる）"
    a=agg(m,"Order"); a["transitions"][2]["from"]=["PLACED","PAID"]
@pat
def b27_initial_instead_of_creation(m):
    "範囲外で生まれる集約（initial を書き、生成の遷移を書かない）"
    a=agg(m,"Stock"); a["transitions"].pop(0); a["initial"]="FREE"; m["scenarios"].pop(3)
@pat
def b28_instances_two_orders(m):
    "注文を 2 件同時に扱う（instances: 2）。条件は「ある注文が」なので、別の注文の支払いで出荷されうる"
    agg(m,"Order")["instances"]=2
@pat
def b29_instances_correlated_timer(m):
    "注文 2 件・注文の EVT から同じ注文へのタイマー（件を引き継ぐ）。支払いで同じ件のタイマーだけ取り消す"
    agg(m,"Order")["instances"]=2
    m["policies"].append({"name":"CancelUnpaid","ctx":"o","trg":"OrderPlaced","agg":"Order","cmd":"CancelOrder",
                          "timer":{"after":"1日","cancel_on":["OrderPaid"]}})
    m["invariants"].append({"name":"TwoPaid","kind":"safety",
                            "never":[{"agg":"Order","in":["PAID"]},{"agg":"Order","in":["PAID"]}]})
@pat
def b30_instances_more_conditions_than_instances(m):
    "多重の集約の条件を instances より多く並べる（決して破れない）"
    agg(m,"Order")["instances"]=2
    m["invariants"][0]["never"]=[{"agg":"Order","in":["PAID"]}]*3
@pat
def c01_empty(m): "空の DML"; m.clear()
@pat
def c02_no_scenarios(m): "集約と不変条件だけ（操作が無い）"; m["scenarios"]=[]; m["policies"]=[]; m["narratives"]=[]
@pat
def c03_no_invariants(m): "不変条件が無い"; m["invariants"]=[]
@pat
def c04_only_liveness(m): "liveness だけ"; m["invariants"].pop(0)
@pat
def c05_terminal_everything(m): "初期状態から動けない（entry なし・全部 POLICY 駆動）"; m["narratives"]=[]; m["scenarios"]=[s for s in m["scenarios"] if s["actor"]=="System"]


PATTERNS: dict[str, str] = {name: f.__doc__ or "" for name, f in P.items()}


def build_pattern(name: str) -> dict:
    m = base()
    P[name](m)
    return m


if __name__ == "__main__":
    import yaml

    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name in P:
        text = yaml.safe_dump(build_pattern(name), allow_unicode=True, sort_keys=False)
        (out / f"{name}.dml.yaml").write_text(f"# {PATTERNS[name]}\n{text}", encoding="utf-8")
    print(f"{len(P)} パターンを {out} に書き出しました")
