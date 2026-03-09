import re
import argparse
from pathlib import Path
import matplotlib.pyplot as plt # pyright: ignore[reportMissingModuleSource]


SEG_RE = re.compile(
    r'^\+\s+(?P<t>\d+(?:\.\d+)?)\s+1\s+2\s+tcp\s+(?P<size>\d+)\s+\S+\s+1\s+1\.0\s+3\.1\s+(?P<seq>\d+)\s+(?P<pid>\d+)\s*$'
)

DATA_RE = re.compile(
    r'^\+\s+(?P<t>\d+(?:\.\d+)?)\s+1\s+2\s+tcp\s+(?P<size>\d+)\s+\S+\s+1\s+1\.0\s+3\.1\s+(?P<seq>\d+)\s+(?P<pid>\d+)\s*$'
)

ACK_RE = re.compile(
    r'^r\s+(?P<t>\d+(?:\.\d+)?)\s+2\s+1\s+ack\s+(?P<size>\d+)\s+\S+\s+1\s+3\.1\s+1\.0\s+(?P<ack>\d+)\s+(?P<pid>\d+)\s*$'
)


def parse_trace(trace_path: Path):
    segs = []
    data = []
    acks = []

    with trace_path.open() as f:
        for line in f:
            line = line.strip()

            m = SEG_RE.match(line)
            if m:
                segs.append({
                    "t": float(m.group("t")),
                    "size": int(m.group("size")),
                    "seq": int(m.group("seq")),
                    "pid": int(m.group("pid")),
                    "raw": line,
                })

            m = DATA_RE.match(line)
            if m and int(m.group("size")) > 40:
                data.append({
                    "t": float(m.group("t")),
                    "size": int(m.group("size")),
                    "seq": int(m.group("seq")),
                    "pid": int(m.group("pid")),
                    "raw": line,
                })

            m = ACK_RE.match(line)
            if m:
                acks.append({
                    "t": float(m.group("t")),
                    "ack": int(m.group("ack")),
                    "pid": int(m.group("pid")),
                    "raw": line,
                })

    return segs, data, acks


def parse_cw(cw_path: Path):
    times = []
    cwnd = []
    rto = []

    with cw_path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) < 3:
                continue
            times.append(float(parts[0]))
            cwnd.append(float(parts[1]))
            rto.append(float(parts[2]))

    return times, cwnd, rto


def detect_retransmissions(data_events):
    seen = set()
    retrans = []

    for ev in data_events:
        seq = ev["seq"]
        if seq in seen:
            retrans.append(ev)
        else:
            seen.add(seq)

    return retrans


def reconstruct_cwnd_from_acks(acks, cwmax_threshold=10.0, cwini=1.0):
    """
    RFC793 + slow start reconstruction for this first scenario.
    Assumptions:
      - every NEW cumulative ACK updates cwnd once
      - no timeout/reset events in this run
      - no fast retransmit behavior needed here
    """
    times = [0.0]
    cwnds = [cwini]

    cwnd = cwini
    last_ack = -1

    for ev in acks:
        ack = ev["ack"]
        t = ev["t"]

        # ignore duplicate / non-advancing ACKs
        if ack <= last_ack:
            continue

        # one cwnd update per new ACK
        if cwnd < cwmax_threshold:
            cwnd += 1.0
        else:
            cwnd += 1.0 / cwnd

        last_ack = ack
        times.append(t)
        cwnds.append(cwnd)

    return times, cwnds


def sample_step_function(step_times, step_values, sample_times):
    """
    Evaluate a right-continuous step function defined by (step_times, step_values)
    at the times in sample_times.
    """
    out = []
    j = 0
    current = step_values[0]

    for t in sample_times:
        while j + 1 < len(step_times) and step_times[j + 1] <= t:
            j += 1
            current = step_values[j]
        out.append(current)

    return out


def plot_cwnd_comparison(sim_t, sim_cwnd, rec_t, rec_cwnd, out_path: Path):
    plt.figure(figsize=(11, 4.5))
    plt.plot(sim_t, sim_cwnd, label="simulator")
    plt.step(rec_t, rec_cwnd, where="post", label="reconstructed")
    plt.xlabel("Time (s)")
    plt.ylabel("cwnd (segments)")
    plt.title("Congestion window: simulator vs reconstructed")
    plt.grid(True)
    plt.legend()
    plt.tight_layout()
    plt.savefig(out_path)
    plt.close()


def plot_rto(sim_t, sim_rto, out_path: Path):
    plt.figure(figsize=(11, 4.5))
    plt.plot(sim_t, sim_rto, label="simulator rto")
    plt.xlabel("Time (s)")
    plt.ylabel("RTO (s)")
    plt.title("Timeout evolution (RFC793 direct simulator log)")
    plt.grid(True)
    plt.legend()
    plt.tight_layout()
    plt.savefig(out_path)
    plt.close()


def rmse(a, b):
    if not a:
        return 0.0
    return (sum((x - y) ** 2 for x, y in zip(a, b)) / len(a)) ** 0.5


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trace", required=True, help="ns trace file")
    parser.add_argument("--cw", required=True, help="cw/rto log file")
    parser.add_argument("--prefix", default="q1", help="output prefix")
    args = parser.parse_args()

    trace_path = Path(args.trace)
    cw_path = Path(args.cw)
    prefix = args.prefix

    segs, data, acks = parse_trace(trace_path)
    sim_t, sim_cwnd, sim_rto = parse_cw(cw_path)
    retrans = detect_retransmissions(data)

    rec_t, rec_cwnd = reconstruct_cwnd_from_acks(acks, cwmax_threshold=10.0, cwini=1.0)
    rec_on_sim_grid = sample_step_function(rec_t, rec_cwnd, sim_t)

    error = rmse(sim_cwnd, rec_on_sim_grid)

    print("=== Regex validation ===")
    print(f"TCP segments from sender (all): {len(segs)}")
    print(f"TCP data segments from sender:  {len(data)}")
    print(f"ACKs received at sender:        {len(acks)}")
    print(f"Retransmissions detected:       {len(retrans)}")

    print("\n=== Reconstruction summary ===")
    print(f"Reconstructed cwnd points:      {len(rec_t)}")
    print(f"RMSE(sim_cwnd, rec_cwnd):       {error:.6f}")

    print("\nFirst 10 ACKs used for cwnd reconstruction:")
    for ev in acks[:10]:
        print(ev["raw"])

    plot_cwnd_comparison(
        sim_t, sim_cwnd,
        rec_t, rec_cwnd,
        Path(f"{prefix}_cwnd_compare.png")
    )

    plot_rto(
        sim_t, sim_rto,
        Path(f"{prefix}_rto_simulator.png")
    )

    print("\nGenerated:")
    print(f"{prefix}_cwnd_compare.png")
    print(f"{prefix}_rto_simulator.png")


if __name__ == "__main__":
    main()