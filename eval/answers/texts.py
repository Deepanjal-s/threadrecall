"""Turn the places of spec.json into the text that the reader sees. Runs on Kaggle, next to sift.py."""
import json
import re
import sys
from hashlib import sha1
from pathlib import Path

from sift import sift

DECORATION = re.compile("\ue200[^\ue201]*\ue201|【[^】\n]*†[^】\n]*】|\\*\\*")  # as in threadrecall/exports.py


def contexts(question, arms):
    sessions = [[(turn["role"], DECORATION.sub("", turn["content"]).strip()) for turn in session]
                for session in question["haystack_sessions"]]
    decisions = sift(sessions)
    for arm, lines in arms.items():
        blocks, last = [], None
        for session, turn, base, *cut in lines:
            role, text = sessions[session][turn]
            if base == "kept":
                text = decisions[session][turn].kept
            if session != last:
                blocks.append([f"### Session Date: {question['haystack_dates'][session]}"])
                last = session
            if cut:
                letters, mark = cut
                text = text[:letters] + mark
            blocks[-1].append(f"{role}: {text}")
        text = "\n\n".join("\n".join(block) for block in blocks)
        # Arms with the same text share one answer.
        yield {"qid": question["question_id"], "arm": arm, "ids": [sha1(text.encode()).hexdigest()[:16]], "text": text}


def main():
    data, spec, output = map(Path, sys.argv[1:])
    spec = json.loads(spec.read_text())
    with output.open("w") as file:
        for question in json.loads(data.read_text(encoding="utf-8")):
            for row in contexts(question, spec.get(question["question_id"], {})):
                file.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main()
