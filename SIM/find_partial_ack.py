import re
import argparse
from pathlib import Path

SEND_RE = re.compile(
    r'^\+\s+(?P<t>\d+(?:\.\d+)?)\s+1\s+2\s+tcp\s+(?P<size>\d+)\s+\S+\s+1\s+1\.0\s+3\.1\s+(?P<seq>\d+)\s+(?P<pid>\d+)\s*$'
)

ACK_RE = re.compile(
    r'^r\s+(?P<t>\d+(?:\.\d+)?)\s+2\s+1\s+ack\s+(?P<size>\d+)\s+\S+\s+1\s+3\.1\s+1\.0\s+(?P<ack>\d+)\s+(?P<pid>\d+)\s*$'
)

def parse_events(path: Path):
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
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", required=True)
    args = ap.parse_args()

    seen = set()
    highest_sent = -1

    last_ack = -1
    dupacks = 0

    in_fast_recovery = False
    recover = -1
    fr_start_ack = -1
    fr_start_t = None
    fr_start_line = None

    # retransmissions after entering FR
    recent_retx = []

    candidates = []

    for ev in parse_events(Path(args.trace)):
        if ev["type"] == "send":
            seq = ev["seq"]
            if seq > highest_sent:
                highest_sent = seq

            is_retx = seq in seen
            if not is_retx:
                seen.add(seq)
            else:
                if in_fast_recovery:
                    recent_retx.append(ev)

        else:
            ack = ev["ack"]

            if ack > last_ack:
                # new ACK
                if in_fast_recovery and ack < recover:
                    # This is exactly a partial ACK candidate
                    next_retx = None
                    for r in recent_retx:
                        if r["t"] >= ev["t"]:
                            next_retx = r
                            break

                    candidates.append({
                        "fr_start_t": fr_start_t,
                        "fr_start_line": fr_start_line,
                        "fr_start_ack": fr_start_ack,
                        "recover": recover,
                        "partial_ack_t": ev["t"],
                        "partial_ack_line": ev["lineno"],
                        "partial_ack": ack,
                        "next_retx": next_retx,
                        "raw": ev["raw"],
                    })

                if in_fast_recovery and ack >= recover:
                    in_fast_recovery = False
                    recover = -1
                    fr_start_ack = -1
                    fr_start_t = None
                    fr_start_line = None
                    recent_retx = []

                last_ack = ack
                dupacks = 0

            elif ack == last_ack:
                dupacks += 1

                if not in_fast_recovery and dupacks == 3:
                    in_fast_recovery = True
                    recover = highest_sent
                    fr_start_ack = ack
                    fr_start_t = ev["t"]
                    fr_start_line = ev["lineno"]
                    recent_retx = []

    print("=== Partial ACK candidates ===")
    for i, c in enumerate(candidates, start=1):
        print(f"\nCandidate #{i}")
        print(f"  FR starts at t={c['fr_start_t']:.5f}, dupACK={c['fr_start_ack']}, recover={c['recover']}, line={c['fr_start_line']}")
        print(f"  Partial ACK at t={c['partial_ack_t']:.5f}, ack={c['partial_ack']}, line={c['partial_ack_line']}")
        print(f"  Raw ACK line: {c['raw']}")
        if c["next_retx"] is not None:
            r = c["next_retx"]
            print(f"  Next retransmission after partial ACK: t={r['t']:.5f}, seq={r['seq']}, line={r['lineno']}")
            print(f"  Raw RETX line: {r['raw']}")
        else:
            print("  No following retransmission found inside the same FR block")

    print(f"\nTotal candidates: {len(candidates)}")

if __name__ == "__main__":
    main()