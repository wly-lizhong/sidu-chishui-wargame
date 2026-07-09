# -*- coding: utf-8 -*-
"""史实基线 CLI（mvp-build-spec M1-5）：不接 LLM 跑完 8 回合，输出结局与 state_hash。

用法：
    python -m cli.run_baseline --seed 42
    python -m cli.run_baseline --seed 42 --verify   # 双跑并校验逐字节一致

同 seed 双跑事件流与最终 state_hash 必须一致（确定性验收）。
"""
from __future__ import annotations

import argparse
import json
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="四渡赤水规则引擎史实基线")
    parser.add_argument("--seed", type=int, default=42, help="rng_seed（默认 42）")
    parser.add_argument("--verify", action="store_true", help="同 seed 双跑校验确定性")
    parser.add_argument("--dump-events", metavar="FILE", help="事件流写入 JSON 文件")
    args = parser.parse_args()

    from app.services.events.state_hash import state_hash
    from app.services.rules.api import run_historical_baseline

    result = run_historical_baseline(rng_seed=args.seed)
    h = state_hash(result["final_state"])
    ending = result.get("ending") or {}

    if args.verify:
        again = run_historical_baseline(rng_seed=args.seed)
        h2 = state_hash(again["final_state"])
        same_events = len(result["events"]) == len(again["events"]) and all(
            json.dumps(a, ensure_ascii=False, sort_keys=True)
            == json.dumps(b, ensure_ascii=False, sort_keys=True)
            for a, b in zip(result["events"], again["events"])
        )
        if h != h2 or not same_events:
            print(f"[FAIL] 确定性校验失败：hash {h[:16]} != {h2[:16]} "
                  f"或事件流不一致", file=sys.stderr)
            return 1
        print(f"[OK] 同 seed 双跑一致（events={len(result['events'])}）")

    if args.dump_events:
        with open(args.dump_events, "w", encoding="utf-8") as f:
            json.dump(result["events"], f, ensure_ascii=False, indent=1)
        print(f"事件流已写入 {args.dump_events}")

    print(f"seed={args.seed} 回合数=8 事件数={len(result['events'])}")
    print(f"结局: {ending.get('ending_type')} —— {ending.get('reason')}")
    print(f"state_hash: {h}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
