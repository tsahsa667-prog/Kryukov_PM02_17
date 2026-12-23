from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon, Rectangle

OUT = Path("docs/flowcharts")
fig, ax = plt.subplots(figsize=(7.2, 8.4), dpi=200)
ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.axis("off")

nodes = [
    ("1", "term", 36, 93, 42, 6, "Начало\ncalculate_day_billing"),
    ("2", "io",   36, 81, 46, 7, "Ввод: durations, rule_version"),
    ("3", "cond", 36, 67, 46, 11, "Список пуст или\nесть mins < 0?"),
    ("4", "proc", 78, 67, 26, 8, "Формирование отказа"),
    ("5", "cond", 36, 50, 42, 10, "rule_version == 'V1'?"),
    ("6", "proc", 17, 35, 29, 8, "blocks = sum(ceil(m/15))"),
    ("7", "proc", 55, 35, 30, 8, "blocks = ceil(sum/15)"),
    ("8", "proc", 36, 19, 44, 7, "amount_rub = blocks * 90"),
    ("9", "term", 36, 6,  42, 6, "Конец (BillingResult)"),
]

pos = {}
for nid, kind, x, y, w, h, lbl in nodes:
    pos[nid] = (x, y, w, h)
    if kind == "term":
        ax.add_patch(FancyBboxPatch((x-w/2, y-h/2), w, h, boxstyle=f"round,pad=0,rounding_size={h/2}", fc="white", ec="black", lw=1.3))
    elif kind == "proc":
        ax.add_patch(Rectangle((x-w/2, y-h/2), w, h, fc="white", ec="black", lw=1.3))
    elif kind == "io":
        ax.add_patch(Polygon([(x-w/2+2.5, y+h/2), (x+w/2+2.5, y+h/2), (x+w/2-2.5, y-h/2), (x-w/2-2.5, y-h/2)], closed=True, fc="white", ec="black", lw=1.3))
    elif kind == "cond":
        ax.add_patch(Polygon([(x, y+h/2), (x+w/2, y), (x, y-h/2), (x-w/2, y)], closed=True, fc="white", ec="black", lw=1.3))
    ax.text(x, y, lbl, ha="center", va="center", fontsize=8.3, color="black")

for s, d, lbl in [("1","2",""), ("2","3",""), ("3","5","Нет"), ("8","9","")]:
    x1, y1, _, h1 = pos[s]; x2, y2, _, h2 = pos[d]
    ax.annotate("", xy=(x2, y2+h2/2), xytext=(x1, y1-h1/2), arrowprops=dict(arrowstyle="->", lw=1.2, color="black"))
    if lbl:
        ax.text(x1-5, (y1+y2)/2, lbl, fontsize=8, fontweight="bold")

ax.annotate("", xy=(65, 67), xytext=(59, 67), arrowprops=dict(arrowstyle="->", lw=1.2, color="black"))
ax.text(60.5, 68.5, "Да", fontsize=8, fontweight="bold")
ax.plot([91, 97, 97], [67, 67, 6], color="black", lw=1.2)
ax.annotate("", xy=(57, 6), xytext=(97, 6), arrowprops=dict(arrowstyle="->", lw=1.2, color="black"))

ax.plot([15, 17, 17], [50, 50, 39], color="black", lw=1.2)
ax.annotate("", xy=(17, 39), xytext=(17, 40), arrowprops=dict(arrowstyle="->", lw=1.2, color="black"))
ax.text(10.5, 44, "Да", fontsize=8, fontweight="bold")

ax.plot([57, 55, 55], [50, 50, 39], color="black", lw=1.2)
ax.annotate("", xy=(55, 39), xytext=(55, 40), arrowprops=dict(arrowstyle="->", lw=1.2, color="black"))
ax.text(57, 44, "Нет", fontsize=8, fontweight="bold")

ax.plot([17, 17], [31, 26.5], color="black", lw=1.2)
ax.plot([55, 55], [31, 26.5], color="black", lw=1.2)
ax.plot([17, 55], [26.5, 26.5], color="black", lw=1.2)
ax.annotate("", xy=(36, 22.5), xytext=(36, 26.5), arrowprops=dict(arrowstyle="->", lw=1.2, color="black"))

plt.tight_layout(pad=0.2)
plt.savefig(OUT / "d1_billing.png", dpi=200, facecolor="white")
plt.close(fig)
print("d1_billing.png исправлен строго по ГОСТ 19.701-90!")
