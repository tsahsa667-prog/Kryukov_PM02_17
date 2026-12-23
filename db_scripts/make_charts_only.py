from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon, Rectangle

OUT = Path("docs/flowcharts")
OUT.mkdir(parents=True, exist_ok=True)
LBL_BG = dict(facecolor="white", edgecolor="none", pad=0.6)

def draw_chart(fname, nodes, edges, bus_x=97):
    fig, ax = plt.subplots(figsize=(7.2, 8.4), dpi=200)
    ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.axis("off")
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
    for s, d, ss, sd, txt in edges:
        x1, y1, w1, h1 = pos[s]; x2, y2, w2, h2 = pos[d]
        p1 = {"B": (x1, y1-h1/2), "R": (x1+w1/2, y1), "L": (x1-w1/2, y1)}[ss]
        p2 = {"T": (x2, y2+h2/2), "L": (x2-w2/2, y2), "R": (x2+w2/2, y2)}[sd]
        if ss == "R" and sd == "R":
            ax.plot([p1[0], bus_x, bus_x], [p1[1], p1[1], p2[1]], color="black", lw=1.2)
            ax.annotate("", xy=p2, xytext=(bus_x, p2[1]), arrowprops=dict(arrowstyle="->", lw=1.2, color="black"))
        else:
            ax.annotate("", xy=p2, xytext=p1, arrowprops=dict(arrowstyle="->", lw=1.2, color="black"))
        if txt:
            if ss == "R":
                lx, ly = (p1[0] + p2[0]) / 2, p1[1] + 2.2
            else:
                lx, ly = p1[0] - 4.2, (p1[1] + p2[1]) / 2
            ax.text(lx, ly, txt, ha="center", va="center", fontsize=8, fontweight="bold", bbox=LBL_BG)
    plt.tight_layout(pad=0.2)
    plt.savefig(OUT / fname, dpi=200, facecolor="white")
    plt.close(fig)

draw_chart("d2_idempotency.png",
    [("1","term",32,93,40,6,"Начало команды API"), ("2","io",32,81,46,7,"Ввод: command_id, тело, version"),
     ("3","cond",32,66,42,11,"command_id есть в\nprocessed_commands?"), ("4","cond",76,66,30,11,"Хеш SHA-256\nтела совпал?"),
     ("5","proc",76,48,28,8,"Вернуть кэш ответа"), ("6","cond",32,48,40,11,"expected_version\n== db.version?"),
     ("7","proc",32,27,40,8,"Запись в БД, аудит и кэш"), ("8","proc",76,27,28,8,"Отказ HTTP 409"),
     ("9","term",32,9,40,6,"Конец обработки")],
    [("1","2","B","T",""), ("2","3","B","T",""), ("3","4","R","L","Да"), ("4","5","B","T","Да"),
     ("3","6","B","T","Нет"), ("6","7","B","T","Да"), ("6","8","R","L","Нет"), ("5","9","R","R",""), ("7","9","B","T",""), ("8","9","R","R","")])

draw_chart("d3_csv_import.png",
    [("1","term",33,93,42,6,"Начало import_csv_batch"), ("2","cond",33,79,44,11,"Профиль ==\nСтарший наставник?"),
     ("3","proc",78,79,28,8,"Отказ HTTP 403"), ("4","io",33,63,46,7,"Чтение строк CSV (UTF-8, ';')"),
     ("5","cond",33,47,46,12,"Формат и слоты\nвалидны (без наложений)?"), ("6","proc",78,47,28,9,"Отказ 400/409:\nROLLBACK пакета"),
     ("7","proc",33,28,46,9,"Запись новых строк\n(пропуск дублей ref) и аудит"), ("8","term",33,10,44,6,"Конец (inserted, skipped)")],
    [("1","2","B","T",""), ("2","3","R","L","Нет"), ("2","4","B","T","Да"), ("4","5","B","T",""),
     ("5","6","R","L","Нет"), ("5","7","B","T","Да"), ("3","8","R","R",""), ("6","8","R","R",""), ("7","8","B","T","")])

draw_chart("d4_split.png",
    [("1","term",33,93,42,6,"Начало split_session"), ("2","cond",33,78,46,12,"День открыт и\nstart < split < end?"),
     ("3","proc",78,78,28,8,"Отказ HTTP 400/409"), ("4","proc",33,60,46,8,"Расчёт длительностей\nи сравнение сумм V1 и V2"),
     ("5","cond",33,44,40,10,"preview_only == True?"), ("6","io",78,44,28,8,"Вывод сравнения\nV1 и V2 без записи"),
     ("7","proc",33,26,46,9,"Обновление 1-й части и\nINSERT 2-й части"), ("8","term",33,10,42,6,"Конец split_session")],
    [("1","2","B","T",""), ("2","3","R","L","Нет"), ("2","4","B","T","Да"), ("4","5","B","T",""),
     ("5","6","R","L","Да"), ("5","7","B","T","Нет"), ("3","8","R","R",""), ("6","8","R","R",""), ("7","8","B","T","")])

draw_chart("d5_adjust.png",
    [("1","term",33,93,44,6,"Начало adjust_closed_session"), ("2","cond",33,78,46,12,"Старший наставник и\nсеанс в закрытом счёте?"),
     ("3","proc",78,78,28,8,"Отказ HTTP 400/403"), ("4","cond",33,59,46,12,"Новый конец не\nпересекает соседей?"),
     ("5","proc",78,59,28,8,"Отказ HTTP 409"), ("6","proc",33,40,46,9,"Пересчёт всего счёта по\nверсии правила (V1 или V2)"),
     ("7","proc",33,24,46,8,"Запись дельты в adjustments"), ("8","term",33,9,42,6,"Конец adjust_closed_session")],
    [("1","2","B","T",""), ("2","3","R","L","Нет"), ("2","4","B","T","Да"), ("4","5","R","L","Нет"),
     ("4","6","B","T","Да"), ("6","7","B","T",""), ("3","8","R","R",""), ("5","8","R","R",""), ("7","8","B","T","")])

print("Все подписи Да/Нет выровнены чисто над стрелками!")
