import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
import uuid
import requests

API_URL = "http://127.0.0.1:8000"
DRAFTS_PATH = Path(__file__).resolve().parent / "drafts_a.json"

class ClientAApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Проект A — Запись на консультацию (Слушатель V2)")
        self.geometry("710x620")
        self.current_cmd_id = f"CMD-A-{uuid.uuid4().hex[:6].upper()}"
        self.loaded_case = None

        frm = ttk.Frame(self, padding=12)
        frm.pack(fill=tk.BOTH, expand=True)

        search_bar = ttk.LabelFrame(frm, text="Поиск и отслеживание дела (A3 / A4)", padding=6)
        search_bar.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(search_bar, text="Код дела (caseId):").pack(side=tk.LEFT)
        self.search_entry = ttk.Entry(search_bar, width=16)
        self.search_entry.insert(0, "CASE-104")
        self.search_entry.pack(side=tk.LEFT, padx=6)
        ttk.Button(search_bar, text="Найти по коду", command=self.find_case).pack(side=tk.LEFT, padx=4)
        ttk.Button(search_bar, text="В черновики (офлайн)", command=self.add_draft).pack(side=tk.RIGHT, padx=4)
        ttk.Button(search_bar, text="Отправить все черновики", command=self.send_all_drafts).pack(side=tk.RIGHT, padx=4)

        form_box = ttk.LabelFrame(frm, text="Параметры заявки / Новая редакция (A2)", padding=8)
        form_box.pack(fill=tk.X, pady=4)

        fields = [
            ("Код слушателя:", "C1"),
            ("Код наставника:", "M1"),
            ("Дата (ГГГГ-ММ-ДД):", "2027-02-26"),
            ("Основное начало (ЧЧ:ММ):", "09:00"),
            ("Основной конец (ЧЧ:ММ):", "09:10"),
            ("Запасное начало (ЧЧ:ММ):", "10:00"),
            ("Запасной конец (ЧЧ:ММ):", "10:10"),
        ]
        self.entries = {}
        keys = ["client_code", "mentor_code", "target_date", "primary_from", "primary_to", "backup_from", "backup_to"]
        for idx, ((label_text, default_val), key) in enumerate(zip(fields, keys)):
            ttk.Label(form_box, text=label_text).grid(row=idx, column=0, sticky="w", pady=2)
            ent = ttk.Entry(form_box, width=22)
            ent.insert(0, default_val)
            ent.grid(row=idx, column=1, sticky="w", pady=2, padx=8)
            self.entries[key] = ent

        btn_frame = ttk.Frame(frm)
        btn_frame.pack(fill=tk.X, pady=8)
        ttk.Button(btn_frame, text="Отправить новую заявку в B", command=self.send_new_case).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btn_frame, text="Отправить исправление (новая редакция)", command=self.send_revision).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btn_frame, text="Новый commandId", command=self.new_cmd).pack(side=tk.LEFT)

        self.info_text = tk.Text(frm, height=11, width=82)
        self.info_text.pack(fill=tk.BOTH, expand=True, pady=4)

        self.status_var = tk.StringVar(value=f"Готово. commandId: {self.current_cmd_id}")
        ttk.Label(frm, textvariable=self.status_var, foreground="blue", wraplength=670).pack(anchor="w")

        self.refresh_drafts_hint()

    def _read_drafts(self) -> list:
        if not DRAFTS_PATH.exists():
            return []
        return json.loads(DRAFTS_PATH.read_text(encoding="utf-8"))

    def _write_drafts(self, items: list) -> None:
        DRAFTS_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

    def refresh_drafts_hint(self):
        drafts = self._read_drafts()
        if drafts:
            self.status_var.set(f"В локальном хранилище (drafts_a.json) ожидают отправки черновики: {len(drafts)} шт.")

    def add_draft(self):
        drafts = self._read_drafts()
        item = {key: ent.get().strip() for key, ent in self.entries.items()}
        item["command_id"] = f"CMD-A-DRAFT-{uuid.uuid4().hex[:6].upper()}"
        item["author"] = f"Слушатель ({item['client_code']})"
        drafts.append(item)
        self._write_drafts(drafts)
        self.status_var.set(f"Черновик сохранен локально ({item['command_id']}). Всего в очереди: {len(drafts)}")

    def send_all_drafts(self):
        drafts = self._read_drafts()
        if not drafts:
            messagebox.showinfo("Черновики", "Локальная очередь черновиков пуста")
            return
        remaining = []
        results = []
        for item in drafts:
            try:
                r = requests.post(f"{API_URL}/cases", json=item, timeout=3)
                if r.status_code == 200:
                    d = r.json()
                    results.append(f"{item['command_id']} -> {d['case_id']} (OK)")
                else:
                    results.append(f"{item['command_id']} -> Отказ: {r.json().get('detail')}")
                    remaining.append(item)
            except Exception:
                messagebox.showwarning("Нет связи", "Сервер API всё ещё недоступен. Черновики сохранены локально.")
                return
        self._write_drafts(remaining)
        messagebox.showinfo("Доставка черновиков (П-08)", "\n".join(results))
        self.refresh_drafts_hint()

    def new_cmd(self):
        self.current_cmd_id = f"CMD-A-{uuid.uuid4().hex[:6].upper()}"
        self.status_var.set(f"Создан новый commandId: {self.current_cmd_id}")

    def send_new_case(self):
        payload = {key: ent.get().strip() for key, ent in self.entries.items()}
        payload["command_id"] = self.current_cmd_id
        payload["author"] = f"Слушатель ({payload['client_code']})"
        try:
            r = requests.post(f"{API_URL}/cases", json=payload, timeout=3)
            if r.status_code == 200:
                data = r.json()
                self.search_entry.delete(0, tk.END)
                self.search_entry.insert(0, data["case_id"])
                self.status_var.set(f"УСПЕХ: {data['message']} | Код: {data['case_id']} | Версия: {data['version']}")
                self.find_case()
            else:
                self.status_var.set(f"ОТКАЗ ({r.status_code}): {r.json().get('detail')}")
        except Exception:
            self.add_draft()
            messagebox.showwarning("Сервер недоступен (П-08)", "Нет связи с API. Заявка сохранена в локальный черновик (drafts_a.json) без ложного сообщения об успехе.")

    def send_revision(self):
        if not self.loaded_case:
            messagebox.showwarning("Внимание", "Сначала найдите возвращённое дело по коду")
            return
        cid = self.loaded_case["case_id"]
        payload = {key: ent.get().strip() for key, ent in self.entries.items() if key != "client_code"}
        payload["command_id"] = f"CMD-A-{uuid.uuid4().hex[:6].upper()}"
        payload["author"] = f"Слушатель ({self.loaded_case['client_code']})"
        payload["expected_version"] = self.loaded_case["version"]
        try:
            r = requests.put(f"{API_URL}/cases/{cid}/revise", json=payload, timeout=3)
            if r.status_code == 200:
                data = r.json()
                self.status_var.set(f"УСПЕХ: {data['message']}")
                self.find_case()
            else:
                messagebox.showerror("Отказ исправления", r.json().get("detail"))
        except Exception:
            messagebox.showwarning("Сервер недоступен", "Нет связи с API.")

    def find_case(self):
        code = self.search_entry.get().strip()
        self.info_text.delete("1.0", tk.END)
        try:
            r = requests.get(f"{API_URL}/cases/{code}", params={"viewer": "A"}, timeout=3)
            if r.status_code == 200:
                d = r.json()
                self.loaded_case = d
                p_from, p_to = d["primary_slot"].split("-")
                self.entries["mentor_code"].delete(0, tk.END)
                self.entries["mentor_code"].insert(0, d["mentor_code"])
                self.entries["target_date"].delete(0, tk.END)
                self.entries["target_date"].insert(0, d["target_date"])
                self.entries["primary_from"].delete(0, tk.END)
                self.entries["primary_from"].insert(0, p_from)
                self.entries["primary_to"].delete(0, tk.END)
                self.entries["primary_to"].insert(0, p_to)

                lines = [
                    f"Дело: {d['case_id']} | Версия: {d['version']} | Статус: {d['status']}",
                    f"Наставник: {d['mentor_code']} | Дата: {d['target_date']} | Осн. слот: {d['primary_slot']}",
                ]
                if d.get("b_comment"):
                    lines.append(f"[!] Замечание из B: {d['b_comment']}")
                if d.get("session"):
                    s = d["session"]
                    lines.append(f"Актуальный сеанс: {s['ref_code']} | Время: {s['slot']} | Актуальные минуты: {s['minutes']} мин")
                if d.get("c_decision_public"):
                    lines.append(f"Ответ методиста C: {d['c_decision_public']}")
                lines.append("--- История дела ---")
                for ev in d["events"]:
                    lines.append(f"#{ev['event_id']} {ev['actor_profile']}: {ev['action']} ({ev['old_state']} -> {ev['new_state']})")
                self.info_text.insert("1.0", "\n".join(lines))
            else:
                self.loaded_case = None
                self.info_text.insert("1.0", f"Не найдено: {r.json().get('detail')}")
        except Exception as exc:
            self.info_text.insert("1.0", f"Сервер недоступен: {exc}")

if __name__ == "__main__":
    ClientAApp().mainloop()
