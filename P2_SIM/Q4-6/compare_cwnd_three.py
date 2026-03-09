import argparse
from pathlib import Path
import matplotlib.pyplot as plt

def parse_cw(path: Path):
    t, cw = [], []
    with path.open() as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) < 2:
                continue
            t.append(float(parts[0]))
            cw.append(float(parts[1]))
    return t, cw

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reno", required=True)
    ap.add_argument("--red_false", required=True)
    ap.add_argument("--red_true", required=True)
    ap.add_argument("--out", default="q6_cwnd_compare.png")
    args = ap.parse_args()

    t1, c1 = parse_cw(Path(args.reno))
    t2, c2 = parse_cw(Path(args.red_false))
    t3, c3 = parse_cw(Path(args.red_true))

    plt.figure(figsize=(11, 4.8))
    plt.plot(t1, c1, label="Reno no RED")
    plt.plot(t2, c2, label="Reno + RED wait=false")
    plt.plot(t3, c3, label="Reno + RED wait=true")
    plt.xlabel("Time (s)")
    plt.ylabel("cwnd (segments)")
    plt.title("Q6 - Congestion window comparison")
    plt.grid(True)
    plt.legend()
    plt.tight_layout()
    plt.savefig(args.out)
    plt.close()

    print(args.out)

if __name__ == "__main__":
    main()