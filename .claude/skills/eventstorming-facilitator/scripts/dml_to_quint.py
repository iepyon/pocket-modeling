#!/usr/bin/env python3
"""DML → Quint（モデル検査用の状態遷移系）変換。スパイク版。

集約・集約間連携（POLICY 連鎖）を非同期メッセージの状態遷移系に落とし、
`invariants[]`（safety / liveness）を Quint の性質として書き出す。

使い方:
    python3 scripts/dml_to_quint.py <file.dml.yaml> [--out <file.qnt>] [--duplicates]
    python3 scripts/dml_to_quint.py <file.dml.yaml> --check [--timeout S] [--reach-timeout S] [--no-reach]
    python3 scripts/dml_to_quint.py <file.dml.yaml> --run [--backend auto|rust|typescript] [--max-steps N] [--max-samples N]
    python3 scripts/dml_to_quint.py <file.dml.yaml> --verify [--verify-steps N]

--check  （標準）`quint verify --backend=tlc`（TLC・明示状態の幅優先探索）で、safety（`step` 上の
        allInvariants）と liveness（`stepLive` 上の allQuiescent）を網羅的に検査し、続けて
        invariants[] に出てくる各状態に到達できるかを確かめる（到達できない条件を含む不変条件は空振り）。
        状態が多くて --timeout 秒で終わらないときは打ち切り、TLC が探索し終えた深さを
        「N 手までのすべての経路で違反なし」として報告する。反例は手順と状態の変化に要約し、
        破れた不変条件を名前で示す。
--run   は `quint run`（ランダムシミュレーション）。網羅しないので「違反なし」は保証ではない。
        --backend=auto（既定）は Rust 評価器を使い、取得できないとき（GitHub に届かない環境）は
        TypeScript 評価器に切り替える。
--verify は `quint verify`（Apalache による有界モデル検査）。--verify-steps 手まで網羅するが、
        手数を上げると急に遅くなる（60 アクション規模で 9 ステップ約 2 分）。

報告の文言は次の 4 つを書き分ける（混同しない）:
    網羅して違反なし            … TLC が全状態を探索し終えた（この変換モデルの範囲での保証）
    N 手まで網羅して違反なし    … TLC を打ち切った。それより深い経路は未確認
    反例あり                    … 違反する経路が実在する（ただし変換の過大近似による偽反例はありうる）
    ランダム検査で違反なし      … --run。保証ではない

終了コード: 0 = 違反なし（網羅）/ 1 = 反例あり / 2 = 実行の失敗 / 3 = 違反は見つからないが網羅できていない
（--check の打ち切り・到達確認の未確認）。1 と 3 が重なれば 1。

## 変換モデル（過大近似・各集約 1 インスタンス）

- 状態: 集約ごとに変数 `st_<Agg>`。初期値は `NONE` から出る遷移があれば `NONE`、なければ states[0]
- 履歴: `emitted`（発生済み EVT）, `inbox`（配送待ちの `Agg.Cmd` メッセージ）, `pend`（起点の EVT が起きて
  まだ発火していない POLICY の札）
- 配送: メッセージが現在状態から遷移できれば遷移（`to` が複数なら非決定）して EVT を発行、
  できなければ拒否（状態不変・EVT なし）。遷移を持たない CMD（属性変更など）は状態不変で EVT を発行
- POLICY: トリガー EVT が起きるたびに `pend` に入り、いずれ発火して cmd のメッセージを inbox に追加
  （非同期・遅延は任意）。同じ集約が 2 周目に入って同じ EVT がまた起きれば、2 周目にも発火する
  （差し戻し → 再上程のようなループで、2 周目の自動処理が消えない）。発火前に同じ EVT が重ねて起きても
  発火は 1 回にまとまる（集合のため）。`trgs`（mode: all）の POLICY は EVT ごとの札（`名前@EVT`）を
  pend に入れ、札がすべて揃うと発火して札を取り除く（前回の発火より後に全 EVT がまた起きれば再発火）
- 利用者操作: scenario の cmd は、narrative の entry、`next` / `brs[].next` の先行 EVT 発生後、
  またはどの POLICY も発行しない自発的な操作（時刻駆動・外部起因）のとき発行できる
- EVT と遷移先の対応（scenario に brs があるとき）:
  1. brs[].to があれば、それで対応づける（確実）。to の無い分岐は「状態不変で EVT だけ発生」
  2. なければ、遷移先（transitions[].to の出現順・重複なし）と brs を出現順に 1 対 1 で対応づける。
     余る brs は「状態不変で EVT だけ発生」（例: 最少催行人数に届かず確定しない）。
     遷移先が 2 つ以上なら推測なので警告する
  3. brs が遷移先より少ないときは、どの遷移先でもどの分岐 EVT も起きうる扱い（過大近似・警告）
- requires: scenarios / policies の `requires`（他集約の状態への実行前提）は配送の条件になる。
  満たされないときのメッセージは拒否される（状態不変・EVT なし）。自然文の `errs` / `rules` は読めない。
  メッセージは (集約, CMD) で 1 種類なので、同じ CMD を複数の scenario / policy が出していて前提が
  食い違うときは、すべての出し手に共通する前提だけを条件にして警告する（過大近似。片方の前提を
  もう片方にもかけると、条件が強くなって違反を見逃すため）
- liveness の検査（quiescence 検査）: Apalache は fairness 演算子に未対応で temporal 検査も
  この規模では終わらないため、別の遷移 `stepLive` の上で「システム側の遷移が尽きた（静止）状態で
  when が成り立つなら eventually も成り立つ」を safety として検査する（`quiet_<Name>` / `allQuiescent`）。
  `stepLive` は「配送・POLICY 発火などシステム側の遷移が可能なら必ずそれを先に行い、なければ
  利用者操作、どちらもなければ停止（stutter）」という優先スケジューラ。静止したのに結果が出ていなければ
  本当の行き詰まりなので反例になる。停止を stutter にしているのは、デッドロックで性質が満たされない
  ケースを違反として検出するため
  仮定: 「メッセージは次の利用者操作より前に配送される」。つまり競合（配送中に別の操作が割り込む）は
  liveness 検査では消えるので、競合は safety 側（`step`）で検査する
  `--duplicates` ではメッセージが inbox に残り続け、配送がいつまでも可能なので静止状態が無い。
  静止検査は必ず通ってしまうため、liveness は検査せず「未検査」と報告する
- 制約: 1 インスタンス抽象のため、「申込 N 件のうち 1 件」のような多重度は表せない
- 制約: inbox は集合なので、同じ `Agg.Cmd` のメッセージは同時に 1 通しか配送待ちにならない。配送前に
  同じ CMD がもう 1 度送られても 1 通にまとまり（利用者操作は配送待ちのあいだ出せない）、「2 通目が
  状態の変わったあとに届く」競合は検査されない。重ねて届く場合は `--duplicates` の safety で見る
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dml_filters.shared import (  # noqa: E402
    INITIAL_STATE, policy_triggers, scenario_branches, scenario_evts, to_list,
)

MODULE = "DmlModel"
DEFAULT_MAX_STEPS = 30
DEFAULT_MAX_SAMPLES = 6000  # 稀な経路（受付開始後の中止など）を見逃しにくい件数
DEFAULT_VERIFY_STEPS = 12
DEFAULT_TIMEOUT = 120  # --check の safety / liveness 各 1 回の TLC の上限（秒）
DEFAULT_REACH_TIMEOUT = 30  # 到達確認 1 条件あたりの上限（秒）
EXIT_INCOMPLETE = 3  # 違反は見つからないが網羅できていない（打ち切り・到達の未確認）
BACKENDS = ("auto", "rust", "typescript")  # --run の評価器

Key = tuple[Any, str]  # (agg 名 or None, cmd 名)


def ident(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", s)


def qstr(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def qset(items) -> str:
    items = sorted(set(items))
    return "Set(" + ", ".join(qstr(i) for i in items) + ")" if items else "Set()"


def stvar(agg: str) -> str:
    """集約の状態変数名（Quint 側と反例の読み取り側で共有）。"""
    return f"st_{ident(agg)}"


class Model:
    """DML dict から変換に必要な情報を取り出す（索引は初期化時に 1 回だけ作る）。"""

    def __init__(self, dml: dict, duplicates: bool = False):
        self.dml = dml
        self.duplicates = duplicates
        self.aggs: dict[str, dict] = {
            a["name"]: a for a in (dml.get("aggregates") or []) if isinstance(a, dict) and a.get("name")
        }
        self.scenarios = [s for s in (dml.get("scenarios") or []) if isinstance(s, dict)]
        self.policies = [p for p in (dml.get("policies") or []) if isinstance(p, dict)]
        self.invariants = [i for i in (dml.get("invariants") or []) if isinstance(i, dict)]
        self.stateful = {n: a for n, a in self.aggs.items() if a.get("states")}
        self.warnings: list[str] = []  # 変換時の注意（分岐の対応づけの推測など）
        # POLICY の発火待ちの札。EVT → pend に入れる札、policy の index → 発火に要る札（すべて揃うと発火）。
        # 単一 EVT・mode: any は名前 1 枚、mode: all は EVT ごとに `名前@EVT`
        self.pend_triggers: dict[str, list[str]] = defaultdict(list)
        self.pend_tokens: list[list[str]] = []
        for i, p in enumerate(self.policies):
            events, mode = policy_triggers(p)
            name = self.policy_name(i, p)
            toks = {e: f"{name}@{e}" if mode == "all" and len(events) > 1 else name for e in events}
            for e, t in toks.items():
                self.pend_triggers[e].append(t)
            self.pend_tokens.append(sorted(set(toks.values())))

        # (agg, cmd) → scenario / policy
        self._sc: dict[Key, list[dict]] = defaultdict(list)
        self._pol: dict[Key, list[dict]] = defaultdict(list)
        for sc in self.scenarios:
            if sc.get("cmd"):
                self._sc[self.key(sc)].append(sc)
        for p in self.policies:
            if p.get("cmd"):
                self._pol[self.key(p)].append(p)
        self.msgs: list[Key] = list(dict.fromkeys(chain(self._sc, self._pol)))

        # (agg, cmd) → [(from, [to...])]
        self._trs: dict[Key, list[tuple[str, list[str]]]] = defaultdict(list)
        for name, agg in self.aggs.items():
            for t in agg.get("transitions") or []:
                if isinstance(t, dict) and t.get("via"):
                    self._trs[(name, t["via"])].append((t.get("from") or "", to_list(t.get("to"))))

    @staticmethod
    def policy_name(i: int, p: dict) -> str:
        return p.get("name") or f"P{i}"

    @staticmethod
    def key(src: dict) -> Key:
        return (src.get("agg") or None, src["cmd"])

    @staticmethod
    def msg(key: Key) -> str:
        return f"{key[0] or '_'}.{key[1]}"

    @staticmethod
    def initial(agg: dict) -> str:
        if any(isinstance(t, dict) and t.get("from") == INITIAL_STATE for t in agg.get("transitions") or []):
            return INITIAL_STATE
        return (agg.get("states") or [INITIAL_STATE])[0]

    def transitions(self, key: Key) -> list[tuple[str, list[str]]]:
        return self._trs.get(key, [])

    def branches(self, key: Key) -> tuple[list[str], list[tuple[str, list[str]]]]:
        """(single_evts, [(分岐 EVT, brs[].to)])。single は成功時に常に発行、分岐は出現順・重複なし。"""
        single: list[str] = []
        brs: dict[str, list[str]] = {}
        for sc in self._sc.get(key, []):
            if sc.get("evt"):
                single.append(sc["evt"])
            for e, tos in scenario_branches(sc):
                brs.setdefault(e, tos)
        single += [p["evt"] for p in self._pol.get(key, []) if p.get("evt")]
        return single, list(brs.items())

    def evt_plan(self, key: Key) -> tuple[dict[tuple[int, int], list[list[str]]], list[list[str]]]:
        """遷移 (k 番目の transition, ti 番目の to) → 発行しうる EVT の組の候補、と状態不変で起きる EVT の組の候補。

        候補が複数あるときは配送時に非決定に 1 つ選ぶ。対応づけの規則は冒頭「EVT と遷移先の対応」。
        """
        trs = self.transitions(key)
        single, brs = self.branches(key)
        slots = [(k, ti, to) for k, (_, tos) in enumerate(trs) for ti, to in enumerate(tos)]
        label = self.msg(key)
        if not brs:
            return {(k, ti): [list(single)] for k, ti, _ in slots}, []
        targets = list(dict.fromkeys(to for *_, to in slots))
        if any(tos for _, tos in brs):  # 1. brs[].to で明示
            outs: dict[tuple[int, int], list[list[str]]] = {}
            for k, ti, to in slots:
                hits = [e for e, tos in brs if to in tos]
                outs[(k, ti)] = [single + [e] for e in hits] or [list(single)]
            for e, tos in brs:
                for t in tos:
                    if t not in targets:
                        self.warn(f"{label}: 分岐 {e} の to: {t} が transitions（via: {key[1]}）の遷移先にありません")
            lone = [to for to in targets if not any(to in tos for _, tos in brs)]
            if lone:
                self.warn(f"{label}: 遷移先 {', '.join(lone)} に対応する分岐（brs[].to）がありません")
            return outs, [single + [e] for e, tos in brs if not tos]
        evts = [e for e, _ in brs]
        if len(evts) >= len(targets):  # 2. 出現順で 1 対 1
            pairs = dict(zip(targets, evts))
            if len(evts) > 1 and targets:  # 分岐が 1 つだけなら推測の余地がない
                shown = "、".join(f"{t}→{e}" for t, e in pairs.items())
                rest = evts[len(targets):]
                noop = f"、状態不変: {', '.join(rest)}" if rest else ""
                self.warn(f"{label}: 分岐と遷移先を出現順で対応づけました（{shown}{noop}）。違うなら brs[].to で明示")
            return {(k, ti): [single + [pairs[to]]] for k, ti, to in slots}, [single + [e] for e in evts[len(targets):]]
        # 3. 対応づけられない → 過大近似
        self.warn(
            f"{label}: 分岐 {len(evts)} 個を遷移先 {len(targets)} 個に対応づけられないため、"
            "どの遷移先でもどの分岐 EVT も起きうる扱いにしました（偽の反例の原因）。brs[].to で明示してください"
        )
        return {(k, ti): [single + [e] for e in evts] for k, ti, _ in slots}, []

    def warn(self, msg: str) -> None:
        if msg not in self.warnings:
            self.warnings.append(msg)

    def requires(self, key: Key) -> list[dict]:
        """(agg, cmd) の配送の前提。出し手（scenarios / policies）すべてに共通する requires だけを返す。

        メッセージは出し手を区別しないので、片方にしか無い前提をかけると違反を見逃す。食い違いは警告する。
        """
        per_src = [[c for c in src.get("requires") or [] if isinstance(c, dict)]
                   for src in chain(self._sc.get(key, []), self._pol.get(key, []))]
        out: list[dict] = []
        dropped = False
        for reqs in per_src:
            for c in reqs:
                if c in out:
                    continue
                if all(c in other for other in per_src):
                    out.append(c)
                else:
                    dropped = True
        if dropped:
            self.warn(
                f"{self.msg(key)}: 出し手（scenario / policy）によって requires が違うため、共通する前提だけを"
                "配送の条件にしました（偽の反例の原因）。同じ前提を両方に書くか、CMD を分けてください"
            )
        return out

    def issue_conditions(self) -> dict[int, str]:
        """発行可能な scenario の index → 発行条件の Quint 式（"true"=常時）。POLICY 駆動は含まない。"""
        entries = {n.get("entry") for n in (self.dml.get("narratives") or []) if isinstance(n, dict)}
        names = {s.get("name") for s in self.scenarios}
        incoming: dict[str, set[str]] = defaultdict(set)

        def add(target: Any, cond: str) -> None:
            if isinstance(target, str) and target in names:
                incoming[target].add(cond)

        for sc in self.scenarios:
            evs = scenario_evts(sc)
            nxt = sc.get("next")
            targets = [nxt] if isinstance(nxt, str) else list(nxt.values()) if isinstance(nxt, dict) else []
            if evs:
                plain = "(" + " or ".join(f"emitted.contains({qstr(e)})" for e in evs) + ")"
                for target in targets:
                    add(target, plain)
            for br in sc.get("brs") or []:
                if isinstance(br, dict) and br.get("next") and br.get("evt"):
                    add(br["next"], f"emitted.contains({qstr(br['evt'])})")
        result: dict[int, str] = {}
        for i, sc in enumerate(self.scenarios):
            if not sc.get("cmd"):
                continue
            if sc.get("name") in entries:
                result[i] = "true"
            elif sc.get("name") in incoming:
                result[i] = "(" + " or ".join(sorted(incoming[sc["name"]])) + ")"
            elif self.key(sc) not in self._pol:
                result[i] = "true"  # 時刻駆動・外部起因の自発的な操作
        return result


class Gen:
    def __init__(self, model: Model):
        self.m = model
        self.vars = [stvar(n) for n in model.stateful] + ["emitted", "inbox", "pend"]
        self.sys_actions: list[str] = []
        self.env_actions: list[str] = []
        self.enabled: dict[str, str] = {}
        self.desc: dict[str, str] = {}  # アクション名 → 反例の要約に出す説明
        self.lines: list[str] = []
        # 反例の要約用に、性質を Python 側でも持つ（条件は (変数, 状態の集合)）
        self.safety: list[tuple[str, list[tuple[str, list[str]]]]] = []
        self.liveness: list[tuple[str, tuple[str, list[str]], tuple[str, list[str]]]] = []
        # 到達確認: (val 名, 表示, 使っている不変条件, 条件)
        self.reach: list[tuple[str, str, list[str], tuple[str, list[str]]]] = []

    @staticmethod
    def items(xs: list[str], indent: str = "    ") -> list[str]:
        """Quint の all / any の要素列（最後だけカンマ無し）。"""
        return [indent + x + ("," if i < len(xs) - 1 else "") for i, x in enumerate(xs)]

    def action(self, name: str, guards: list[str], assigns: dict[str, str], env: bool = False, desc: str = "") -> None:
        (self.env_actions if env else self.sys_actions).append(name)
        self.desc[name] = desc
        self.enabled[name] = "and { " + ", ".join(guards) + " }" if guards else "true"
        body = list(guards) + [f"{v}' = {assigns.get(v, v)}" for v in self.vars]
        self.lines += [f"  action {name} = all {{", *self.items(body), "  }", ""]

    def pycond(self, c: dict) -> tuple[str, list[str]]:
        """条件 {agg, in} → (状態変数, 状態のリスト)。agg は states を持つ集約でなければならない。"""
        agg = c.get("agg")
        if agg not in self.m.stateful:
            raise SystemExit(f"❌ 条件の agg '{agg}' が states を持つ aggregates[] に存在しません")
        return stvar(agg), list(c.get("in") or [])

    def cond(self, c: dict) -> str:
        v, states = self.pycond(c)
        return "(" + " or ".join(f"{v} == {qstr(s)}" for s in states) + ")"

    def emit(self, evts: list[str]) -> dict[str, str]:
        """EVT の発行: emitted に足し、それを起点にする POLICY を pend に入れる。"""
        if not evts:
            return {}
        out = {"emitted": f"emitted.union({qset(evts)})"}
        pols = sorted({n for e in evts for n in self.m.pend_triggers.get(e, [])})
        if pols:
            out["pend"] = f"pend.union({qset(pols)})"
        return out

    def delivery(self, key: Key) -> None:
        m = self.m
        agg_name, cmd = key
        msg = m.msg(key)
        base = f"{ident(agg_name or '_')}_{ident(cmd)}"
        trs = m.transitions(key)
        consume = {} if m.duplicates else {"inbox": f"inbox.exclude({qset([msg])})"}
        guard_in = f"inbox.contains({qstr(msg)})"
        req = [self.cond(c) for c in m.requires(key)]
        req_ng = ["not(and { " + ", ".join(req) + " })"] if req else []
        stv = stvar(agg_name) if agg_name in m.stateful else None

        if trs and stv:
            outs, noops = m.evt_plan(key)
            for k, (frm, tos) in enumerate(trs):
                for ti, to in enumerate(tos):
                    alts = outs[(k, ti)]
                    for ai, evts in enumerate(alts):
                        self.action(
                            f"deliver_{base}_{k}_{ti}" + (f"_{ai}" if len(alts) > 1 else ""),
                            [guard_in, f"{stv} == {qstr(frm)}"] + req,
                            {**consume, stv: qstr(to), **self.emit(evts)},
                            desc=f"{msg} を配送 → {agg_name}: {frm} → {to}" + (f"（{', '.join(evts)}）" if evts else ""),
                        )
            froms = sorted({f for f, _ in trs})
            # 状態不変で EVT だけ発生する分岐（例: 条件未達で確定しない）
            for ei, evts in enumerate(noops):
                self.action(
                    f"deliver_{base}_noop_{ei}",
                    [guard_in, "(" + " or ".join(f"{stv} == {qstr(f)}" for f in froms) + ")"] + req,
                    {**consume, **self.emit(evts)},
                    desc=f"{msg} を配送 → {agg_name} は状態そのまま（{', '.join(evts)}）",
                )
            # 現在状態から遷移できない、または前提を満たさない → 拒否
            mismatch = "and { " + ", ".join(f"{stv} != {qstr(f)}" for f in froms) + " }"
            reject = f"or {{ {mismatch}, {req_ng[0]} }}" if req_ng else mismatch
            self.action(f"reject_{base}", [guard_in, reject], consume,
                        desc=f"{msg} を拒否（{agg_name} の状態が合わない、または前提 requires を満たさない）")
        else:
            # 遷移を持たない CMD（属性変更・副作用）: 状態不変で EVT を発行
            single, brs = m.branches(key)
            for ci, ch in enumerate([e for e, _ in brs] or [None]):
                evts = single + ([ch] if ch else [])
                self.action(f"deliver_{base}_{ci}", [guard_in] + req, {**consume, **self.emit(evts)},
                            desc=f"{msg} を配送" + (f"（{', '.join(evts)}）" if evts else ""))
            if req_ng:
                self.action(f"reject_{base}", [guard_in] + req_ng, consume,
                            desc=f"{msg} を拒否（前提 requires を満たさない）")

    def policy_fire(self, i: int, p: dict) -> None:
        """発火に要る札が pend にすべて揃えば発火し、札を取り除く（2 周目にも発火する）。"""
        name, toks = self.m.policy_name(i, p), self.m.pend_tokens[i]
        if not toks:
            return
        guards = [f"pend.contains({qstr(t)})" for t in toks]
        assigns = {"pend": f"pend.exclude({qset(toks)})"}
        sends = ""
        if p.get("cmd"):
            msg = self.m.msg(self.m.key(p))
            assigns["inbox"] = f"inbox.union({qset([msg])})"
            sends = f" → {msg} を送る"
        self.action(f"fire_{ident(name)}", guards, assigns, desc=f"自動処理 {name} が発火{sends}")

    def build(self) -> str:
        m = self.m
        for key in m.msgs:
            self.delivery(key)
        for i, p in enumerate(m.policies):
            self.policy_fire(i, p)
        for i, cond in m.issue_conditions().items():
            sc = m.scenarios[i]
            msg = m.msg(m.key(sc))
            guards = ([] if cond == "true" else [cond]) + [f"not(inbox.contains({qstr(msg)}))"]
            self.action(f"issue_{i}_{ident(sc['cmd'])}", guards, {"inbox": f"inbox.union({qset([msg])})"}, env=True,
                        desc=f"{sc.get('actor') or '利用者'} が「{sc.get('name')}」（{msg}）を出す")

        allacts = self.sys_actions + self.env_actions
        out = ["// 自動生成: scripts/dml_to_quint.py（手で編集しない）", f"module {MODULE} {{"]
        out += [f"  var {stvar(n)}: str" for n in m.stateful]
        out += ["  var emitted: Set[str]", "  var inbox: Set[str]", "  var pend: Set[str]", ""]
        init = [f"{stvar(n)}' = {qstr(m.initial(a))}" for n, a in m.stateful.items()]
        init += ["emitted' = Set()", "inbox' = Set()", "pend' = Set()"]
        out += ["  action init = all {", *self.items(init), "  }", ""]
        out += self.lines
        out += ["  action step = any {", *self.items(allacts or ["all { true }"]), "  }", ""]

        # liveness 用の優先スケジューラ（システム遷移 → 利用者操作 → 停止）
        out += [f"  val en_{n} = {self.enabled[n]}" for n in allacts]
        sys_en = "or { " + ", ".join(f"en_{n}" for n in self.sys_actions) + " }" if self.sys_actions else "false"
        env_en = "or { " + ", ".join(f"en_{n}" for n in self.env_actions) + " }" if self.env_actions else "false"
        out += [f"  val sysEnabled = {sys_en}", f"  val envEnabled = {env_en}"]
        unchanged = ", ".join(f"{v}' = {v}" for v in self.vars)
        sys_step = "any { " + ", ".join(self.sys_actions) + " }" if self.sys_actions else "all { false }"
        env_step = "any { " + ", ".join(self.env_actions) + " }" if self.env_actions else "all { false }"
        out += [
            "  action stepLive = any {",
            f"    all {{ sysEnabled, {sys_step} }},",
            f"    all {{ not(sysEnabled), envEnabled, {env_step} }},",
            f"    all {{ not(sysEnabled), not(envEnabled), {unchanged} }}",
            "  }",
            "",
        ]

        safeties, quiets = [], []
        reach: dict[tuple[str, tuple[str, ...]], list[str]] = {}
        for inv in m.invariants:
            raw = inv.get("name") or "Unnamed"
            nm = ident(raw)
            if inv.get("kind") == "safety":
                conds = [c for c in inv.get("never") or [] if isinstance(c, dict)]
                body = ", ".join(self.cond(c) for c in conds)
                out.append(f"  val inv_{nm} = not(and {{ {body} }})")
                safeties.append(f"inv_{nm}")
                self.safety.append((raw, [self.pycond(c) for c in conds]))
            elif inv.get("kind") == "liveness":
                w, e = self.cond(inv["when"]), self.cond(inv["eventually"])
                out.append(f"  val quiet_{nm} = not(sysEnabled) implies (not({w}) or {e})")
                quiets.append(f"quiet_{nm}")
                self.liveness.append((raw, self.pycond(inv["when"]), self.pycond(inv["eventually"])))
                conds = [inv["when"]]  # eventually に届かないことは liveness 自体が反例で示す
            else:
                continue
            for c in conds:
                reach.setdefault((c["agg"], tuple(c.get("in") or [])), []).append(raw)
        # 到達確認: 不変条件に出てくる各条件に届くか（届かない条件を含む不変条件は空振り）
        for ri, ((agg, states), users) in enumerate(reach.items()):
            c = {"agg": agg, "in": list(states)}
            out.append(f"  val unreach_{ri} = not({self.cond(c)})")
            self.reach.append((f"unreach_{ri}", f"{agg} が {' / '.join(states)}", users, self.pycond(c)))
        out.append("  val allInvariants = " + ("and { " + ", ".join(safeties) + " }" if safeties else "true"))
        out.append("  val allQuiescent = " + ("and { " + ", ".join(quiets) + " }" if quiets else "true"))
        out += ["}", ""]
        return "\n".join(out)


def build(dml: dict, duplicates: bool = False) -> tuple[str, Gen]:
    gen = Gen(Model(dml, duplicates))
    return gen.build(), gen


def generate(dml: dict, duplicates: bool = False) -> str:
    return build(dml, duplicates)[0]


def find_quint() -> list[str] | None:
    env = os.environ.get("QUINT_BIN")
    if env:
        # TLC / Apalache は cwd を dist/verify/ に移して起動するので、相対パスは呼び出し時点で絶対化する
        return [os.path.abspath(shutil.which(env) or env)]
    exe = shutil.which("quint")
    return [exe] if exe else None


def load_dml(path: Path) -> dict:
    """空ファイル・非 dict は {}、YAML 構文エラーは dmlctl と同様に exit 2。"""
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        print(f"❌ YAML 解析失敗: {e}", file=sys.stderr)
        raise SystemExit(2)
    return loaded if isinstance(loaded, dict) else {}


# ---------------------------------------------------------------------------
# TLC（quint verify --backend=tlc）の実行と出力の解析
# ---------------------------------------------------------------------------

@dataclass
class TlcResult:
    status: str  # ok（網羅して違反なし）/ violation / timeout / error
    elapsed: float
    depth: int | None = None  # TLC の幅優先探索の深さ（Progress(N)）
    distinct: int | None = None  # 見つけた状態の数
    trace: list[tuple[str | None, dict[str, str]]] = field(default_factory=list)  # (アクション名, 変数→値)
    loop_to: int | None = None  # liveness の反例でループが戻る先（trace の index）
    log: str = ""

    @property
    def explored_steps(self) -> int | None:
        """打ち切りまでに探索し終えたと言える手数（控えめに見積もる）。

        Progress(N) の N は「いま生成している最も深い段」で、その段は生成の途中（-1）。段は初期状態を
        1 と数える（-1）。さらに複数ワーカーでは 1 つ手前の段の展開が終わっていないことがある（-1）。
        """
        return self.depth - 3 if self.depth and self.depth > 3 else None

    @property
    def trace_steps(self) -> int | None:
        """反例の手数（0 は初期状態で違反）。trace を読み取れなければ None。"""
        return len(self.trace) - 1 if self.trace else None

    @property
    def final(self) -> dict[str, str]:
        return self.trace[-1][1] if self.trace else {}


def parse_tlc(out: str, timed_out: bool, elapsed: float) -> TlcResult:
    depths = re.findall(r"Progress\((\d+)\)", out)
    distincts = re.findall(r"([\d,]+) distinct states? found", out)
    res = TlcResult(
        status="error", elapsed=elapsed, log=out,
        depth=int(depths[-1]) if depths else None,
        distinct=int(distincts[-1].replace(",", "")) if distincts else None,
    )
    if re.search(r"(Invariant|Temporal property) \S+ (is|was) violated", out):
        res.status = "violation"
        cur: dict[str, str] | None = None
        var = None
        lines = out.splitlines()
        init_at = next((i for i, ln in enumerate(lines) if "violated by the initial state" in ln), None)
        if init_at is not None:  # 初期状態で違反（State 行が無く、変数が "x = v" で並ぶ）
            cur = {}
            res.trace.append((None, cur))
            for ln in lines[init_at + 1:]:
                m = re.match(r"(?:/\\ )?(\w+) = (.*)$", ln)
                if not m:
                    break
                cur[m.group(1)] = m.group(2)
            lines = []
        for line in lines:
            m = re.match(r"State (\d+): (<(\S+)|Stuttering)", line)
            if m:
                if m.group(2) == "Stuttering":
                    res.loop_to = max(len(res.trace) - 1, 0)
                    break
                act = m.group(3)
                cur = {}
                res.trace.append((None if act == "Initial" else act, cur))
                var = None
                continue
            m = re.match(r"Back to state (\d+)", line)
            if m:
                res.loop_to = int(m.group(1)) - 1
                break
            m = re.match(r"/\\ (\w+) = (.*)$", line)
            if m and cur is not None:
                var = m.group(1)
                cur[var] = m.group(2)
            elif cur is not None and var and line.startswith(" "):
                cur[var] += " " + line.strip()
            elif not line.strip():
                var = None
    elif "Model checking completed. No error has been found." in out:
        res.status = "ok"
    elif timed_out:
        res.status = "timeout"
    return res


def _text(v: str | bytes | None) -> str:
    """TimeoutExpired.stdout は text=True でも bytes のことがある。"""
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return v or ""


def stop_group(proc: subprocess.Popen, grace: float = 10) -> str | None:
    """プロセスグループ（quint・Apalache・TLC の JVM）を SIGTERM → SIGKILL で止め、残りの出力を返す。

    グループの外に逃げた孫がパイプを握り続けると出力を読み切れないので、そのときは None。
    """
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            pass
        try:
            out, _ = proc.communicate(timeout=grace)
            return out
        except subprocess.TimeoutExpired:
            continue
    return None


def verify_cmd(quint: list[str], qnt: Path, invariant: str, step: str, *extra: str) -> tuple[list[str], Path]:
    """`quint verify` のコマンドと cwd。cwd を出力先にして、Apalache の作業フォルダ _apalache-out/ を
    dist/ の下に閉じ込める（そのため .qnt は絶対パスで渡す）。"""
    path = qnt.resolve()
    cmd = quint + ["verify", str(path), f"--main={MODULE}", f"--invariant={invariant}", f"--step={step}", *extra]
    return cmd, path.parent


def run_tlc(quint: list[str], qnt: Path, invariant: str, step: str, timeout: int,
            grace: float = 10) -> TlcResult:
    """TLC を 1 回走らせる。timeout 秒で打ち切る（子の Apalache / TLC の JVM ごと止める）。

    子は別セッションで起動するので端末の Ctrl-C が届かない。中断・例外のときも finally でグループごと止める。
    """
    cmd, cwd = verify_cmd(quint, qnt, invariant, step, "--backend=tlc")
    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, start_new_session=True)
    timed_out = False
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as e:
        timed_out = True
        partial = _text(e.stdout)
        rest = stop_group(proc, grace)
        out = rest if rest is not None else partial
    finally:
        if proc.poll() is None:  # Ctrl-C などで抜けるとき、JVM を残さない
            stop_group(proc, grace)
        if proc.stdout and not proc.stdout.closed:  # 孫がパイプを握ったまま読み切れなかったとき
            proc.stdout.close()
    return parse_tlc(out, timed_out, time.monotonic() - t0)


def strval(v: str | None) -> str:
    return (v or "").strip().strip('"')


def holds(state: dict[str, str], cond: tuple[str, list[str]]) -> bool:
    var, states = cond
    return strval(state.get(var)) in states


def describe_trace(res: TlcResult, gen: Gen) -> list[str]:
    """反例を「何が起きて、どの集約の状態がどう変わったか」の手順に直す。"""
    lines: list[str] = []
    for i, ((_, prev), (act, st)) in enumerate(zip(res.trace, res.trace[1:]), start=1):
        changes = [f"{v[3:]}: {strval(prev.get(v))} → {strval(val)}"
                   for v, val in st.items() if v.startswith("st_") and strval(prev.get(v)) != strval(val)]
        what = gen.desc.get(act or "", "") or (act or "")
        if act in ("stepLive", "step") or not what:  # 優先スケジューラ上では個々のアクション名が出ない
            what = "（システム側の遷移）" if changes else "（配送待ちの出し入れ・発火の記録のみ）"
        loop = "  ← ここからループ" if res.loop_to is not None and i == res.loop_to else ""
        lines.append(f"  {i:>2}. {what}{loop}")
        if not (act or "").startswith("deliver_") or len(changes) > 1:  # 配送の説明に状態の変化は書いてある
            lines += [f"        {c}" for c in changes]
    if res.trace:
        pending = re.findall(r'"([^"]*)"', res.final.get("inbox", ""))
        if pending:
            lines.append(f"      配送待ち: {', '.join(pending)}")
        if res.loop_to is not None:
            lines.append(f"      （{res.loop_to} 番目の状態に戻って、以降は同じことを繰り返す）")
    return lines


def report_safety(res: TlcResult, gen: Gen) -> list[str]:
    final = res.final
    broken = [name for name, conds in gen.safety if conds and all(holds(final, c) for c in conds)]
    return [f"  破れた不変条件: {', '.join(broken) or '（特定できず）'}"] + describe_trace(res, gen)


def report_quiet(res: TlcResult, gen: Gen) -> list[str]:
    final = res.final
    broken = [name for name, w, e in gen.liveness if holds(final, w) and not holds(final, e)]
    return [
        f"  破れた性質: {', '.join(broken) or '（特定できず）'}",
        "  システム側の配送・自動処理が尽きたのに、結果に届いていない（次の一手が人の操作なら、それを待っているだけの可能性もある）",
    ] + describe_trace(res, gen)


def depth_text(res: TlcResult) -> str:
    if res.explored_steps:
        return f"{res.explored_steps} 手までのすべての経路で違反なし（それより深い経路は未確認）"
    return "探索の深さを確認できず（判定なし）"


def verdict(label: str, res: TlcResult) -> str:
    n = f"、{res.distinct:,} 状態" if res.distinct else ""
    t = f"{res.elapsed:.0f} 秒"
    if res.status == "ok":
        return f"✅ {label}: 網羅して違反なし（{t}{n}）"
    if res.status == "violation":
        steps = f"{res.trace_steps} 手" if res.trace_steps is not None else "手数は読み取れず"
        return f"❌ {label}: 反例あり（{steps}、{t}）"
    if res.status == "timeout":
        return f"⏱ {label}: 打ち切り — {depth_text(res)}（{t}{n}）"
    return f"⚠ {label}: TLC の実行に失敗"


def liveness_checkable(gen: Gen) -> bool:
    """liveness（静止検査）を回せるか。--duplicates では静止状態が無く必ず通るので、回さずに断る。"""
    if not gen.liveness:
        return False
    if gen.m.duplicates:
        print("⚠ liveness: 未検査（--duplicates ではメッセージが残り続けて静止状態が無く、静止検査は必ず通るため。"
              "liveness は --duplicates なしで検査してください）")
        return False
    return True


def check(quint: list[str], qnt: Path, gen: Gen, timeout: int, reach_timeout: int, do_reach: bool) -> int:
    rc = 0
    jobs = [("safety", "allInvariants", "step", report_safety)]
    if liveness_checkable(gen):
        jobs.append(("liveness（静止検査）", "allQuiescent", "stepLive", report_quiet))
    seen: list[dict[str, str]] = []  # 反例に出てきた状態（到達確認を TLC なしで済ませるのに使う）
    for label, inv, step, reporter in jobs:
        print(f"▶ TLC: {label} …", flush=True)
        res = run_tlc(quint, qnt, inv, step, timeout)
        print(verdict(label, res))
        if res.status == "violation":
            rc = 1
            seen += [st for _, st in res.trace]
            print("\n".join(reporter(res, gen)))
        elif res.status == "timeout":
            rc = rc or EXIT_INCOMPLETE
        elif res.status == "error":
            # Java・Apalache の取得・型検査の失敗は、続く検査でも同じく失敗するのでここで止める
            print("\n".join(res.log.strip().splitlines()[-15:]), file=sys.stderr)
            return 2
    if do_reach and gen.reach:
        print(f"▶ TLC: 到達確認（{len(gen.reach)} 条件・各 {reach_timeout} 秒まで）…", flush=True)
        idle: list[str] = []
        for val, shown, users, cond in gen.reach:
            if any(holds(st, cond) for st in seen):
                print(f"  ✓ {shown}: 到達できる（上の反例の中で成り立つ）")
                continue
            res = run_tlc(quint, qnt, val, "step", reach_timeout)
            if res.status == "violation":
                steps = res.trace_steps
                how = "手数は読み取れず" if steps is None else f"最短 {steps} 手" if steps else "初期状態"
                print(f"  ✓ {shown}: 到達できる（{how}）")
            elif res.status == "ok":
                print(f"  ✗ {shown}: 到達できない（網羅）→ 空振り: {', '.join(users)}")
                idle += users
            elif res.status == "timeout":
                within = f"{res.explored_steps} 手までには届かない" if res.explored_steps else "判定なし"
                print(f"  ? {shown}: 未確認（打ち切り。{within}）")
                rc = rc or EXIT_INCOMPLETE
            else:
                print(f"  ⚠ {shown}: TLC の実行に失敗")
                rc = 2 if rc in (0, EXIT_INCOMPLETE) else rc
        if idle:
            print("⚠ 空振りの不変条件があります。条件に届かないので、違反なしでも何も確かめていません:"
                  f" {', '.join(dict.fromkeys(idle))}")
    return rc


def run_sim(quint: list[str], qnt: Path, inv: str, step: str, opts: list[str], backend: str) -> tuple[int, str]:
    """quint run。auto は Rust 評価器を試し、取得できなければ TypeScript 評価器でやり直す。

    (終了コード, 使った評価器) を返す。次の検査には使った評価器を渡して、取得の失敗を繰り返さない。"""
    tries = ["rust", "typescript"] if backend == "auto" else [backend]
    rc, b = 2, tries[0]
    for b in tries:
        cmd = quint + ["run", str(qnt), f"--main={MODULE}", f"--invariant={inv}", f"--step={step}", *opts, f"--backend={b}"]
        # 出力は流しながら表示する（長いシミュレーションでも進み具合が見え、中断しても途中までが残る）。
        # 子は同じプロセスグループなので、端末の Ctrl-C は子にも届く
        fetch_failed = False
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as proc:
            assert proc.stdout is not None
            for line in proc.stdout:
                print(line, end="", flush=True)
                fetch_failed = fetch_failed or bool(re.search(r"QNT516|Failed to fetch", line))
            rc = proc.wait()
        if b == "rust" and len(tries) > 1 and rc and fetch_failed:
            print("ℹ Rust 評価器を取得できないため TypeScript 評価器で実行します（遅い）")
            continue
        break
    if rc == 0:
        print("ℹ ランダム検査で違反なし（網羅していないので保証ではない。--check で TLC による網羅検査を推奨）")
    return rc, b


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="DML → Quint 変換（モデル検査用）")
    ap.add_argument("file")
    ap.add_argument("--out", help="出力 .qnt（省略時 dist/verify/<name>.qnt）")
    ap.add_argument("--duplicates", action="store_true", help="メッセージの重複配信（at-least-once）を許す")
    ap.add_argument("--check", action="store_true", help="TLC で safety / liveness を網羅検査し、到達確認も行う（標準）")
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="--check の TLC 1 回の上限（秒）")
    ap.add_argument("--reach-timeout", type=int, default=DEFAULT_REACH_TIMEOUT, help="到達確認 1 条件の上限（秒）")
    ap.add_argument("--no-reach", action="store_true", help="--check で到達確認を省く")
    ap.add_argument("--run", action="store_true", help="quint run（ランダム検査）で safety / liveness を検査する")
    ap.add_argument("--backend", choices=BACKENDS, default="auto", help="--run の評価器")
    ap.add_argument("--verify", action="store_true", help="quint verify（Apalache）で safety / liveness を検査する")
    ap.add_argument("--max-steps", type=int, default=DEFAULT_MAX_STEPS)
    ap.add_argument("--max-samples", type=int, default=DEFAULT_MAX_SAMPLES)
    ap.add_argument("--verify-steps", type=int, default=DEFAULT_VERIFY_STEPS, help="--verify の探索ステップ数上限")
    args = ap.parse_args(argv)

    src = Path(args.file)
    dml = load_dml(src)
    out = Path(args.out) if args.out else Path("dist/verify") / (src.name.split(".")[0] + ".qnt")
    out.parent.mkdir(parents=True, exist_ok=True)
    text, gen = build(dml, args.duplicates)
    out.write_text(text, encoding="utf-8")
    print(f"✅ 生成: {out}（invariants {len(dml.get('invariants') or [])} 件）")
    for w in gen.m.warnings:
        print(f"⚠ 変換: {w}")
    if not (args.check or args.run or args.verify):
        return 0
    quint = find_quint()
    if not quint:
        print("❌ quint が見つかりません（`npm i -g @informalsystems/quint` または QUINT_BIN を指定）", file=sys.stderr)
        return 2

    rc = 0
    if args.check:
        rc = check(quint, out, gen, args.timeout, args.reach_timeout, not args.no_reach)
    jobs = [("safety（step 上の allInvariants）", "allInvariants", "step")]
    if (args.run or args.verify) and liveness_checkable(gen):
        jobs.append(("liveness（stepLive 上の allQuiescent）", "allQuiescent", "stepLive"))
    backend = args.backend
    for label, inv_name, step in jobs:
        if args.run:
            print(f"▶ quint run {label}")
            sim_rc, backend = run_sim(quint, out, inv_name, step,
                                      [f"--max-steps={args.max_steps}", f"--max-samples={args.max_samples}"], backend)
            rc = sim_rc or rc
        if args.verify:
            print(f"▶ quint verify {label}")
            cmd, cwd = verify_cmd(quint, out, inv_name, step, f"--max-steps={args.verify_steps}")
            rc = subprocess.run(cmd, cwd=cwd, check=False).returncode or rc
    return rc


if __name__ == "__main__":
    sys.exit(main())
