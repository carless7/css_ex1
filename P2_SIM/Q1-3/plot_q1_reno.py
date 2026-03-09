import re
import math
import argparse
from pathlib import Path
import matplotlib.pyplot as plt # pyright: ignore[reportMissingModuleSource]

SEND_RE = re.compile(
    r'^\+\s+(?P<t>\d+(?:\.\d+)?)\s+1\s+2\s+tcp\s+(?P<size>\d+)\s+\S+\s+1\s+1\.0\s+3\.1\s+(?P<seq>\d+)\s+(?P<pid>\d+)\s*$'
)

ACK_RE = re.compile(
    r'^r\s+(?P<t>\d+(?:\.\d+)?)\s+2\s+1\s+ack\s+(?P<size>\d+)\s+\S+\s+1\s+3\.1\s+1\.0\s+(?P<ack>\d+)\s+(?P<pid>\d+)\s*$'
)


def parse_trace(trace_path: Path):
    events = []
    with trace_path.open() as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()

            m = SEND_RE.match(line)
            if m and int(m.group("size")) > 40:
                events.append({
                    "type": "send",
                    "lineno": lineno,
                    "t": float(m.group("t")),
                    "seq": int(m.group("seq")),
                    "size": int(m.group("size")),
                    "pid": int(m.group("pid")),
                    "raw": line,
                })
                continue

            m = ACK_RE.match(line)
            if m:
                events.append({
                    "type": "ack",
                    "lineno": lineno,
                    "t": float(m.group("t")),
                    "ack": int(m.group("ack")),
                    "pid": int(m.group("pid")),
                    "raw": line,
                })

    return events


def parse_sim_log(cw_path: Path):
    t, cw, rto = [], [], []
    with cw_path.open() as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) < 3:
                continue
            t.append(float(parts[0]))
            cw.append(float(parts[1]))
            rto.append(float(parts[2]))
    return t, cw, rto


def step_sample(step_t, step_y, sample_t):
    out = []
    j = 0
    cur = step_y[0]
    for x in sample_t:
        while j + 1 < len(step_t) and step_t[j + 1] <= x:
            j += 1
            cur = step_y[j]
        out.append(cur)
    return out


def rmse(a, b):
    if not a:
        return 0.0
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)) / len(a))


def reconstruct_reno(events, tick=0.01, tol=0.02):
    # Reno state
    cwnd = 1.0
    ssthresh = 10.0
    in_fast_recovery = False
    recover = -1

    # RTT estimator (raw scaled variables as in slides)
    srtt = None
    rttvar = None
    timeout = 3.0  # initial timeout from slides

    # One RTT measurement active
    rtt_active = False
    rtt_seq = None
    rtt_send_t = None

    # One retransmission timer
    timer_active = False
    timer_expiry = None

    # ACK / sender state
    highest_ack = -1
    dupacks = 0
    pending_fast_seq = None
    third_dup_time = None

    # track seen/new/retransmitted packets
    seen_seq = set()
    outstanding = set()
    highest_sent = 0

    cw_t = [0.0]
    cw_y = [1.0]

    rto_t = [0.0]
    rto_y = [3.0]

    fast_retx = []
    timeout_retx = []

    for ev in events:
        t = ev["t"]

        if ev["type"] == "send":
            seq = ev["seq"]
            is_retx = seq in seen_seq

            if not is_retx:
                seen_seq.add(seq)
                outstanding.add(seq)
                highest_sent = max(highest_sent, seq)

                # Start RTT measurement only for first transmission, never for retransmissions
                if not rtt_active:
                    rtt_active = True
                    rtt_seq = seq
                    rtt_send_t = t

                # Start retransmission timer if inactive
                if not timer_active:
                    timer_active = True
                    timer_expiry = t + timeout

            else:
                # retransmission
                outstanding.add(seq)

                # Fast retransmit if it matches the packet predicted by 3 dupACKs
                if pending_fast_seq == seq and third_dup_time is not None and abs(t - third_dup_time) <= tol:
                    pending_fast_seq = None
                    dupacks = 0
                    third_dup_time = None

                    # fast retransmit restarts timer
                    timer_active = True
                    timer_expiry = t + timeout

                    fast_retx.append((t, seq))

                # Timeout-based retransmission only if the timer should already have expired
                elif timer_active and timer_expiry is not None and t + tol >= timer_expiry:
                    ssthresh = max(cwnd / 2.0, 1.0)
                    cwnd = 1.0
                    in_fast_recovery = False
                    recover = -1

                    timeout = max(0.2, 2.0 * timeout)

                    rtt_active = False
                    rtt_seq = None
                    rtt_send_t = None

                    timer_active = True
                    timer_expiry = t + timeout

                    cw_t.append(t)
                    cw_y.append(cwnd)
                    rto_t.append(t)
                    rto_y.append(timeout)
                    timeout_retx.append((t, seq))

                else:
                    # retransmission inside an already ongoing recovery episode:
                    # do not change cwnd again
                    pass

        elif ev["type"] == "ack":
            ack = ev["ack"]

            if ack > highest_ack:
                # new cumulative ACK
                prev_highest_ack = highest_ack
                highest_ack = ack
                dupacks = 0

                # remove acked packets from flight
                outstanding = {s for s in outstanding if s > ack}

                # valid RTT sample only if no retransmission contaminated it
                if rtt_active and ack >= rtt_seq:
                    rtt_sample = t - rtt_send_t
                    rtt_ticks = max(1, int(round(rtt_sample / tick)))

                    # exact ns-style integer arithmetic
                    if srtt is None:
                        srtt = rtt_ticks << 3      # SRTT scaled by 8
                        rttvar = rtt_ticks << 1    # RTTVAR scaled by 2*RTT initially
                    else:
                        delta = rtt_ticks - (srtt >> 3)
                        srtt += delta

                        adelta = abs(delta)
                        adelta -= (rttvar >> 2)
                        rttvar += adelta

                        if rttvar < 1:
                            rttvar = 1


                    timeout_ticks = (srtt >> 3) + rttvar
                    timeout = timeout_ticks * tick
                    if timeout < 0.2:
                        timeout = 0.2

                    rtt_active = False
                    rtt_seq = None
                    rtt_send_t = None

                    rto_t.append(t)
                    rto_y.append(timeout)

                # Reno cwnd update
                if in_fast_recovery:
                    # Plain Reno exits fast recovery on the first new ACK
                    cwnd = ssthresh
                    in_fast_recovery = False
                    recover = -1
                else:
                    if cwnd < ssthresh:
                        cwnd += 1.0
                    else:
                        cwnd += 1.0 / cwnd

                cw_t.append(t)
                cw_y.append(cwnd)

                # restart / stop timer
                if outstanding:
                    timer_active = True
                    timer_expiry = t + timeout
                else:
                    timer_active = False
                    timer_expiry = None

            elif ack == highest_ack:
                dupacks += 1

                if not in_fast_recovery and dupacks == 3:
                    flight_size = max(highest_sent - highest_ack, 1)
                    ssthresh = max(flight_size / 2.0, 2.0)
                    cwnd = ssthresh
                    in_fast_recovery = True
                    recover = highest_sent

                    pending_fast_seq = ack + 1
                    third_dup_time = t

                    rtt_active = False
                    rtt_seq = None
                    rtt_send_t = None

                    cw_t.append(t)
                    cw_y.append(cwnd)

    return {
        "cw_t": cw_t,
        "cw_y": cw_y,
        "rto_t": rto_t,
        "rto_y": rto_y,
        "fast_retx": fast_retx,
        "timeout_retx": timeout_retx,
    }

def parse_timeout_sim(path: Path):
    t, rto = [], []
    with path.open() as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) != 2:
                continue
            try:
                tt = float(parts[0])
                rr = float(parts[1])
            except ValueError:
                continue
            t.append(tt)
            rto.append(rr)
    return t, rto


def plot_compare(sim_t, sim_y, rec_t, rec_y, title, ylabel, out_path):
    plt.figure(figsize=(11, 4.5))
    plt.plot(sim_t, sim_y, label="sim")
    plt.step(rec_t, rec_y, where="post", label="teo")
    plt.title(title)
    plt.xlabel("Time (s)")
    plt.ylabel(ylabel)
    plt.grid(True)
    plt.legend()
    plt.tight_layout()
    plt.savefig(out_path)
    plt.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", required=True)
    ap.add_argument("--cw", required=True)
    ap.add_argument("--timeout-sim", required=True)
    ap.add_argument("--prefix", default="p2_reno")
    args = ap.parse_args()

    events = parse_trace(Path(args.trace))

    # cwnd from simulator log (.cw)
    sim_t, sim_cw, _ = parse_sim_log(Path(args.cw))

    # timeout from patched ns stdout redirection
    sim_rto_t, sim_rto = parse_timeout_sim(Path(args.timeout_sim))

    rec = reconstruct_reno(events)

    rec_cw_on_sim = step_sample(rec["cw_t"], rec["cw_y"], sim_t)
    rec_rto_on_sim = step_sample(rec["rto_t"], rec["rto_y"], sim_rto_t)

    cw_err = rmse(sim_cw, rec_cw_on_sim)
    rto_err = rmse(sim_rto, rec_rto_on_sim)

    print(f"Fast retransmissions detected: {len(rec['fast_retx'])}")
    print(f"Timeout retransmissions detected: {len(rec['timeout_retx'])}")
    print(f"RMSE cwnd: {cw_err:.6f}")
    print(f"RMSE rto : {rto_err:.6f}")

    print("\nFirst fast retransmissions:")
    for t, seq in rec["fast_retx"][:10]:
        print(f"t={t:.5f} seq={seq}")

    print("\nFirst timeout retransmissions:")
    for t, seq in rec["timeout_retx"][:10]:
        print(f"t={t:.5f} seq={seq}")

    plot_compare(
        sim_t, sim_cw,
        rec["cw_t"], rec["cw_y"],
        "CW Reno Q1: sim vs teo",
        "cwnd (segments)",
        f"{args.prefix}_cw_q1_compare.png"
    )

    plot_compare(
        sim_rto_t, sim_rto,
        rec["rto_t"], rec["rto_y"],
        "TO Reno Q1: sim vs teo",
        "RTO (s)",
        f"{args.prefix}_rto_q1_compare.png"
    )

    print(f"\nGenerated: {args.prefix}_cw_q1_compare.png")
    print(f"Generated: {args.prefix}_rto_q1_compare.png")


if __name__ == "__main__":
    main()