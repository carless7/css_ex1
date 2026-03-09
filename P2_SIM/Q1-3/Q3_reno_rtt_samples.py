import re
import argparse
from pathlib import Path

SEND_RE = re.compile(
    r'^\+\s+(?P<t>\d+(?:\.\d+)?)\s+1\s+2\s+tcp\s+(?P<size>\d+)\s+\S+\s+1\s+1\.0\s+3\.1\s+(?P<seq>\d+)\s+(?P<pid>\d+)\s*$'
)

ACK_RE = re.compile(
    r'^r\s+(?P<t>\d+(?:\.\d+)?)\s+2\s+1\s+ack\s+(?P<size>\d+)\s+\S+\s+1\s+3\.1\s+1\.0\s+(?P<ack>\d+)\s+(?P<pid>\d+)\s*$'
)


def parse_trace_lines(path: Path):
    with path.open() as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()

            m = SEND_RE.match(line)
            if m and int(m.group("size")) > 40:
                yield {
                    "type": "send",
                    "lineno": lineno,
                    "t": float(m.group("t")),
                    "seq": int(m.group("seq")),
                    "size": int(m.group("size")),
                    "pid": int(m.group("pid")),
                    "raw": line,
                }
                continue

            m = ACK_RE.match(line)
            if m:
                yield {
                    "type": "ack",
                    "lineno": lineno,
                    "t": float(m.group("t")),
                    "ack": int(m.group("ack")),
                    "pid": int(m.group("pid")),
                    "raw": line,
                }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trace", required=True)
    args = parser.parse_args()

    sent_once = set()

    # Karn/Partridge single active RTT measurement
    rtt_active = False
    rtt_seq = None
    rtt_t0 = None
    rtt_line = None

    last_ack = -1
    dup_count = 0

    samples = []
    canceled = []

    for ev in parse_trace_lines(Path(args.trace)):
        if ev["type"] == "send":
            seq = ev["seq"]

            is_retx = seq in sent_once
            if not is_retx:
                sent_once.add(seq)
            else:
                # Any retransmission invalidates an outstanding RTT sample
                if rtt_active:
                    canceled.append({
                        "reason": "retransmission-before-ack",
                        "rtt_seq": rtt_seq,
                        "rtt_t0": rtt_t0,
                        "cancel_t": ev["t"],
                        "cancel_line": ev["lineno"],
                        "retrans_seq": seq,
                    })
                    rtt_active = False
                    rtt_seq = None
                    rtt_t0 = None
                    rtt_line = None

            # Start a new RTT measurement only if none is active
            if not rtt_active:
                rtt_active = True
                rtt_seq = seq
                rtt_t0 = ev["t"]
                rtt_line = ev["lineno"]

        elif ev["type"] == "ack":
            ack = ev["ack"]

            if ack > last_ack:
                # New cumulative ACK
                dup_count = 0
                last_ack = ack

                if rtt_active and ack >= rtt_seq:
                    samples.append({
                        "seq": rtt_seq,
                        "send_t": rtt_t0,
                        "ack_t": ev["t"],
                        "rtt": ev["t"] - rtt_t0,
                        "send_line": rtt_line,
                        "ack_line": ev["lineno"],
                        "ack_value": ack,
                    })
                    rtt_active = False
                    rtt_seq = None
                    rtt_t0 = None
                    rtt_line = None

            elif ack == last_ack:
                dup_count += 1

                # 3rd duplicate ACK => cancel RTT measurement
                if dup_count == 3 and rtt_active:
                    canceled.append({
                        "reason": "third-dup-ack",
                        "rtt_seq": rtt_seq,
                        "rtt_t0": rtt_t0,
                        "cancel_t": ev["t"],
                        "cancel_line": ev["lineno"],
                        "ack_value": ack,
                    })
                    rtt_active = False
                    rtt_seq = None
                    rtt_t0 = None
                    rtt_line = None

    print("=== RTT samples that DO contribute ===")
    for s in samples[:80]:
        print(
            f"seq={s['seq']:4d}  send={s['send_t']:.5f}  ack={s['ack_t']:.5f}  "
            f"RTT={s['rtt']:.5f}  ack_value={s['ack_value']}"
        )

    print("\n=== RTT samples canceled ===")
    for c in canceled:
        if c["reason"] == "third-dup-ack":
            print(
                f"seq={c['rtt_seq']:4d} canceled by 3rd dupACK "
                f"ack={c['ack_value']} at t={c['cancel_t']:.5f}"
            )
        else:
            print(
                f"seq={c['rtt_seq']:4d} canceled by retransmission "
                f"(retrans_seq={c['retrans_seq']}) at t={c['cancel_t']:.5f}"
            )

    print("\n=== Summary ===")
    print(f"RTT-updating seq count: {len(samples)}")
    print(f"Canceled seq count:     {len(canceled)}")


if __name__ == "__main__":
    main()