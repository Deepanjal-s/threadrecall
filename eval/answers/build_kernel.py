"""Build the private Kaggle notebook that answers the 359 test questions from every arm of spec.json.

    python eval/answers/build_kernel.py spec.json LAB/kaggle/answer-accuracy/build_kernel.py OUTPUT_FOLDER KAGGLE_USER [--pilot] [--part 1/2] [--name NAME]

Reader, judge and their prompts are taken unchanged from the earlier experiment, so the numbers can be compared.
"""
import argparse
import ast
import base64
import gzip
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = "Qwen/Qwen3-4B-Instruct-2507"
DATA = "https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/main/longmemeval_s_cleaned.json"


def cell(kind, source):
    return {"cell_type": kind, "metadata": {}, "source": source, **({"outputs": [], "execution_count": None} if kind == "code" else {})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("worker_source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("user")
    parser.add_argument("--pilot", action="store_true", help="only 8 questions, to see that everything runs")
    parser.add_argument("--name", default="lme-what-to-store")
    parser.add_argument("--part", help="for example 1/2: one of two notebooks that can run at the same time")
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    if args.pilot:
        spec = dict(sorted(spec.items())[:8])
    if args.part:
        part, parts = map(int, args.part.split("/"))
        spec = dict(sorted(spec.items())[part - 1::parts])
    tree = ast.parse(args.worker_source.read_text(encoding="utf-8"))
    worker = next(node.value.left.value for node in tree.body
                  if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "WORKER") % {"model": MODEL}
    # The reader gets the finished text. One answer per question and text.
    for old, new in (
        ('    if "block_split" not in row:\n        return context_text(q, ids)\n', '    return row["text"]\n'),
        ('    if "block_split" in row:\n        return row["qid"], tuple(row["ids"]), row["adapter"]\n', ""),
    ):
        assert worker.count(old) == 1, old
        worker = worker.replace(old, new)
    compile(worker, "worker.py", "exec")
    pack = lambda text: base64.b64encode(gzip.compress(text.encode(), mtime=0)).decode()
    files = {"spec.json": json.dumps(spec, separators=(",", ":")), "worker.py": worker.strip() + "\n",
             "texts.py": (HERE / "texts.py").read_text(encoding="utf-8"),
             "sift.py": (HERE.parents[1] / "src/threadrecall/sift.py").read_text(encoding="utf-8")}
    name = args.name + ("-pilot" if args.pilot else "") + (f"-part{part}" if args.part else "")
    notebook = {"nbformat": 4, "nbformat_minor": 5, "metadata": {
        "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}, "language_info": {"name": "python"}}, "cells": [
        cell("markdown", "# What to store: answers from a short memory (LongMemEval_s)"),
        cell("code", "import base64, gzip, os, subprocess, sys, urllib.request\nfrom pathlib import Path\nwork = Path('/kaggle/working')\n"
             f"for name, text in {({name: pack(text) for name, text in files.items()})!r}.items():\n"
             "    (work / name).write_bytes(gzip.decompress(base64.b64decode(text)))\n"
             f"if not (work / 'lme.json').exists():\n    urllib.request.urlretrieve({DATA!r}, work / 'lme.tmp')\n    (work / 'lme.tmp').replace(work / 'lme.json')\n"
             "subprocess.run([sys.executable, 'texts.py', 'lme.json', 'spec.json', 'contexts.jsonl'], cwd=work, check=True)\n"
             "print(sum(1 for _ in (work / 'contexts.jsonl').open()), 'contexts')"),
        cell("code", "import torch\ncount = max(1, torch.cuda.device_count())\n"
             "jobs = [subprocess.Popen([sys.executable, str(work / 'worker.py'), str(i), str(count)], env={**os.environ, "
             "'CUDA_VISIBLE_DEVICES': str(i), 'PYTORCH_CUDA_ALLOC_CONF': 'expandable_segments:True'}) for i in range(count)]\n"
             "codes = [job.wait() for job in jobs]\nif any(codes):\n    raise RuntimeError(f'worker exit codes: {codes}')\n"
             "for name in ('lme.json', 'worker.py', 'texts.py', 'sift.py', 'spec.json'):\n    (work / name).unlink()"),
    ]}
    for number, one in enumerate(notebook["cells"]):
        one["id"] = f"cell{number}"
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / f"{name}.ipynb").write_text(json.dumps(notebook), encoding="utf-8")
    (args.output / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{args.user}/{name}", "title": name.replace("-", " "), "code_file": f"{name}.ipynb", "language": "python",
        "kernel_type": "notebook", "is_private": True, "enable_gpu": True, "enable_internet": True, "dataset_sources": [],
        "competition_sources": [], "kernel_sources": []}, indent=2) + "\n")
    print(f"{len(spec)} questions, {(args.output / f'{name}.ipynb').stat().st_size / 1e3:.0f} kB")


if __name__ == "__main__":
    main()
