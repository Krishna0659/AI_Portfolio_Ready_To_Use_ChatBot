"""Render the README figure from the committed experiment data using only Python."""
from pathlib import Path
import json
from xml.sax.saxutils import escape

docs = Path(__file__).resolve().parents[1] / "docs"
data = json.loads((docs / "enterprise-results.json").read_text())
rows = [r for r in data if r["split"] == "held"]
names = {"dense": "Dense", "lexical": "BM25", "hybrid": "RRF",
         "reranked": "RRF + cross-encoder", "adaptive": "Adaptive"}
svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="395" viewBox="0 0 1000 395" role="img">',
       '<title>Offline retrieval scores and response latency for five strategies</title>',
       '<rect width="1000" height="395" rx="14" fill="#101f32"/>']


def label(x, y, value, size=16, color="#f4f7fc", weight=400):
    svg.append(f'<text x="{x}" y="{y}" font-family="Arial,sans-serif" font-size="{size}" '
               f'font-weight="{weight}" fill="{color}">{escape(value)}</text>')


def bar(x, y, width, color):
    svg.append(f'<rect x="{x}" y="{y}" width="{width:.2f}" height="8" rx="3" fill="{color}"/>')


label(28, 39, "Retrieval quality and response latency", 25, weight=700)
label(28, 69, "Held split   /   64 answerable cases for quality   /   80 queries for latency   /   CPU inference", 16, "#b5c8da")
for x, title in [(28, "Strategy"), (235, "Recall @ 5"), (466, "nDCG @ 5"), (700, "Response p95")]:
    label(x, 113, title, 17, weight=700)
for i, row in enumerate(rows):
    y = 155 + i*43
    label(28, y, names[row["strategy"]])
    for x, metric, maximum, width, color in [(235,"recall",1,145,"#47dec3"),
                                             (466,"ndcg",1,145,"#81baff"),
                                             (700,"response_ms95",200,175,"#ffbf73")]:
        v = row[metric]
        bar(x, y-10, width, "#31445b")
        bar(x, y-10, width*v/maximum, color)
        label(x+width+9, y, f"{v:.3f}" if maximum==1 else f"{v:.1f} ms", 15)
label(28, 369, "Quality scales from 0 to 1. Latency scales from 0 to 200 ms and includes deterministic excerpt selection.", 15, "#b5c8da")
svg.append("</svg>")
(docs / "enterprise-comparison.svg").write_text("\n".join(svg)+"\n", encoding="utf8")
