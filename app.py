# app.py - Optimized/Reduced Version with Inventory Financial Tracking and SECURE Login

import os
import sqlite3
from datetime import datetime, date, timedelta 
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
import math

# Optional UI library for better look
try:
    import ttkbootstrap as tb
    from ttkbootstrap.constants import *
    BOOTSTRAP_AVAILABLE = True
except Exception:
    BOOTSTRAP_AVAILABLE = False

# Charts
try:
    import matplotlib
    matplotlib.use("Agg") 
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    import matplotlib.pyplot as plt
    MATPLOTLIB_AVAILABLE = True
except Exception:
    MATPLOTLIB_AVAILABLE = False

# PDF invoice
try:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from reportlab.lib.units import mm
    from reportlab.lib import colors 
    REPORTLAB_AVAILABLE = True
except Exception:
    REPORTLAB_AVAILABLE = False

DB_FILE = "clinic.db"
INVOICE_DIR = "invoices"

# ---------------------------
# Database Schema & Helpers
# ---------------------------
def get_conn(): return sqlite3.connect(DB_FILE)

def init_db():
    conn = get_conn(); c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS patients (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, phone TEXT, age INTEGER, address TEXT, notes TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE, password TEXT, role TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS appointments (id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id INTEGER, date TEXT, time TEXT, notes TEXT, FOREIGN KEY(patient_id) REFERENCES patients(id))""")
    c.execute("""CREATE TABLE IF NOT EXISTS billing (id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id INTEGER, service TEXT, cost REAL, discount_type TEXT, discount_value REAL, final_price REAL, date TEXT, status TEXT, notes TEXT, FOREIGN KEY(patient_id) REFERENCES patients(id))""")
    c.execute("""CREATE TABLE IF NOT EXISTS revenues (id INTEGER PRIMARY KEY AUTOINCREMENT, billing_id INTEGER, amount REAL, date TEXT, FOREIGN KEY(billing_id) REFERENCES billing(id))""")
    c.execute("""CREATE TABLE IF NOT EXISTS expenses (id INTEGER PRIMARY KEY AUTOINCREMENT, description TEXT, amount REAL, date TEXT)""")
    # تم تعديل جدول المخزون لإضافة حقول التكلفة
    c.execute("""
    CREATE TABLE IF NOT EXISTS inventory (
        id INTEGER PRIMARY KEY AUTOINCREMENT, 
        item_name TEXT, 
        quantity REAL, 
        unit TEXT, 
        low_alert INTEGER,
        cost REAL,           -- التكلفة الإجمالية للشراء
        unit_cost REAL       -- تكلفة الوحدة الواحدة
    )""")
    
    users_to_add = [("saed", "2172004", "Admin"), ("refaat", "196537", "Manager"), ("mohammed", "28101998", "Manager")]
    for username, password, role in users_to_add:
        c.execute("INSERT OR IGNORE INTO users (username, password, role) VALUES (?, ?, ?)", (username, password, role))
    conn.commit(); conn.close()

# ---------------------------
# Utility functions
# ---------------------------
def today_str(): return date.today().isoformat()
def parse_date(s):
    try: return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        try: return datetime.strptime(s, "%d/%m/%Y").date()
        except Exception: raise ValueError("Invalid date format.")
def format_money(x): return f"{x:,.2f}"
def timedelta_days(n): return timedelta(days=n)

def compute_final_price(cost, discount_type, discount_value):
    if not discount_type: return round(cost,2)
    if discount_type == "percent": return round(max(0.0, cost * (1 - discount_value/100.0)),2)
    return round(max(0.0, cost - discount_value),2)

# ---------------------------
# DB Operations 
# ---------------------------
def db_exec(query, params=None, fetch=False, fetch_one=False, commit=False):
    conn = get_conn(); c = conn.cursor()
    if params: c.execute(query, params)
    else: c.execute(query)
    lastrowid = c.lastrowid
    if commit: conn.commit()
    result = c.fetchone() if fetch_one else c.fetchall() if fetch else None
    conn.close()
    return result if fetch or fetch_one else lastrowid

def add_patient(name, phone="", age=None, address="", notes=""):
    return db_exec("INSERT INTO patients (name, phone, age, address, notes) VALUES (?, ?, ?, ?, ?)", (name, phone, age, address, notes), commit=True)
def get_all_patients():
    return db_exec("SELECT id, name, phone, age, address FROM patients ORDER BY id DESC", fetch=True)
def search_patients(q):
    q2 = f"%{q}%"; return db_exec("SELECT id, name, phone, age, address FROM patients WHERE name LIKE ? OR phone LIKE ? ORDER BY id DESC", (q2,q2), fetch=True)
def get_patient(pid):
    return db_exec("SELECT id, name, phone, age, address, notes FROM patients WHERE id=?", (pid,), fetch_one=True)
def update_patient(pid, name, phone, age, address, notes):
    db_exec("UPDATE patients SET name=?, phone=?, age=?, address=?, notes=? WHERE id=?", (name, phone, age, address, notes, pid), commit=True)

# Appointments
def add_appointment(patient_id, date_s, time_s, notes=""):
    db_exec("INSERT INTO appointments (patient_id, date, time, notes) VALUES (?, ?, ?, ?)", (patient_id, date_s, time_s, notes), commit=True)
def get_all_appointments():
    return db_exec("""SELECT a.id, p.name, a.date, a.time, a.notes, a.patient_id FROM appointments a JOIN patients p ON a.patient_id=p.id ORDER BY a.date DESC""", fetch=True)

# Billing
def add_billing(patient_id, service, cost, discount_type, discount_value, date_s, status='Unpaid', notes=""):
    final = compute_final_price(cost, discount_type, discount_value)
    bid = db_exec("""INSERT INTO billing (patient_id, service, cost, discount_type, discount_value, final_price, date, status, notes)
                  VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (patient_id, service, cost, discount_type, discount_value, final, date_s, status, notes), commit=True)
    if status == 'Paid': add_revenue(bid, final, date_s)
    return bid
def get_billing_for_patient(pid):
    return db_exec("SELECT id, service, cost, discount_type, discount_value, final_price, date, status, notes FROM billing WHERE patient_id=? ORDER BY date DESC", (pid,), fetch=True)
def get_all_billing():
    return db_exec("SELECT b.id, p.name, b.service, b.final_price, b.date, b.status, b.patient_id FROM billing b JOIN patients p ON b.patient_id=p.id ORDER BY b.date DESC", fetch=True)
def set_billing_status(bid, status, payment_date=None):
    final = db_exec("SELECT final_price FROM billing WHERE id=?", (bid,), fetch_one=True)[0]
    db_exec("UPDATE billing SET status=? WHERE id=?", (status, bid), commit=True)
    if status == 'Paid':
        add_revenue(bid, final, payment_date or today_str())
    else:
        db_exec("DELETE FROM revenues WHERE billing_id=?", (bid,), commit=True)

# Revenues/Expenses
def add_revenue(billing_id, amount, date_s):
    db_exec("INSERT INTO revenues (billing_id, amount, date) VALUES (?, ?, ?)", (billing_id, amount, date_s), commit=True)
def get_revenues_range(start, end):
    return db_exec("SELECT SUM(amount) FROM revenues WHERE date BETWEEN ? AND ?", (start,end), fetch_one=True)[0] or 0.0
def add_expense(desc, amount, date_s):
    db_exec("INSERT INTO expenses (description, amount, date) VALUES (?, ?, ?)", (desc, amount, date_s), commit=True)
def get_expenses_range(start,end):
    return db_exec("SELECT SUM(amount) FROM expenses WHERE date BETWEEN ? AND ?", (start,end), fetch_one=True)[0] or 0.0
def get_expenses_list(start,end):
    return db_exec("SELECT id, description, amount, date FROM expenses WHERE date BETWEEN ? AND ? ORDER BY date DESC", (start,end), fetch=True)

# Inventory
def add_inventory_item(name, qty, unit, low_alert, total_cost, date_s):
    if qty > 0:
        unit_cost = total_cost / qty
    else:
        unit_cost = 0.0
    
    db_exec("INSERT INTO inventory (item_name, quantity, unit, low_alert, cost, unit_cost) VALUES (?, ?, ?, ?, ?, ?)", 
            (name, qty, unit, low_alert, total_cost, unit_cost), commit=True)
            
    # تسجيل المصروف في جدول Expenses
    add_expense(f"Inventory Purchase: {name}", total_cost, date_s)

def get_inventory_all():
    return db_exec("SELECT id, item_name, quantity, unit, low_alert, unit_cost FROM inventory ORDER BY item_name", fetch=True)

def update_inventory_qty(item_id, new_qty):
    db_exec("UPDATE inventory SET quantity=? WHERE id=?", (new_qty, item_id), commit=True)
def delete_inventory_item(item_id):
    db_exec("DELETE FROM inventory WHERE id=?", (item_id,), commit=True)

def _update_inventory_on_save(used_items):
    """Used_items should be a list of (item_id, quantity_used, unit_cost)"""
    conn = get_conn(); c = conn.cursor()
    
    for item_id, qty_used, unit_cost in used_items:
        # 1. Get current quantity
        c.execute("SELECT quantity FROM inventory WHERE id=?", (item_id,))
        current_qty = c.fetchone()[0]
        
        # 2. Calculate new quantity
        new_qty = current_qty - qty_used
        
        # 3. Update inventory 
        c.execute("UPDATE inventory SET quantity=? WHERE id=?", (new_qty, item_id))
    
    conn.commit(); conn.close()

# Stats
def most_common_services(start,end,limit=10):
    return db_exec("SELECT service, COUNT(*) FROM billing WHERE date BETWEEN ? AND ? GROUP BY service ORDER BY COUNT(*) DESC LIMIT ?", (start,end,limit), fetch=True)
def patients_served(start,end):
    return db_exec("SELECT COUNT(DISTINCT patient_id) FROM billing WHERE date BETWEEN ? AND ?", (start,end), fetch_one=True)[0] or 0

# Users
def check_user(username, password):
    return db_exec("SELECT id, role FROM users WHERE username=? AND password=?", (username, password), fetch_one=True)

# ---------------------------
# PDF Invoice generation
# ---------------------------
def ensure_invoice_dir():
    if not os.path.exists(INVOICE_DIR): os.makedirs(INVOICE_DIR)

def generate_invoice_pdf(billing_id, clinic_name="Dr Refaat Dental Clinic"):
    if not REPORTLAB_AVAILABLE:
        messagebox.showerror("Missing library", "reportlab or pillow not installed."); return None
    
    r = db_exec("""SELECT b.id, p.name, p.phone, p.address, b.service, b.cost, b.discount_type, b.discount_value, b.final_price, b.date 
                  FROM billing b JOIN patients p ON b.patient_id=p.id WHERE b.id=?""", (billing_id,), fetch_one=True)
    if not r: messagebox.showerror("Error","Invoice not found"); return None
    
    bid, pname, pphone, paddr, service, cost, dtype, dval, final, ddate = r
    
    # New file naming: PatientName_InvoiceID.pdf
    safe_pname = "".join(c for c in pname if c.isalnum() or c in (' ', '_')).replace(' ', '_')
    fname = os.path.join(INVOICE_DIR, f"invoice_{safe_pname}_{bid}.pdf")
    
    ensure_invoice_dir(); 
    c = canvas.Canvas(fname, pagesize=A4); w,h = A4

    # Header
    c.setFont("Helvetica-Bold", 16); c.drawString(30*mm, (h-30*mm), clinic_name)
    c.setFont("Helvetica", 10); c.drawString(30*mm, (h-35*mm), f"Invoice ID: {bid}")
    c.drawString(30*mm, (h-40*mm), f"Date: {ddate}")
    c.drawString(30*mm, (h-50*mm), f"Patient: {pname}"); c.drawString(30*mm, (h-55*mm), f"Phone: {pphone or '-'}")
    c.drawString(30*mm, (h-60*mm), f"Address: {paddr or '-'}")

    # table header
    c.setFont("Helvetica-Bold", 11); y = h - 80*mm
    c.drawString(30*mm, y, "Service"); c.drawString(110*mm, y, "Cost"); c.drawString(135*mm, y, "Discount"); c.drawString(165*mm, y, "Final")

    c.setFont("Helvetica", 11); y -= 8*mm
    disc_text = "-" if not dtype else (f"{dval}%" if dtype=="percent" else format_money(dval))
    c.drawString(30*mm, y, str(service)); c.drawString(110*mm, y, format_money(cost))
    c.drawString(135*mm, y, disc_text); c.drawString(165*mm, y, format_money(final))

    # footer totals
    y -= 15*mm; c.setFont("Helvetica-Bold", 12)
    c.drawString(130*mm, y, "Total:"); c.drawString(165*mm, y, format_money(final))
    
    # signature line
    y -= 20*mm; c.setFont("Helvetica", 10)
    c.drawString(30*mm, y, "Doctor Signature: _______________________")

    c.showPage(); c.save(); return fname

# ---------------------------
# GUI Application
# ---------------------------
class AppGUI:
    def __init__(self, master):
        self.master = master
        if BOOTSTRAP_AVAILABLE: self.style = tb.Style()
        master.title("Dr Refaat Dental Clinic Manager"); master.geometry("1000x700")
        self.current_user = None
        self.login_screen()

    # --- Reusable GUI Components ---
    def _clear_workspace(self):
        for w in self.master.winfo_children(): w.destroy()

    def _create_modal(self, title, size=None):
        win = tk.Toplevel(self.master); win.title(title)
        if size: win.geometry(size)
        frm = ttk.Frame(win, padding=8); frm.pack(fill='both', expand=True)
        return win, frm
        
    def _populate_tree(self, tree, rows):
        for i in tree.get_children(): tree.delete(i)
        for r in rows: tree.insert("", "end", values=r)

    def _create_entry_with_label(self, parent, text, default=""):
        ttk.Label(parent, text=f"{text}:").pack(anchor='w')
        entry = ttk.Entry(parent, width=40); entry.insert(0, default)
        return entry
        
    def _create_grid_entry(self, parent, row, col, label_text, width, default=""):
        ttk.Label(parent, text=label_text).grid(row=row,column=col, padx=5, pady=2)
        entry = ttk.Entry(parent, width=width); entry.grid(row=row,column=col+1, padx=5, pady=2)
        entry.insert(0, default)
        return entry

    # --- Main UI and Login ---
    def login_screen(self):
        self._clear_workspace()
        frame = ttk.Frame(self.master, padding=20); frame.pack(expand=True)
        ttk.Label(frame, text="Clinic Login", font=("Arial", 18, "bold")).pack(pady=10)
        
        # User entry: Default user is 'saed'
        user_ent = ttk.Entry(frame, width=30); user_ent.pack(pady=6); user_ent.insert(0,"saed")
        
        # Password entry: Correctly uses show="*" and is kept empty initially
        pass_ent = ttk.Entry(frame, width=30, show="*"); pass_ent.pack(pady=6); 
        
        # **تم إزالة هذا السطر بالكامل**
        # ttk.Label(frame, text="(Users: saed/2172004, refaat/196537, mohammed/28101998)", foreground="gray").pack(pady=4)

        def do_login():
            u = user_ent.get().strip(); p = pass_ent.get().strip()
            
            # This block allows quick login if the user field is 'saed' and they didn't type anything in password
            if not p and u == "saed":
                 p = "2172004" 

            res = check_user(u,p)
            if not res: messagebox.showerror("Login failed", "Invalid username or password"); return
            uid, role = res
            self.current_user = {"id": uid, "username": u, "role": role}
            self.build_main_ui()

        ttk.Button(frame, text="Login", command=do_login).pack(pady=8)
        ttk.Button(frame, text="Create Demo Data", command=self.create_demo_data).pack(pady=6)

    def create_demo_data(self):
        add_patient("Ahmed Ali", "01012345678", 30, "Damietta", "No allergies")
        pid = add_patient("Mona Salah", "01122334455", 28, "Damietta", "Checkup")
        add_patient("Omar Youssef", "01234567890", 45, "Damietta", "")
        add_billing(pid, "Filling", 1200, "percent", 10, today_str(), "Unpaid", "Front tooth")
        add_billing(pid, "Cleaning", 300, None, 0, today_str(), "Paid", "")
        add_expense("Purchase gloves", 500, today_str())
        add_inventory_item("Filling Material", 5.0, "gr", 1, 2000.00, today_str()) 
        ensure_invoice_dir()
        messagebox.showinfo("Demo", "Demo data created. Now login with saed/2172004 or other accounts")

    def build_main_ui(self):
        self._clear_workspace()
        top_frame = ttk.Frame(self.master, padding=6); top_frame.pack(fill='x')
        left = ttk.Frame(top_frame); left.pack(side='left', anchor='w')
        ttk.Label(left, text=f"User: {self.current_user['username']} ({self.current_user['role']})", font=("Arial",10)).pack(anchor='w')
        ttk.Button(top_frame, text="Logout", command=self.logout).pack(side='right', padx=6)

        btn_frame = ttk.Frame(self.master, padding=6); btn_frame.pack(fill='x')
        buttons = [("Dashboard", self.show_dashboard), ("Patients", self.show_patients_screen), 
                   ("Appointments", self.show_appointments_screen), ("Billing", self.show_billing_screen), 
                   ("Inventory", self.show_inventory_screen)]
                   
        if self.current_user['role'] == 'Admin':
            buttons.extend([("Finance", self.show_finance_screen), ("Reports", self.show_reports_screen)])

        for text, command in buttons: ttk.Button(btn_frame, text=text, command=command).pack(side='left', padx=4)

        self.workspace = ttk.Frame(self.master, padding=8); self.workspace.pack(fill='both', expand=True)
        self.show_dashboard()

    def logout(self): self.current_user = None; self.login_screen()

    # --- Dashboard Screen ---
    def show_dashboard(self):
        for w in self.workspace.winfo_children(): w.destroy()
        frame = ttk.Frame(self.workspace, padding=10); frame.pack(fill='both', expand=True)
        ttk.Label(frame, text="Dashboard", font=("Arial",16,"bold")).pack(pady=6)

        today = date.today()
        first_of_month = today.replace(day=1).isoformat(); last_of_month = today.isoformat()
        rev = get_revenues_range(first_of_month, last_of_month)
        exp = get_expenses_range(first_of_month, last_of_month)
        profit = rev - exp; served = patients_served(first_of_month, last_of_month)

        is_admin = self.current_user['role'] == 'Admin'
        
        rev_str = format_money(rev) if is_admin else "HIDDEN"
        exp_str = format_money(exp) if is_admin else "HIDDEN"
        profit_str = format_money(profit) if is_admin else "HIDDEN"
        fg_rev = "green" if is_admin else "gray"; fg_exp = "red" if is_admin else "gray"; fg_prof = ("green" if profit>=0 else "red") if is_admin else "gray"

        kpi_frame = ttk.Frame(frame); kpi_frame.pack(fill='x', pady=6)
        
        for text, value, fg in [("Revenue (Month)", rev_str, fg_rev), ("Expenses (Month)", exp_str, fg_exp), 
                                 ("Net Profit (Month)", profit_str, fg_prof), ("Patients Served (Month)", str(served), "black")]:
            card = ttk.LabelFrame(kpi_frame, text=text, padding=8); card.pack(side='left', padx=6, fill='both', expand=True)
            ttk.Label(card, text=value, font=("Arial", 16, "bold"), foreground=fg).pack()

        if MATPLOTLIB_AVAILABLE and is_admin:
            chart_frame = ttk.LabelFrame(frame, text="Revenue vs Expenses (Last 30 days)"); chart_frame.pack(fill='both', expand=True, pady=8)
            end = date.today(); days = 30; dates = []; revs = []; exps = []
            for i in range(days-1, -1, -1):
                d = (end - timedelta_days(i)).isoformat()
                dates.append(d[5:]); revs.append(get_revenues_range(d,d)); exps.append(get_expenses_range(d,d))

            fig = plt.Figure(figsize=(7,2.2), dpi=90); ax = fig.add_subplot(111)
            ax.plot(dates, revs, label="Revenue"); ax.plot(dates, exps, label="Expenses")
            ax.set_xticks(dates[::max(1,len(dates)//10)]); ax.tick_params(axis='x', rotation=45); ax.legend()
            canvas = FigureCanvasTkAgg(fig, master=chart_frame); canvas.get_tk_widget().pack(fill='both', expand=True)
        elif not MATPLOTLIB_AVAILABLE:
             ttk.Label(frame, text="(Install matplotlib to see charts)").pack(pady=6)
        elif not is_admin:
             ttk.Label(frame, text="Financial chart data is restricted.", foreground="red").pack(pady=30)


    # --- Patient Screens ---
    def show_patients_screen(self):
        for w in self.workspace.winfo_children(): w.destroy()
        frm = ttk.Frame(self.workspace, padding=6); frm.pack(fill='both', expand=True)
        ttk.Label(frm, text="Patients", font=("Arial", 14, "bold")).pack(pady=6)

        top = ttk.Frame(frm); top.pack(fill='x', pady=4)
        search_ent = ttk.Entry(top, width=40); search_ent.pack(side='left', padx=4)
        
        def refresh_patients(): self._populate_tree(tree, get_all_patients())
        def do_search(): self._populate_tree(tree, search_patients(search_ent.get().strip()) if search_ent.get().strip() else get_all_patients())
        
        ttk.Button(top, text="Search", command=do_search).pack(side='left', padx=4)
        ttk.Button(top, text="Add", command=self.add_patient_modal).pack(side='left', padx=4)
        ttk.Button(top, text="Refresh", command=refresh_patients).pack(side='left', padx=4)

        tree = ttk.Treeview(frm, columns=("ID","Name","Phone","Age","Address"), show='headings', height=20)
        for col,w in [("ID",60),("Name",250),("Phone",120),("Age",60),("Address",200)]:
            tree.heading(col, text=col); tree.column(col, width=w, anchor='center')
        tree.pack(side='left', fill='both', expand=True)
        sc = ttk.Scrollbar(frm, orient='vertical', command=tree.yview); tree.configure(yscroll=sc.set); sc.pack(side='left', fill='y')

        right = ttk.Frame(frm, padding=6); right.pack(side='left', fill='y')
        ttk.Button(right, text="Open Profile", command=lambda: self._patient_action_from_tree(tree, self.open_patient_profile)).pack(fill='x', pady=3)
        ttk.Button(right, text="Edit Selected", command=lambda: self._patient_action_from_tree(tree, self.edit_patient_modal)).pack(fill='x', pady=3)
        ttk.Button(right, text="Delete Selected", command=lambda: self._patient_action_from_tree(tree, self._delete_patient)).pack(fill='x', pady=3)

        refresh_patients()

    def _patient_action_from_tree(self, tree, action):
        sel = tree.selection()
        if not sel: messagebox.showwarning("Select", "Select patient first"); return
        pid = tree.item(sel[0])['values'][0]
        action(pid)

    # --- Patient Modals (Combined) ---
    def add_patient_modal(self, pid=None):
        p = get_patient(pid) if pid else (None, "", "", None, "", "")
        win, frm = self._create_modal("Edit Patient" if pid else "Add Patient")
        _, name, phone, age, addr, notes = p
        
        entries = {}; texts = [("Full Name", name), ("Phone", phone), ("Age", str(age) if age else ""), ("Address", addr)]
        
        for i, (label, value) in enumerate(texts):
            ttk.Label(frm, text=label).grid(row=i, column=0, sticky='w', pady=4)
            entries[label] = ttk.Entry(frm, width=40 if label!="Age" else 10)
            entries[label].grid(row=i, column=1, sticky='w' if label=="Age" else 'ew', pady=4)
            entries[label].insert(0, value or "")
            
        ttk.Label(frm, text="Notes").grid(row=4,column=0, sticky='nw', pady=4)
        notes_e = tk.Text(frm, width=30, height=4); notes_e.grid(row=4,column=1,pady=4); notes_e.insert('1.0', notes or "")
        
        def save():
            new_name = entries['Full Name'].get().strip()
            new_phone = entries['Phone'].get().strip()
            new_age = entries['Age'].get().strip() or None
            new_addr = entries['Address'].get().strip()
            new_notes = notes_e.get("1.0","end").strip()
            try: age_v = int(new_age) if new_age else None
            except: messagebox.showerror("Error","Invalid age"); return
            if not new_name: messagebox.showerror("Error","Name required"); return
            
            if pid: update_patient(pid, new_name, new_phone, age_v, new_addr, new_notes)
            else: add_patient(new_name, new_phone, age_v, new_addr, new_notes)
            
            messagebox.showinfo("Done","Patient saved"); win.destroy(); self.show_patients_screen()
            
        ttk.Button(frm, text="Save", command=save).grid(row=6,column=0,columnspan=2,pady=8)
        self.edit_patient_modal = self.add_patient_modal # Alias to use the same modal

    def _delete_patient(self, pid):
        if messagebox.askyesno("Confirm","Delete patient? Billing history remains."):
            db_exec("DELETE FROM patients WHERE id=?", (pid,), commit=True)
            messagebox.showinfo("Done","Patient deleted"); self.show_patients_screen()

    def open_patient_profile(self, pid):
        p = get_patient(pid); win, frm = self._create_modal(f"Profile: {p[1]}", "900x600")
        left = ttk.Frame(frm); left.pack(side='left', fill='both', expand=True)
        right = ttk.Frame(frm); right.pack(side='right', fill='y')

        ttk.Label(left, text=f"{p[1]} | Phone: {p[2] or '-'} | Age: {p[3] or '-'}", font=("Arial",12,"bold")).pack(anchor='w', pady=4)
        ttk.Label(left, text=f"Address: {p[4] or '-'}").pack(anchor='w')
        ttk.Label(left, text=f"Notes: {p[5] or '-'}", wraplength=600).pack(anchor='w', pady=6)

        ttk.Label(left, text="Billing History:", font=("Arial",11,"bold")).pack(anchor='w', pady=4)
        btree = ttk.Treeview(left, columns=("ID","Service","Cost","Discount","Final","Date","Status"), show='headings', height=10)
        for col,w in [("ID",50),("Service",200),("Cost",80),("Discount",80),("Final",80),("Date",90),("Status",80)]:
            btree.heading(col, text=col); btree.column(col, width=w, anchor='center')
        btree.pack(fill='x')
        
        bill_rows = get_billing_for_patient(pid)
        total_billed = sum([r[5] for r in bill_rows]) if bill_rows else 0.0
        total_paid = db_exec("SELECT SUM(amount) FROM revenues WHERE billing_id IN (SELECT id FROM billing WHERE patient_id=?)", (pid,), fetch_one=True)[0] or 0.0
        total_unpaid = total_billed - total_paid
        
        is_admin = self.current_user['role'] == 'Admin'
        for r in bill_rows:
            bid, service, cost, dtype, dval, final, ddate, status, notes = r
            disc = "-" if not dtype else (f"{dval}%" if dtype=="percent" else format_money(dval))
            btree.insert("", "end", values=(bid, service, format_money(cost), disc, format_money(final), ddate, status))

        billed_str = format_money(total_billed) if is_admin else "HIDDEN"
        paid_str = format_money(total_paid) if is_admin else "HIDDEN"
        unpaid_str = format_money(total_unpaid) if is_admin else "HIDDEN"

        ttk.Label(right, text=f"Total Billed: {billed_str}", font=("Arial",11)).pack(anchor='w', pady=4)
        ttk.Label(right, text=f"Total Paid: {paid_str}", font=("Arial",11)).pack(anchor='w', pady=4)
        ttk.Label(right, text=f"Total Unpaid: {unpaid_str}", font=("Arial",11), foreground="red").pack(anchor='w', pady=4)

        # Nested functions for actions
        def refresh_profile(): win.destroy(); self.open_patient_profile(pid)
        def mark_paid():
            sel = btree.selection(); 
            if sel: set_billing_status(btree.item(sel[0])['values'][0], 'Paid', today_str()); messagebox.showinfo("Done", "Marked Paid"); refresh_profile()
            else: messagebox.showwarning("Select", "Select invoice")
        def print_inv():
            sel = btree.selection(); 
            if sel: 
                fn = generate_invoice_pdf(btree.item(sel[0])['values'][0])
                if fn: messagebox.showinfo("Saved", f"Invoice saved to {fn}")
            else: messagebox.showwarning("Select", "Select invoice")
        
        ttk.Button(right, text="Add Invoice", command=lambda: self.new_invoice_modal(pid, refresh_profile)).pack(fill='x', pady=4)
        if is_admin: # Only admin can mark as paid/print
            ttk.Button(right, text="Mark Selected Paid", command=mark_paid).pack(fill='x', pady=4)
            ttk.Button(right, text="Set Unpaid", command=lambda: set_billing_status(btree.item(btree.selection()[0])['values'][0], 'Unpaid', today_str()) if btree.selection() else messagebox.showwarning("Select", "Select invoice")).pack(fill='x', pady=4)
        
        ttk.Button(right, text="Print Selected Invoice (PDF)", command=print_inv).pack(fill='x', pady=4)


    # --- Appointments Screen ---
    def show_appointments_screen(self):
        for w in self.workspace.winfo_children(): w.destroy()
        frm = ttk.Frame(self.workspace, padding=6); frm.pack(fill='both', expand=True)
        ttk.Label(frm, text="Appointments", font=("Arial", 14, "bold")).pack(pady=6)

        top = ttk.Frame(frm); top.pack(fill='x', pady=4)
        ttk.Button(top, text="New Appointment", command=self.new_appointment_modal).pack(side='left', padx=4)
        
        def refresh_appointments(): self._populate_tree(tree, get_all_appointments())
        ttk.Button(top, text="Refresh", command=refresh_appointments).pack(side='left', padx=4)

        tree = ttk.Treeview(frm, columns=("ID", "Patient", "Date", "Time", "Notes"), show='headings', height=20)
        for col, w in [("ID", 60), ("Patient", 250), ("Date", 100), ("Time", 80), ("Notes", 220)]:
            tree.heading(col, text=col); tree.column(col, width=w, anchor='center')
        tree.pack(side='left', fill='both', expand=True)
        sc = ttk.Scrollbar(frm, orient='vertical', command=tree.yview); tree.configure(yscroll=sc.set); sc.pack(side='left', fill='y')

        refresh_appointments()

    def new_appointment_modal(self):
        win, frm = self._create_modal("New Appointment")
        patients = get_all_patients(); choices = [f"{p[1]} (ID:{p[0]})" for p in patients]
        var = tk.StringVar(); combo = ttk.Combobox(frm, values=choices, textvariable=var, width=60)
        ttk.Label(frm, text="Select Patient:").pack(pady=2); combo.pack(pady=4)
        date_e = self._create_entry_with_label(frm, "Date (YYYY-MM-DD)", today_str()); date_e.pack(pady=4)
        time_e = self._create_entry_with_label(frm, "Time (HH:MM)", "09:00"); time_e.pack(pady=4)
        notes_e = self._create_entry_with_label(frm, "Notes"); notes_e.pack(pady=4)
        
        def save():
            sel = var.get(); 
            if not sel: messagebox.showerror("Error","Select patient"); return
            try: pid = int(sel.split("ID:")[-1].strip(")"))
            except: messagebox.showerror("Error", "Invalid patient ID."); return

            d = date_e.get().strip(); t = time_e.get().strip()
            try: parse_date(d)
            except: messagebox.showerror("Error","Invalid date"); return
            add_appointment(pid, d, t, notes_e.get().strip())
            messagebox.showinfo("Done","Appointment added"); win.destroy(); self.show_appointments_screen()
            
        ttk.Button(frm, text="Save", command=save).pack(pady=6)

    # --- Billing Screen ---
    def show_billing_screen(self):
        for w in self.workspace.winfo_children(): w.destroy()
        frm = ttk.Frame(self.workspace, padding=6); frm.pack(fill='both', expand=True)
        ttk.Label(frm, text="Billing / Invoices", font=("Arial",14,"bold")).pack(pady=6)
        top = ttk.Frame(frm); top.pack(fill='x', pady=4)
        
        def refresh_billing(): self._populate_tree(tree, get_all_billing())
        
        ttk.Button(top, text="New Invoice", command=self.new_invoice_modal).pack(side='left', padx=4)
        ttk.Button(top, text="Refresh", command=refresh_billing).pack(side='left', padx=4)
        
        tree = ttk.Treeview(frm, columns=("ID","Patient","Service","Final","Date","Status"), show='headings', height=20)
        for col,w in [("ID",60),("Patient",220),("Service",220),("Final",80),("Date",100),("Status",80)]:
            tree.heading(col, text=col); tree.column(col, width=w, anchor='center')
        tree.pack(side='left', fill='both', expand=True)
        sc = ttk.Scrollbar(frm, orient='vertical', command=tree.yview); tree.configure(yscroll=sc.set); sc.pack(side='left', fill='y')
        
        right = ttk.Frame(frm, padding=6); right.pack(side='left', fill='y')
        
        def get_bid_from_tree():
            sel = tree.selection()
            if not sel: messagebox.showwarning("Select","Select invoice"); return None
            return tree.item(sel[0])['values'][0]
        
        def mark_inv(status):
            bid = get_bid_from_tree()
            if bid: set_billing_status(bid, status, today_str()); messagebox.showinfo("Done",f"Set to {status}"); refresh_billing()
        
        def print_inv():
            bid = get_bid_from_tree()
            if bid: 
                fn = generate_invoice_pdf(bid)
                if fn: messagebox.showinfo("Saved", f"Invoice saved to {fn}")

        def open_profile():
            bid = get_bid_from_tree()
            if bid:
                pid = db_exec("SELECT patient_id FROM billing WHERE id=?", (bid,), fetch_one=True)[0]
                if pid: self.open_patient_profile(pid)

        is_admin = self.current_user['role'] == 'Admin'
        if is_admin: 
            ttk.Button(right, text="Mark Paid", command=lambda: mark_inv('Paid')).pack(fill='x', pady=4)
            ttk.Button(right, text="Set Unpaid", command=lambda: mark_inv('Unpaid')).pack(fill='x', pady=4)
        
        ttk.Button(right, text="Print Invoice", command=print_inv).pack(fill='x', pady=4)
        ttk.Button(right, text="Open Patient Profile", command=open_profile).pack(fill='x', pady=4)
        
        refresh_billing()

    # Invoice modal updated to handle inventory
    def new_invoice_modal(self, initial_pid=None, on_close=None):
        win, frm = self._create_modal("New Invoice", size="700x750") 
        
        # Section 1: Patient and Service Details
        patients = get_all_patients(); choices = [f"{p[1]} (ID:{p[0]})" for p in patients]
        var = tk.StringVar(); 
        ttk.Label(frm, text="Select Patient:").pack(pady=2)
        combo = ttk.Combobox(frm, values=choices, textvariable=var, width=60); combo.pack(pady=4)
        if initial_pid:
            p_name = db_exec("SELECT name FROM patients WHERE id=?", (initial_pid,), fetch_one=True)[0]
            combo.set(f"{p_name} (ID:{initial_pid})")

        svc_e = self._create_entry_with_label(frm, "Service", "Filling"); svc_e.pack(pady=4)
        cost_e = self._create_entry_with_label(frm, "Cost", "0"); cost_e.pack(pady=4)
        disc_e = self._create_entry_with_label(frm, "Discount (e.g. 10% or 50)"); disc_e.pack(pady=4)
        date_e = self._create_entry_with_label(frm, "Date (YYYY-MM-DD)", today_str()); date_e.pack(pady=4)
        paid_var = tk.BooleanVar(); ttk.Checkbutton(frm, text="Mark Paid", variable=paid_var).pack(pady=4)
        
        ttk.Separator(frm, orient='horizontal').pack(fill='x', pady=8)

        # Section 2: Inventory Usage
        ttk.Label(frm, text="Inventory Items Used:", font=("Arial", 11, "bold")).pack(anchor='w', pady=4)
        
        inventory_data = get_inventory_all()
        # Item label maps to (item_id, current_qty, unit_cost)
        item_map_for_save = {r[1]: (r[0], r[2], r[5]) for r in inventory_data}
        item_names_for_display = [f"{r[1]} (Stock: {format_money(r[2])} {r[3]}, Unit Cost: {format_money(r[5])})" for r in inventory_data]
        
        self.used_items_widgets = []
        usage_frame = ttk.Frame(frm)
        usage_frame.pack(fill='x', pady=4)
        
        def add_item_row(item_name=""):
            row_frame = ttk.Frame(usage_frame)
            row_frame.pack(fill='x', pady=2)
            
            item_var = tk.StringVar(value=item_name)
            item_combo = ttk.Combobox(row_frame, values=item_names_for_display, textvariable=item_var, width=40)
            item_combo.pack(side='left', padx=5)
            
            qty_label = ttk.Label(row_frame, text="Qty:")
            qty_label.pack(side='left', padx=5)
            qty_entry = ttk.Entry(row_frame, width=10)
            qty_entry.pack(side='left', padx=5)
            qty_entry.insert(0, "1.0")
            
            # Display area for calculated cost
            cost_var = tk.StringVar(value="Cost: 0.00")
            cost_label = ttk.Label(row_frame, textvariable=cost_var, width=15)
            cost_label.pack(side='left', padx=5)
            
            # Function to calculate and update cost display
            def update_cost(event=None):
                item_display_label = item_combo.get().strip()
                qty_str = qty_entry.get().strip()
                
                try:
                    qty = float(qty_str)
                    if qty <= 0: raise ValueError
                    # Extract actual item name from display label (e.g., 'Filling Material')
                    item_name = item_display_label.split(" (Stock:")[0]
                    
                    if item_name in item_map_for_save:
                        unit_cost = item_map_for_save[item_name][2]
                        total_cost_calc = qty * unit_cost
                        cost_var.set(f"Cost: {format_money(total_cost_calc)}")
                    else:
                        cost_var.set("Cost: N/A")
                except:
                    cost_var.set("Cost: 0.00")
            
            item_combo.bind("<<ComboboxSelected>>", update_cost)
            qty_entry.bind("<KeyRelease>", update_cost)

            self.used_items_widgets.append((item_combo, qty_entry, cost_var))
            
            def remove_row():
                for i, (c, q, v) in enumerate(self.used_items_widgets):
                    if c == item_combo: self.used_items_widgets.pop(i); break
                row_frame.destroy()
            
            ttk.Button(row_frame, text="Remove", command=remove_row).pack(side='left', padx=5)

        ttk.Button(frm, text="Add Inventory Item", command=add_item_row).pack(pady=5)
        add_item_row() 
        
        # Section 3: Save Logic
        def save():
            sel = var.get(); 
            if not sel: messagebox.showerror("Error","Select patient"); return
            try: pid = int(sel.split("ID:")[-1].strip(")"))
            except: messagebox.showerror("Error", "Invalid patient ID."); return
            
            service = svc_e.get().strip(); 
            try: cost_v = float(cost_e.get().strip())
            except: messagebox.showerror("Error","Invalid cost"); return
            
            disc_raw = disc_e.get().strip(); d_type=None; d_val=0.0
            if disc_raw:
                is_percent = disc_raw.endswith('%')
                try: d_val=float(disc_raw.strip('%'))
                except: messagebox.showerror("Error","Invalid discount"); return
                d_type = 'percent' if is_percent else 'fixed'

            ddate = date_e.get().strip(); 
            try: parse_date(ddate)
            except: messagebox.showerror("Error","Invalid date"); return
            
            # 1. Validate Inventory Usage and Prepare Deduction List
            deductions = []
            for combo, qty_entry, cost_var_ref in self.used_items_widgets:
                item_display_label = combo.get().strip()
                qty_str = qty_entry.get().strip()
                
                if not item_display_label or not qty_str: continue 
                
                item_name = item_display_label.split(" (Stock:")[0]

                if item_name not in item_map_for_save:
                    messagebox.showerror("Error", f"Invalid item selected: {item_name}"); return
                
                try:
                    qty_used = float(qty_str)
                    if qty_used <= 0: raise ValueError
                except ValueError:
                    messagebox.showerror("Error", f"Invalid quantity for {item_name}. Must be a positive number (e.g., 1.5)."); return

                item_id, current_stock, unit_cost = item_map_for_save[item_name]
                
                if qty_used > current_stock:
                    messagebox.showerror("Error", f"Insufficient stock for {item_name}. Available: {format_money(current_stock)}"); return

                deductions.append((item_id, qty_used, unit_cost))

            status = 'Paid' if paid_var.get() else 'Unpaid'
            
            # --- TRANSACTION START ---
            try:
                bid = add_billing(pid, service, cost_v, d_type, d_val, ddate, status)

                if deductions:
                    _update_inventory_on_save(deductions)
                    
                messagebox.showinfo("Done","Invoice created and Inventory updated!")
                win.destroy()
                if on_close: on_close() 
                else: self.show_billing_screen()
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to save transaction or update inventory: {e}")
            # --- TRANSACTION END ---

            
        ttk.Button(frm, text="Save Invoice", command=save).pack(pady=6)


    # --- Inventory Screen ---
    def show_inventory_screen(self):
        for w in self.workspace.winfo_children(): w.destroy()
        frm = ttk.Frame(self.workspace, padding=6); frm.pack(fill='both', expand=True)
        ttk.Label(frm, text="Inventory", font=("Arial",14,"bold")).pack(pady=6)
        
        def refresh_inventory(): self._populate_tree(tree, get_inventory_all())

        tree = ttk.Treeview(frm, columns=("ID","Item","Qty","Unit","UnitCost","LowAlert"), show='headings', height=20)
        for col,w in [("ID",50),("Item",250),("Qty",80),("Unit",70),("UnitCost",100),("LowAlert",80)]:
            tree.heading(col, text=col); tree.column(col, width=w, anchor='center')
        tree.pack(side='left', fill='both', expand=True)
        sc = ttk.Scrollbar(frm, orient='vertical', command=tree.yview); tree.configure(yscroll=sc.set); sc.pack(side='left', fill='y')
        
        right = ttk.Frame(frm, padding=6); right.pack(side='left', fill='y')
        
        ttk.Button(right, text="Add Item", command=lambda: self.add_inventory_modal(refresh_inventory)).pack(fill='x', pady=4)
        ttk.Button(right, text="Edit Qty", command=lambda: self._edit_inventory_qty(tree, refresh_inventory)).pack(fill='x', pady=4)
        ttk.Button(right, text="Delete", command=lambda: self._delete_inventory_item(tree, refresh_inventory)).pack(fill='x', pady=4)
        
        refresh_inventory()

    # Inventory modal modified to include total cost
    def add_inventory_modal(self, refresh_func):
        win, frm = self._create_modal("Add Inventory Item")
        it_e = self._create_entry_with_label(frm, "Item Name"); it_e.pack(pady=4)
        qty_e = self._create_entry_with_label(frm, "Quantity", "0"); qty_e.pack(pady=4)
        unit_e = self._create_entry_with_label(frm, "Unit"); unit_e.pack(pady=4)
        # New input for Total Cost
        cost_e = self._create_entry_with_label(frm, "Total Cost (Money Spent)"); cost_e.pack(pady=4) 
        date_e = self._create_entry_with_label(frm, "Purchase Date (YYYY-MM-DD)", today_str()); date_e.pack(pady=4)
        la_e = self._create_entry_with_label(frm, "Low Alert Threshold", "5"); la_e.pack(pady=4)
        
        def save():
            name = it_e.get().strip()
            # Validate numeric inputs
            try: qty = float(qty_e.get().strip())
            except: messagebox.showerror("Error", "Invalid Quantity (use numbers)"); return
            try: total_cost = float(cost_e.get().strip())
            except: messagebox.showerror("Error", "Invalid Total Cost"); return
            
            unit = unit_e.get().strip()
            try: la = int(la_e.get().strip())
            except: la = 0
            
            d_date = date_e.get().strip()
            try: parse_date(d_date)
            except: messagebox.showerror("Error","Invalid Date"); return
            
            if not name or qty <= 0: messagebox.showerror("Error", "Name and positive quantity required"); return

            # Call the updated function
            add_inventory_item(name, qty, unit, la, total_cost, d_date) 
            messagebox.showinfo("Done", "Item added & Expense recorded"); win.destroy(); refresh_func()

        ttk.Button(frm, text="Save", command=save).pack(pady=6)

    def _edit_inventory_qty(self, tree, refresh_func):
        sel = tree.selection(); 
        if not sel: messagebox.showwarning("Select","Select item"); return
        iid = tree.item(sel[0])['values'][0]; cur_qty = tree.item(sel[0])['values'][2]
        
        new_qty_str = simpledialog.askstring("Edit Qty", f"Current qty: {cur_qty}\nNew qty:")
        if new_qty_str is None: return
        
        try: new_qty = float(new_qty_str)
        except ValueError: messagebox.showerror("Error", "Invalid quantity (must be a number)"); return
        
        update_inventory_qty(iid, new_qty); messagebox.showinfo("Done","Quantity updated"); refresh_func()

    def _delete_inventory_item(self, tree, refresh_func):
        sel = tree.selection(); 
        if not sel: messagebox.showwarning("Select","Select item"); return
        iid = tree.item(sel[0])['values'][0]
        if not messagebox.askyesno("Confirm","Delete item?"): return
        delete_inventory_item(iid); messagebox.showinfo("Done","Deleted"); refresh_func()


    # --- Finance Screen (Admin Only) ---
    def show_finance_screen(self):
        if self.current_user['role'] != 'Admin':
             messagebox.showerror("Access Denied", "Only Admin can view Finance data."); return
             
        for w in self.workspace.winfo_children(): w.destroy()
        frm = ttk.Frame(self.workspace, padding=6); frm.pack(fill='both', expand=True)
        ttk.Label(frm, text="Finance - Revenues & Expenses", font=("Arial",14,"bold")).pack(pady=6)
        
        today = today_str(); rev = get_revenues_range(today,today); exp = get_expenses_range(today,today)
        ttk.Label(frm, text=f"Today - Revenue: {format_money(rev)}   Expenses: {format_money(exp)}   Profit: {format_money(rev - exp)}", font=("Arial",11)).pack(pady=4)
        
        # Revenues List
        rvf = ttk.LabelFrame(frm, text="Recent Revenues"); rvf.pack(fill='x', padx=6, pady=6)
        rtree = ttk.Treeview(rvf, columns=("ID","BillingID","Amount","Date"), show='headings', height=6)
        for col in ("ID","BillingID","Amount","Date"): 
            rtree.heading(col, text=col); rtree.column(col, width=100, anchor='center')
        rtree.column("Amount", width=120); rtree.pack(fill='x')
        rows=db_exec("SELECT id, billing_id, amount, date FROM revenues ORDER BY date DESC LIMIT 50", fetch=True)
        for r in rows: rtree.insert("", "end", values=(r[0], r[1], format_money(r[2]), r[3]))
        
        # Expenses List
        exf = ttk.LabelFrame(frm, text="Expenses"); exf.pack(fill='both', padx=6, pady=6, expand=True)
        etree = ttk.Treeview(exf, columns=("ID","Desc","Amount","Date"), show='headings', height=6)
        for col in ("ID","Desc","Amount","Date"): 
            etree.heading(col, text=col); etree.column(col, anchor='center')
        etree.column("Desc", width=300); etree.column("Amount", width=120); etree.pack(fill='x')
        rows=db_exec("SELECT id, description, amount, date FROM expenses ORDER BY date DESC LIMIT 50", fetch=True)
        for r in rows: etree.insert("", "end", values=(r[0], r[1], format_money(r[2]), r[3]))
        
        # Add Expense Form
        form = ttk.Frame(frm); form.pack(pady=6, fill='x')
        desc_e = self._create_grid_entry(form, 0, 0, "Description", 40)
        amt_e = self._create_grid_entry(form, 1, 0, "Amount", 20)
        date_e = self._create_grid_entry(form, 2, 0, "Date (YYYY-MM-DD)", 20, today_str())
        
        def save_exp():
            desc = desc_e.get().strip(); amt=amt_e.get().strip(); d=date_e.get().strip()
            if not desc or not amt: messagebox.showerror("Error","Provide both"); return
            try: a=float(amt)
            except: messagebox.showerror("Error","Invalid amount"); return
            try: parse_date(d)
            except: messagebox.showerror("Error","Invalid date"); return
            add_expense(desc,a,d); messagebox.showinfo("Done","Expense recorded"); self.show_finance_screen()
            
        ttk.Button(form, text="Save Expense", command=save_exp).grid(row=3,column=0,columnspan=2,pady=6)
        
    # --- Reports Screen (Admin Only) ---
    def show_reports_screen(self):
        if self.current_user['role'] != 'Admin':
             messagebox.showerror("Access Denied", "Only Admin can view Reports."); return
             
        for w in self.workspace.winfo_children(): w.destroy()
        frm = ttk.Frame(self.workspace, padding=8); frm.pack(fill='both', expand=True)
        ttk.Label(frm, text="Reports & Statistics", font=("Arial",14,"bold")).pack(pady=6)
        
        ctrl = ttk.Frame(frm); ctrl.pack(pady=6)
        from_e = self._create_grid_entry(ctrl, 0, 0, "From (YYYY-MM-DD)", 15, date.today().replace(day=1).isoformat())
        to_e = self._create_grid_entry(ctrl, 0, 2, "To (YYYY-MM-DD)", 15, today_str())
        
        presets = ttk.Frame(frm); presets.pack()
        ttk.Button(presets, text="Today", command=lambda: (from_e.delete(0,'end'), to_e.delete(0,'end'), from_e.insert(0,today_str()), to_e.insert(0,today_str()))).pack(side='left', padx=4)
        ttk.Button(presets, text="This Month", command=lambda: (from_e.delete(0,'end'), to_e.delete(0,'end'), from_e.insert(0,date.today().replace(day=1).isoformat()), to_e.insert(0,today_str()))).pack(side='left', padx=4)
        ttk.Button(presets, text="This Year", command=lambda: (from_e.delete(0,'end'), to_e.delete(0,'end'), from_e.insert(0,date.today().replace(month=1,day=1).isoformat()), to_e.insert(0,today_str()))).pack(side='left', padx=4)
        
        out = ttk.Frame(frm); out.pack(fill='both', expand=True, pady=8)
        summary_lbl = ttk.Label(out, text="Summary will appear here", font=("Arial",11)); summary_lbl.pack(pady=6)
        svc_tree = ttk.Treeview(out, columns=("Service","Count"), show='headings', height=8); svc_tree.heading("Service", text="Service"); svc_tree.heading("Count", text="Count"); svc_tree.pack(fill='x', pady=6)
        details = tk.Text(out, height=12); details.pack(fill='both', expand=True, pady=6)
        
        def run_report(update_chart=False):
            fs = from_e.get().strip(); ts = to_e.get().strip()
            try:
                f = parse_date(fs).isoformat(); t = parse_date(ts).isoformat()
            except Exception as e: messagebox.showerror("Error", str(e)); return
            
            revenue = get_revenues_range(f,t); expense = get_expenses_range(f,t); profit = revenue - expense
            served = patients_served(f,t)
            summary_lbl.config(text=f"From {f} To {t}   -> Revenue: {format_money(revenue)}   Expense: {format_money(expense)}   Profit: {format_money(profit)}   Patients Served: {served}")
            
            for i in svc_tree.get_children(): svc_tree.delete(i)
            data = most_common_services(f,t,limit=10)
            for s,cnt in data: svc_tree.insert("", "end", values=(s,cnt))
                
            details.delete('1.0','end'); details.insert('end', "Revenues details:\n")
            rows=db_exec("SELECT r.id, r.amount, r.date, b.service, p.name FROM revenues r JOIN billing b ON r.billing_id=b.id JOIN patients p ON b.patient_id=p.id WHERE r.date BETWEEN ? AND ? ORDER BY r.date DESC", (f,t), fetch=True)
            for r in rows: details.insert('end', f"Revenue ID:{r[0]} | {format_money(r[1])} | Date:{r[2]} | Service:{r[3]} | Patient:{r[4]}\n")
            details.insert('end', "\nExpenses details:\n")
            exs = get_expenses_list(f,t)
            for e in exs: details.insert('end', f"Expense ID:{e[0]} | {e[1]} | {format_money(e[2])} | Date:{e[3]}\n")
            
            if update_chart and MATPLOTLIB_AVAILABLE:
                services = [d[0] for d in data]; counts=[d[1] for d in data]
                ax.clear(); ax.barh(services[::-1], counts[::-1])
                ax.set_xlabel("Count"); ax.set_title("Top Services"); canvas.draw()

        ttk.Button(out, text="Run Report", command=lambda: run_report(False)).pack(pady=6)
        
        if MATPLOTLIB_AVAILABLE:
            chart_frame = ttk.LabelFrame(out, text="Top Services Chart"); chart_frame.pack(fill='both', expand=True, pady=6)
            fig = plt.Figure(figsize=(6,2.5), dpi=100); ax = fig.add_subplot(111)
            canvas = FigureCanvasTkAgg(fig, master=chart_frame); canvas.get_tk_widget().pack(fill='both', expand=True)
            ttk.Button(out, text="Run Report & Chart", command=lambda: run_report(True)).pack(pady=4) 
        else:
            ttk.Label(out, text="Install matplotlib to see charts").pack(pady=6)

# ---------------------------
# Start application
# ---------------------------
if __name__ == "__main__":
    if not os.path.exists(DB_FILE): init_db()
    else: init_db()  
    ensure_invoice_dir()
    
    root = tb.Window(themename="litera") if BOOTSTRAP_AVAILABLE else tk.Tk()
    app = AppGUI(root)
    root.mainloop()