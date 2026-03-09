#!/usr/bin/env python3
"""Compute packet transmission order under the exercise WFQ tagging rules."""

from __future__ import annotations

import argparse
import heapq
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Packet:
    pid: str
    arrival: float
    length: float
    flow: int


def parse_weights(raw: str) -> dict[int, float]:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if not parts:
        raise ValueError("At least one flow weight must be provided.")

    weights: dict[int, float] = {}
    for i, value in enumerate(parts, start=1):
        weight = float(value)
        if weight <= 0:
            raise ValueError(f"Weight for flow {i} must be > 0.")
        weights[i] = weight / 100.0
    return weights


def parse_packets(path: Path) -> list[Packet]:
    packets: list[Packet] = []
    with path.open("r", encoding="utf-8") as f:
        for line_no, raw_line in enumerate(f, start=1):
            line = raw_line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) < 4:
                raise ValueError(
                    f"Invalid line {line_no}: expected 4 fields 'id arrival length flow'."
                )

            packets.append(
                Packet(
                    pid=parts[0],
                    arrival=float(parts[1]),
                    length=float(parts[2]),
                    flow=int(parts[3]),
                )
            )

    packets.sort(key=lambda p: p.arrival)
    return packets


def wfq_order(packets: list[Packet], weights: dict[int, float]) -> list[str]:
    for packet in packets:
        if packet.flow not in weights:
            raise ValueError(
                f"Missing weight for flow {packet.flow}. "
                f"Provide at least {packet.flow} comma-separated weights."
            )

    queue: list[tuple[float, int, Packet]] = []
    virtual_time = 0.0
    now = 0.0
    seq = 0
    arrival_idx = 0

    current_packet: Packet | None = None
    current_finish_tag = 0.0
    completion_time = float("inf")
    order: list[str] = []

    def enqueue(packet: Packet) -> None:
        nonlocal seq
        # The provided course scheduling trace tags packets with
        # F_i = V + L_i / w_f at arrival time, without per-flow FIFO tagging.
        # We mirror that rule so the output matches WFQ/Schedulings.txt.
        start_tag = virtual_time
        finish_tag = start_tag + packet.length / weights[packet.flow]
        heapq.heappush(queue, (finish_tag, seq, packet))
        seq += 1

    def maybe_start_service() -> None:
        nonlocal current_packet, current_finish_tag, completion_time, virtual_time
        if current_packet is None and queue:
            current_finish_tag, _, current_packet = heapq.heappop(queue)
            virtual_time = current_finish_tag
            completion_time = now + current_packet.length

    while arrival_idx < len(packets) or current_packet is not None or queue:
        next_arrival = (
            packets[arrival_idx].arrival if arrival_idx < len(packets) else float("inf")
        )

        if next_arrival <= completion_time:
            now = next_arrival
            while arrival_idx < len(packets) and packets[arrival_idx].arrival == now:
                enqueue(packets[arrival_idx])
                arrival_idx += 1
            maybe_start_service()
        else:
            now = completion_time
            order.append(current_packet.pid)
            current_packet = None
            completion_time = float("inf")
            maybe_start_service()

    return order


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Print packet IDs ordered by WFQ transmission sequence."
    )
    parser.add_argument("weights", help="Comma-separated flow weights in percentages (e.g. 50,10,40)")
    parser.add_argument("input_file", help="File containing packets: id arrival length flow")
    args = parser.parse_args()

    weights = parse_weights(args.weights)
    packets = parse_packets(Path(args.input_file))
    order = wfq_order(packets, weights)
    print(" ".join(order))


if __name__ == "__main__":
    main()