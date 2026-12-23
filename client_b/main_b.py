from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import uuid
import requests

API_URL = "http://127.0.0.1:8000"

class ClientBApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Проект B — Планировщик наставника (V2)")
        self.geometry("820x740")
        self.current_case = None

        frm = ttk.Frame(self, padding=10)
        frm.pack(fill=tk.BOTH, expand=True)

        top = ttk.Frame(frm)
        top.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(top, text="Профиль B:").pack(side=tk.LEFT)
        self.role_var = tk.StringVar(value="Старший наставник")
        ttk.Combobox(
            top, textvariable=self.role_var,
            values=["Администратор расписания", "Старший наставник"],
            state="readonly", width=25
        ).pack(side=tk.LEFT, padx=(4, 14))

        ttk.Label(top, text="Код дела:").pack(side=tk.LEFT)
        self.search_entry = ttk.Entry(top, width=14)
        self.search_entry.insert(0, "CASE-101")
        self.search_entry.pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Найти", command=self.find_case).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Диагностика API", command=self.check_health).pack(side=tk.RIGHT)

        self.result_text = tk.Text(frm, height=11, width=94)
        self.result_text.pack(fill=tk.BOTH, expand=True, pady=4)

        act1 = ttk.LabelFrame(frm, text="1. Разбор заявки, возврат в A и обмен с C", padding=6)
        act1.pack(fill=tk.X, pady=3)
        r1a = ttk.Frame(act1)
        r1a.pack(fill=tk.X, pady=2)
        ttk.Button(r1a, text="Принять заявку (осн. слот)", command=self.schedule_case).pack(side=tk.LEFT, padx=4)
        ttk.Button(r1a, text="Передать дело в C", command=self.send_to_c).pack(side=tk.LEFT, padx=4)
        ttk.Button(r1a, text="Подтвердить итог (финал в A)", command=self.confirm_final).pack(side=tk.LEFT, padx=4)

        r1b = ttk.Frame(act1)
        r1b.pack(fill=tk.X, pady=(3, 0))
        ttk.Label(r1b, text="Причина возврата в A:").pack(side=tk.LEFT, padx=4)
        self.return_reason_entry = ttk.Entry(r1b, width=42)
        self.return_reason_entry.insert(0, "Уточните время окончания (+2 мин)")
        self.return_reason_entry.pack(side=tk.LEFT, padx=4)
        ttk.Button(r1b, text="Вернуть в A на правку", command=self.return_to_a).pack(side=tk.LEFT, padx=4)

        act2 = ttk.LabelFrame(frm, text="2. Перенос (Ф-02), Корректировка закрытого (Ф-06) и Разделение (Ф-07)", padding=6)
        act2.pack(fill=tk.X, pady=3)
        r2a = ttk.Frame(act2)
        r2a.pack(fill=tk.X, pady=2)
        ttk.Label(r2a, text="Перенос -> Наст.:").pack(side=tk.LEFT)
        self.tr_mentor = ttk.Entry(r2a, width=6)
        self.tr_mentor.insert(0, "M2")
        self.tr_mentor.pack(side=tk.LEFT, padx=3)
        ttk.Label(r2a, text="С:").pack(side=tk.LEFT)
        self.tr_from = ttk.Entry(r2a, width=7)
        self.tr_from.insert(0, "11:00")
        self.tr_from.pack(side=tk.LEFT, padx=3)
        ttk.Label(r2a, text="До:").pack(side=tk.LEFT)
        self.tr_to = ttk.Entry(r2a, width=7)
        self.tr_to.insert(0, "11:08")
        self.tr_to.pack(side=tk.LEFT, padx=3)
        ttk.Button(r2a, text="Перенести", command=self.transfer_session).pack(side=tk.LEFT, padx=6)

        ttk.Label(r2a, text="| Разделить в:").pack(side=tk.LEFT, padx=4)
        self.split_entry = ttk.Entry(r2a, width=7)
        self.split_entry.insert(0, "09:05")
        self.split_entry.pack(side=tk.LEFT, padx=3)
        ttk.Button(r2a, text="Разделить сеанс (V1/V2)", command=self.split_session).pack(side=tk.LEFT, padx=4)

        r2b = ttk.Frame(act2)
        r2b.pack(fill=tk.X, pady=(4, 0))
        ttk.Label(r2b, text="Корректировка закрытого -> Новый конец:").pack(side=tk.LEFT)
        self.adj_to = ttk.Entry(r2b, width=7)
        self.adj_to.insert(0, "11:18")
        self.adj_to.pack(side=tk.LEFT, padx=4)
        ttk.Label(r2b, text="Причина:").pack(side=tk.LEFT)
        self.adj_reason = ttk.Entry(r2b, width=28)
        self.adj_reason.insert(0, "Продление разбора задачи")
        self.adj_reason.pack(side=tk.LEFT, padx=4)
        ttk.Button(r2b, text="Корректировать закрытый", command=self.adjust_session).pack(side=tk.LEFT, padx=4)

        act3 = ttk.LabelFrame(frm, text="3. Расчёт счёта (Ф-01/Ф-03) и Обмен CSV (Ф-08/Ф-09)", padding=6)
        act3.pack(fill=tk.X, pady=3)
        r3a = ttk.Frame(act3)
        r3a.pack(fill=tk.X, pady=2)
        ttk.Button(r3a, text="Предпросмотр расчёта", command=self.preview_invoice).pack(side=tk.LEFT, padx=4)
        ttk.Button(r3a, text="Закрыть счёт дня", command=self.close_invoice).pack(side=tk.LEFT, padx=4)
        ttk.Button(r3a, text="Импорт CSV-файла (Ф-08)", command=self.import_csv_file).pack(side=tk.LEFT, padx=12)

        r3b = ttk.Frame(act3)
        r3b.pack(fill=tk.X, pady=(4, 0))
        ttk.Label(r3b, text="Код отбора из C (Ф-09):").pack(side=tk.LEFT, padx=4)
        self.filter_entry = ttk.Entry(r3b, width=14)
        self.filter_entry.insert(0, "REP-01")
        self.filter_entry.pack(side=tk.LEFT, padx=4)
        ttk.Button(r3b, text="Выгрузить report.csv", command=self.export_report_csv).pack(side=tk.LEFT, padx=4)

        self.diag_var = tk.StringVar(value="Диагностика API: проверка...")
        ttk.Label(frm, textvariable=self.diag_var, relief=tk.SUNKEN, padding=6).pack(fill=tk.X, pady=(6, 0))
        self.check_health()

    def new_cmd(self) -> str:
        return f"CMD-B-{uuid.uuid4().hex[:6].upper()}"

    def check_health(self):
        try:
            r = requests.get(f"{API_URL}/health", timeout=2)
            d = r.json()
            self.diag_var.set(
                f"API: {d['status']} | Схема: {d['schema_version']} | Посл. команда: {d['last_command_id']} | Отказ: {d['last_error']}"
            )
        except Exception:
            self.diag_var.set("API: OFFLINE (сервис недоступен)")

    def find_case(self):
        code = self.search_entry.get().strip()
        self.result_text.delete("1.0", tk.END)
        try:
            r = requests.get(f"{API_URL}/cases/{code}", params={"viewer": "B"}, timeout=3)
            if r.status_code == 200:
                d = r.json()
                self.current_case = d
                lines = [
                    f"Дело: {d['case_id']} | Версия: {d['version']} | Статус: {d['status']}",
                    f"Слушатель: {d['client_code']} | Наставник: {d['mentor_code']} | Дата: {d['target_date']}",
                    f"Заявка осн.: {d['primary_slot']} | Запасной: {d['backup_slot']}",
                ]
                if d.get("b_comment"):
                    lines.append(f"Комментарий возврата B: {d['b_comment']}")
                if d.get("session"):
                    s = d["session"]
                    lines.append(
                        f"Сеанс: {s['ref_code']} (id={s['session_id']}, v.{s['version']}) | "
                        f"Наст.: {s['mentor_code']} | Время: {s['slot']} ({s['minutes']} мин) | Статус: {s['status']}"
                    )
                if d.get("c_decision_public"):
                    lines.append(f"Решение C (публичное): {d['c_decision_public']}")
                if d.get("c_decision_internal"):
                    lines.append(f"Заметка C (внутренняя): {d['c_decision_internal']}")
                lines.append("--- История событий ---")
                for ev in d["events"]:
                    lines.append(f"#{ev['event_id']} [{ev['occurred_at']}] {ev['actor_profile']}: {ev['action']} ({ev['old_state']} -> {ev['new_state']})")
                self.result_text.insert("1.0", "\n".join(lines))
            else:
                self.current_case = None
                self.result_text.insert("1.0", f"Ошибка: {r.json().get('detail')}")
            self.check_health()
        except Exception as exc:
            self.result_text.insert("1.0", f"Ошибка соединения: {exc}")
    def schedule_case(self):
        if not self.current_case:
            messagebox.showwarning("Внимание", "Сначала найдите дело")
            return
        cid = self.current_case["case_id"]
        r = requests.post(
            f"{API_URL}/cases/{cid}/schedule",
            json={"command_id": self.new_cmd(), "actor_profile": self.role_var.get(), "expected_version": self.current_case["version"]},
            timeout=3,
        )
        messagebox.showinfo("Результат", r.json().get("message") or r.json().get("detail"))
        self.find_case()

    def return_to_a(self):
        if not self.current_case:
            return
        cid = self.current_case["case_id"]
        r = requests.post(
            f"{API_URL}/cases/{cid}/return",
            json={"command_id": self.new_cmd(), "actor_profile": self.role_var.get(), "expected_version": self.current_case["version"], "reason": self.return_reason_entry.get().strip()},
            timeout=3,
        )
        messagebox.showinfo("Результат", r.json().get("message") or r.json().get("detail"))
        self.find_case()

    def transfer_session(self):
        if not self.current_case or not self.current_case.get("session"):
            messagebox.showwarning("Внимание", "У дела нет сеанса")
            return
        sess = self.current_case["session"]
        r = requests.post(
            f"{API_URL}/sessions/{sess['session_id']}/transfer",
            json={
                "command_id": self.new_cmd(), "actor_profile": self.role_var.get(), "expected_version": sess["version"],
                "new_mentor_code": self.tr_mentor.get().strip(), "new_from": self.tr_from.get().strip(), "new_to": self.tr_to.get().strip(),
            },
            timeout=3,
        )
        messagebox.showinfo("Перенос", r.json().get("message") or r.json().get("detail"))
        self.find_case()

    def adjust_session(self):
        if not self.current_case or not self.current_case.get("session"):
            messagebox.showwarning("Внимание", "У дела нет сеанса")
            return
        sess = self.current_case["session"]
        r = requests.post(
            f"{API_URL}/sessions/{sess['session_id']}/adjust",
            json={
                "command_id": self.new_cmd(), "actor_profile": self.role_var.get(), "expected_version": sess["version"],
                "new_to": self.adj_to.get().strip(), "reason": self.adj_reason.get().strip(),
            },
            timeout=3,
        )
        if r.status_code == 200:
            messagebox.showinfo("Корректировка (Ф-06)", r.json()["message"])
            self.find_case()
        else:
            messagebox.showerror("Отказ корректировки", r.json().get("detail"))

    def split_session(self):
        if not self.current_case or not self.current_case.get("session"):
            messagebox.showwarning("Внимание", "У дела нет сеанса")
            return
        sess = self.current_case["session"]
        prev = requests.post(
            f"{API_URL}/sessions/{sess['session_id']}/split",
            json={"command_id": self.new_cmd(), "actor_profile": self.role_var.get(), "expected_version": sess["version"], "split_at": self.split_entry.get().strip(), "preview_only": True},
            timeout=3,
        )
        if prev.status_code != 200:
            messagebox.showerror("Отказ разделения", prev.json().get("detail"))
            return
        d = prev.json()
        ok = messagebox.askyesno(
            "Подтверждение разделения сеанса (Ф-07)",
            f"Часть 1: {d['part1_slot']} ({d['part1_minutes']} мин)\n"
            f"Часть 2: {d['part2_slot']} ({d['part2_minutes']} мин)\n\n"
            f"По правилу V1 (по раздельности): {d['v1_blocks']} бл. = {d['v1_amount_rub']} руб.\n"
            f"По правилу V2 (сумма за день): {d['v2_blocks']} бл. = {d['v2_amount_rub']} руб.\n\n"
            f"Выполнить разделение?",
        )
        if not ok:
            return
        r = requests.post(
            f"{API_URL}/sessions/{sess['session_id']}/split",
            json={"command_id": self.new_cmd(), "actor_profile": self.role_var.get(), "expected_version": sess["version"], "split_at": self.split_entry.get().strip(), "preview_only": False},
            timeout=3,
        )
        if r.status_code == 200:
            messagebox.showinfo("Разделение выполнено", r.json()["message"])
            self.find_case()
        else:
            messagebox.showerror("Отказ", r.json().get("detail"))

    def preview_invoice(self):
        if not self.current_case:
            return
        r = requests.post(
            f"{API_URL}/invoices/preview",
            json={"command_id": self.new_cmd(), "actor_profile": self.role_var.get(), "client_code": self.current_case["client_code"], "mentor_code": self.current_case["mentor_code"], "invoice_date": self.current_case["target_date"]},
            timeout=3,
        )
        if r.status_code == 200:
            d = r.json()
            messagebox.showinfo("Предпросмотр счёта", f"Правило: {d['rule_version']}\nМинут: {d['total_minutes']}\nБлоков: {d['blocks']}\nСумма: {d['amount_rub']} руб.")
        else:
            messagebox.showerror("Отказ", r.json().get("detail"))

    def close_invoice(self):
        if not self.current_case:
            return
        r = requests.post(
            f"{API_URL}/invoices/close",
            json={"command_id": self.new_cmd(), "actor_profile": self.role_var.get(), "client_code": self.current_case["client_code"], "mentor_code": self.current_case["mentor_code"], "invoice_date": self.current_case["target_date"]},
            timeout=3,
        )
        messagebox.showinfo("Закрытие дня", r.json().get("message") or r.json().get("detail"))
        self.find_case()

    def send_to_c(self):
        if not self.current_case:
            return
        cid = self.current_case["case_id"]
        r = requests.post(f"{API_URL}/cases/{cid}/send-to-c", json={"command_id": self.new_cmd(), "actor_profile": self.role_var.get(), "expected_version": self.current_case["version"]}, timeout=3)
        messagebox.showinfo("В C", r.json().get("message") or r.json().get("detail"))
        self.find_case()

    def confirm_final(self):
        if not self.current_case:
            return
        cid = self.current_case["case_id"]
        r = requests.post(f"{API_URL}/cases/{cid}/confirm", json={"command_id": self.new_cmd(), "actor_profile": self.role_var.get(), "expected_version": self.current_case["version"]}, timeout=3)
        messagebox.showinfo("Финал", r.json().get("message") or r.json().get("detail"))
        self.find_case()

    def import_csv_file(self):
        path = filedialog.askopenfilename(title="Выберите CSV-файл для импорта (Ф-08)", filetypes=[("CSV files", "*.csv")])
        if not path:
            return
        csv_text = Path(path).read_text(encoding="utf-8-sig")
        r = requests.post(
            f"{API_URL}/import/csv",
            json={"command_id": self.new_cmd(), "actor_profile": self.role_var.get(), "csv_text": csv_text},
            timeout=5,
        )
        if r.status_code == 200:
            messagebox.showinfo("Импорт CSV выполнен", r.json()["message"])
        else:
            messagebox.showerror("Отказ импорта CSV (весь пакет отклонён)", r.json().get("detail"))
        self.check_health()

    def export_report_csv(self):
        code = self.filter_entry.get().strip().upper()
        r = requests.get(f"{API_URL}/reports/export/{code}", params={"actor_profile": self.role_var.get()}, timeout=3)
        if r.status_code != 200:
            messagebox.showerror("Отказ выгрузки отчёта", r.json().get("detail"))
            return
        d = r.json()
        out_name = f"report_{code}_v{d['snapshot_version']}.csv"
        Path(out_name).write_text(d["csv_content"], encoding="utf-8")
        messagebox.showinfo(
            "Отчёт CSV сформирован (Ф-09)",
            f"Файл сохранён: {out_name}\nКод отбора: {d['filter_code']} (версия снимка {d['snapshot_version']})\n"
            f"Строк: {d['rows_count']} | Минут: {d['total_minutes']}\nИтог V2: {d['total_blocks_v2']} бл. / {d['total_amount_rub_v2']} руб.",
        )
        self.check_health()

if __name__ == "__main__":
    ClientBApp().mainloop()
