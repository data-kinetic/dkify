"""Fold each line of a commit message (stdin) to the text a reader sees, so look-alike and invisible
characters cannot hide an AI credit from commit-msg.sh's banned-phrase check (#522). Stdlib only;
commit-msg.sh --range runs it when python3 is on PATH.

Compatibility forms (full-width, mathematical bold) fold by NFKC; combining marks, format and tag
characters drop; blank fillers become spaces; dashes become `-`; Cyrillic and Greek look-alikes
become Latin. A line with a right-to-left override also carries its folded text reversed."""

import sys
import unicodedata

BLANKS = {0x115F, 0x1160, 0x2800, 0x3164, 0xFFA0}
DASHES = dict.fromkeys(map(ord, "­‐‑‒–—―⁃−ー﹣－"), "-")
LOOKALIKE = str.maketrans("АВСЕНІЈКМОРЅТХУаеіјорсѕухΑΒΕΗΙΚΜΝΟΡΤΥΧαεικνορτυχ",
                          "ABCEHIJKMOPSTXYaeijopcsyxABEHIKMNOPTYXaeiknoptux")


def fold(line: str) -> str:
    out = []
    for ch in unicodedata.normalize("NFKD", line.translate(DASHES)):
        if ord(ch) in BLANKS:
            out.append(" ")
        elif unicodedata.category(ch) not in ("Mn", "Me", "Cf"):
            out.append(ch)
    return unicodedata.normalize("NFKC", "".join(out)).translate(LOOKALIKE)


if __name__ == "__main__":
    for raw in sys.stdin:
        raw = raw.rstrip("\n")
        folded = fold(raw)
        print(folded + (f" {folded[::-1]}" if "‮" in raw or "‭" in raw else ""))
