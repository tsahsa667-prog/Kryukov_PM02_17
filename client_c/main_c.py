import tkinter as tk
from tkinter import ttk, messagebox
import uuid
import requests

API_URL = "http://127.0.0.1:8000"

class ClientCApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Проект C — Расчёт нагрузки (Методист V2)")
        self.geometry("760x580")
        self.items_map = {}

        frm = ttk.Frame(self, padding=10)
        frm.pack(fill=tk.BOTH, expand=True)

        top = ttk.Frame(frm)
        top.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(top, text="Табель и дела (C1 / C2)", font=("Segoe UI", 11, "bold")).pack(side=tk.LEFT)

        ttk.Label(top, text="Код дела:").pack(side=tk.LEFT, padx=(16, 4))
        self.search_entry = ttk.Entry(top, width=14)
        self.search_entry.insert(0, "CASE-102")
        self.search_entry.pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Найти по коду", command=self.find_by_code).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Обновить список", command=self.load_cases).pack(side=tk.RIGHT)

        cols = ("case_id", "client", "mentor", "date", "slot", "mins", "status", "version")
        self.tree = ttk.Treeview(frm, columns=cols, show="headings", height=8)
        for col, title, w in [
            ("case_id", "Код дела", 85),
            ("client", "Клиент", 65),
            ("mentor", "Наставник", 75),
            ("date", "Дата", 90),
            ("slot", "Интервал", 95),
            ("mins", "Минут", 60),
            ("status", "Статус", 105),
            ("version", "Версия", 55),
        ]:
            self.tree.heading(col, text=title)
            self.tree.column(col, width=w, anchor="center")
        self.tree.pack(fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        dec_box = ttk.LabelFrame(frm, text="Решение методиста C (Ф-15 / Ф-17)", padding=8)
        dec_box.pack(fill=tk.X, pady=6)

        row1 = ttk.Frame(dec_box)
        row1.pack(fill=tk.X, pady=2)
        ttk.Label(row1, text="Подтверждённые минуты:").pack(side=tk.LEFT)
        self.mins_entry = ttk.Entry(row1, width=10)
        self.mins_entry.insert(0, "10")
        self.mins_entry.pack(side=tk.LEFT, padx=(6, 16))

        ttk.Label(row1, text="Публичный ответ (для B и A):").pack(side=tk.LEFT)
        self.pub_entry = ttk.Entry(row1, width=36)
        self.pub_entry.insert(0, "Нагрузка подтверждена методистом")
        self.pub_entry.pack(side=tk.LEFT, padx=6)

        row2 = ttk.Frame(dec_box)
        row2.pack(fill=tk.X, pady=2)
        ttk.Label(row2, text="Внутренняя заметка (только C и B):").pack(side=tk.LEFT)
        self.int_entry = ttk.Entry(row2, width=44)
        self.int_entry.insert(0, "Сверено с ведомостью без замечаний")
        self.int_entry.pack(side=tk.LEFT, padx=6)

        ttk.Button(dec_box, text="Подтвердить поправку табеля (Отправить в B)", command=self.send_decision).pack(anchor="w", pady=(4, 0))

        rep_box = ttk.LabelFrame(frm, text="Сводка нагрузки и сохранение отбора по коду для B (Ф-09 / C4)", padding=8)
        rep_box.pack(fill=tk.X, pady=4)
        r_rep = ttk.Frame(rep_box)
        r_rep.pack(fill=tk.X)
        ttk.Label(r_rep, text="Код отбора:").pack(side=tk.LEFT)
        self.rep_code = ttk.Entry(r_rep, width=10)
        self.rep_code.insert(0, "REP-01")
        self.rep_code.pack(side=tk.LEFT, padx=4)
        ttk.Label(r_rep, text="Наставник (пусто=все):").pack(side=tk.LEFT)
        self.rep_mentor = ttk.Entry(r_rep, width=8)
        self.rep_mentor.insert(0, "M1")
        self.rep_mentor.pack(side=tk.LEFT, padx=4)
        ttk.Label(r_rep, text="Дата с:").pack(side=tk.LEFT)
        self.rep_from = ttk.Entry(r_rep, width=11)
        self.rep_from.insert(0, "2027-02-01")
        self.rep_from.pack(side=tk.LEFT, padx=4)
        ttk.Label(r_rep, text="по:").pack(side=tk.LEFT)
        self.rep_to = ttk.Entry(r_rep, width=11)
        self.rep_to.insert(0, "2027-02-28")
        self.rep_to.pack(side=tk.LEFT, padx=4)
        ttk.Button(r_rep, text="Сохранить отбор", command=self.save_snapshot).pack(side=tk.LEFT, padx=6)

        self.status_var = tk.StringVar(value="Выберите дело в таблице или сохраните отбор для отчёта")
        ttk.Label(frm, textvariable=self.status_var).pack(anchor="w", pady=(4, 0))
        self.load_cases()

    def load_cases(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.items_map.clear()
        try:
            r = requests.get(f"{API_URL}/cases", timeout=3)
            items = r.json()
            for row in items:
                self.items_map[row["case_id"]] = row
                self.tree.insert("", tk.END, iid=row["case_id"], values=(
                    row["case_id"], row["client_code"], row["mentor_code"],
                    row["target_date"], row["primary_slot"], row["minutes"], row["status"], row["version"]
                ))
            self.status_var.set(f"Загружено дел: {len(items)}")
        except Exception as exc:
            self.status_var.set(f"Ошибка связи с API: {exc}")

    def find_by_code(self):
        code = self.search_entry.get().strip().upper()
        self.load_cases()
        if code in self.items_map:
            self.tree.selection_set(code)
            self.tree.focus(code)
            self.tree.see(code)
            row = self.items_map[code]
            self.status_var.set(f"Найдено дело {code}: статус {row['status']}, версия {row['version']}")
        else:
            messagebox.showwarning("Поиск", f"Дело {code} не найдено")

    def on_select(self, _event):
        sel = self.tree.selection()
        if sel:
            row = self.items_map[sel[0]]
            self.mins_entry.delete(0, tk.END)
            self.mins_entry.insert(0, str(row["minutes"]))

    def send_decision(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Внимание", "Выберите дело в таблице")
            return
        row = self.items_map[sel[0]]
        try:
            mins = int(self.mins_entry.get().strip())
        except ValueError:
            messagebox.showerror("Ошибка формата", "Минуты должны быть целым числом")
            return
        r = requests.post(
            f"{API_URL}/c-decisions",
            json={
                "command_id": f"CMD-C-{uuid.uuid4().hex[:6].upper()}",
                "actor_profile": "Методист",
                "case_id": row["case_id"],
                "expected_version": row["version"],
                "confirmed_minutes": mins,
                "public_note": self.pub_entry.get().strip(),
                "internal_note": self.int_entry.get().strip(),
            },
            timeout=3,
        )
        if r.status_code == 200:
            messagebox.showinfo("Решение C сохранено", r.json()["message"])
            self.load_cases()
        else:
            messagebox.showerror("Отказ", r.json().get("detail"))

    def save_snapshot(self):
        r = requests.post(
            f"{API_URL}/reports/snapshots",
            json={
                "command_id": f"CMD-C-{uuid.uuid4().hex[:6].upper()}",
                "actor_profile": "Методист",
                "filter_code": self.rep_code.get().strip(),
                "mentor_code": self.rep_mentor.get().strip(),
                "date_from": self.rep_from.get().strip(),
                "date_to": self.rep_to.get().strip(),
            },
            timeout=3,
        )
        if r.status_code == 200:
            messagebox.showinfo("Отбор сохранён (Ф-09)", r.json()["message"])
        else:
            messagebox.showerror("Отказ", r.json().get("detail"))

if __name__ == "__main__":
    ClientCApp().mainloop()
