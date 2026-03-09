import re
import argparse
from pathlib import Path

RX_RE = re.compile(
    r'^r\s+(?P<t>\d+(?:\.\d+)?)\s+2\s+3\s+tcp\s+(?P<size>\d+)\s+\S+\s+1\s+1\.0\s+3\.1\s+(?P<seq>\d+)\s+(?P<pid>\d+)\s*$'
)

def compute_goodput(trace_path: Path, mss_bytes: int = 1000, t_start: float = 0.0, t_end: float = 200.0):
    received_once = set()
    first_t = None
    last_t = None

    with trace_path.open() as f:
        for line in f:
            line = line.strip()
            m = RX_RE.match(line)
            if not m:
                continue

            t = float(m.group("t"))
            seq = int(m.group("seq"))
            size = int(m.group("size"))

            if t < t_start or t > t_end:
                continue

            if size <= 40:
                continue

            if seq not in received_once:
                received_once.add(seq)
                if first_t is None:
                    first_t = t
                last_t = t

    useful_bytes = len(received_once) * mss_bytes
    duration = t_end - t_start
    throughput_bps = (useful_bytes * 8.0) / duration if duration > 0 else 0.0
    throughput_kbps = throughput_bps / 1000.0

    return {
        "segments": len(received_once),
        "useful_bytes": useful_bytes,
        "duration": duration,
        "throughput_bps": throughput_bps,
        "throughput_kbps": throughput_kbps,
        "first_rx_time": first_t,
        "last_rx_time": last_t,
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", required=True)
    ap.add_argument("--label", default="run")
    ap.add_argument("--mss", type=int, default=1000)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--end", type=float, default=200.0)
    args = ap.parse_args()

    res = compute_goodput(Path(args.trace), mss_bytes=args.mss, t_start=args.start, t_end=args.end)

    print(f"Label:              {args.label}")
    print(f"Unique TCP segments:{res['segments']}")
    print(f"Useful bytes:       {res['useful_bytes']}")
    print(f"Interval (s):       {res['duration']}")
    print(f"First RX time:      {res['first_rx_time']}")
    print(f"Last RX time:       {res['last_rx_time']}")
    print(f"Throughput (bps):   {res['throughput_bps']:.2f}")
    print(f"Throughput (kbps):  {res['throughput_kbps']:.4f}")

if __name__ == "__main__":
    main()