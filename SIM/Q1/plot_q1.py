#!/usr/bin/env python3
"""Question 1 plotting utility.

Parses ns-2 trace lines to identify:
- TCP data segment sends from sender (n1->n2)
- ACK receptions at sender (n2->n1)

Then reconstructs a lightweight cwnd/RTO estimate from those events and compares it
against simulator logged values (from q1_rfc793_cw_rto.log).
"""

from __future__ import annotations

import argparse
import math
import re
import matplotlib.pyplot as plt
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple


# Regex 1: TCP segments sent from sender TCP agent (n1 -> n2)
SEGMENT_SENT_RE = re.compile(
    r"^(?P<event>[-+s])\s+(?P<time>\d+\.\d+)\s+1\s+2\s+tcp\s+\d+\s+.*?(?P<seq>\d+)\s+\d+\s*$"
)

# Regex 2: ACKs received at sender TCP agent (n2 -> n1)
ACK_RECV_RE = re.compile(
    r"^(?P<event>r)\s+(?P<time>\d+\.\d+)\s+2\s+1\s+ack\s+\d+\s+.*?(?P<ack>\d+)\s+\d+\s*$"
)


@dataclass
class Sample:
    t: float
    v: float


def read_trace_events(trace_path: Path) -> Tuple[List[Tuple[float, int]], List[Tuple[float, int]]]:
    sent: List[Tuple[float, int]] = []
    acks: List[Tuple[float, int]] = []

    for line in trace_path.read_text().splitlines():
        m = SEGMENT_SENT_RE.match(line)
        if m:
            sent.append((float(m.group("time")), int(m.group("seq"))))
            continue
        m = ACK_RECV_RE.match(line)
        if m:
            acks.append((float(m.group("time")), int(m.group("ack"))))

    sent.sort()
    acks.sort()
    return sent, acks


def reconstruct_from_events(
    sent: Iterable[Tuple[float, int]],
    acks: Iterable[Tuple[float, int]],
    tick_s: float = 0.01,
    delta1: float = 1 / 8,
    delta2: float = 1 / 4,
    mu: float = 1.0,
    phi: float = 4.0,
    init_rto: float = 1.0,
    ssthresh_init: float = 10.0,
) -> Tuple[List[Sample], List[Sample]]:
    sent_map: Dict[int, float] = {}
    cwnd = 1.0
    srtt: Optional[float] = None
    rttvar: Optional[float] = None
    rto = init_rto

    cw_samples: List[Sample] = [Sample(0.0, cwnd)]
    rto_samples: List[Sample] = [Sample(0.0, rto)]

    for t, seq in sent:
        sent_map[seq] = t

    last_ack = -1
    ssthresh = ssthresh_init
    for t, ack in acks:
        if ack > last_ack:
            if cwnd < ssthresh:
                cwnd += 1.0
            else:
                cwnd += 1.0 / max(cwnd, 1.0)
            cw_samples.append(Sample(t, cwnd))
            last_ack = ack

        if ack in sent_map:
            r = max(t - sent_map[ack], tick_s)
            if srtt is None:
                srtt = r
                rttvar = r / 2
            else:
                assert rttvar is not None
                rttvar = (1 - delta2) * rttvar + delta2 * abs(srtt - r)
                srtt = (1 - delta1) * srtt + delta1 * r
            rto = mu * srtt + phi * rttvar
            rto = math.ceil(rto / tick_s) * tick_s
            rto_samples.append(Sample(t, rto))

    return cw_samples, rto_samples


def read_simulator_cw_rto(path: Path, tick_s: float = 0.01) -> Tuple[List[Sample], List[Sample]]:
    """Read simulator log.

    Supports both formats:
    - old: time cw srtt rttvar rto
    - new: time cw srtt rttvar rto jk_rto
    """
    cw, rto = [], []
    for line in path.read_text().splitlines():
        parts = line.strip().split()
        if len(parts) < 5:
            continue
        t = float(parts[0])
        cwnd = float(parts[1])
        srtt_ticks = float(parts[2])
        rttvar_ticks = float(parts[3])
        rto_ticks = float(parts[4])
        jk_ticks = float(parts[5]) if len(parts) > 5 else (srtt_ticks + 4.0 * rttvar_ticks)

        cw.append(Sample(t, cwnd))

        if rto_ticks > 0:
            rto.append(Sample(t, rto_ticks * tick_s))
        elif jk_ticks > 0:
            rto.append(Sample(t, jk_ticks * tick_s))
    return cw, rto


def plot_and_save(
    out_png: Path,
    recon_cw: List[Sample],
    recon_rto: List[Sample],
    sim_cw: List[Sample],
    sim_rto: List[Sample],
) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True)

    axes[0].plot([s.t for s in recon_cw], [s.v for s in recon_cw], label="reconstructed cwnd")
    axes[0].plot([s.t for s in sim_cw], [s.v for s in sim_cw], label="simulator cwnd", alpha=0.7)
    axes[0].set_ylabel("cwnd (segments)")
    axes[0].grid(True, alpha=0.3)
    axes[0].legend()

    axes[1].plot([s.t for s in recon_rto], [s.v for s in recon_rto], label="reconstructed RTO")
    axes[1].plot([s.t for s in sim_rto], [s.v for s in sim_rto], label="simulator RTO", alpha=0.7)
    axes[1].set_xlabel("time (s)")
    axes[1].set_ylabel("RTO (s)")
    axes[1].grid(True, alpha=0.3)
    axes[1].legend()

    fig.tight_layout()
    fig.savefig(out_png, dpi=150)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Question 1 cwnd/RTO reconstruction + comparison plot")
    p.add_argument("--trace", required=True, type=Path, help="ns-2 trace file")
    p.add_argument("--sim-cw-rto", required=True, type=Path, help="simulator cw/rto log")
    p.add_argument("--out", default=Path("q1_cwnd_rto_compare.png"), type=Path)
    p.add_argument("--ssthresh", type=float, default=10.0, help="slow-start threshold used by reconstruction")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    sent, acks = read_trace_events(args.trace)
    recon_cw, recon_rto = reconstruct_from_events(sent, acks, ssthresh_init=args.ssthresh)
    sim_cw, sim_rto = read_simulator_cw_rto(args.sim_cw_rto)
    plot_and_save(args.out, recon_cw, recon_rto, sim_cw, sim_rto)

    print(f"sent_segments={len(sent)} ack_events={len(acks)}")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()