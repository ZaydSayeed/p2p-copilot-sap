"""CLI: python -m app.synthetic --seed 42 --invoices 500 --out ../data/generated"""

import argparse
from collections import Counter
from pathlib import Path

from app.synthetic.generator import SyntheticP2PGenerator


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic SAP P2P data.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--invoices", type=int, default=500)
    parser.add_argument("--suppliers", type=int, default=40)
    parser.add_argument("--defect-rate", type=float, default=0.35)
    parser.add_argument("--out", type=Path, default=Path("../data/generated"))
    args = parser.parse_args()

    generator = SyntheticP2PGenerator(seed=args.seed, defect_rate=args.defect_rate)
    dataset = generator.generate(n_invoices=args.invoices, n_suppliers=args.suppliers)
    dataset.write_json(args.out)

    counts = Counter(code for codes in dataset.labels.values() for code in codes)
    clean = sum(1 for codes in dataset.labels.values() if not codes)
    print(f"Wrote {len(dataset.invoices)} invoices to {args.out} ({clean} clean)")
    for code, n in sorted(counts.items()):
        print(f"  {code:<26} {n}")


if __name__ == "__main__":
    main()
