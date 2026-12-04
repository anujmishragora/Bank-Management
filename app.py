import hashlib
import json
import random
import re
import secrets
import string
from datetime import datetime
from pathlib import Path

import streamlit as st

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
DB_FILE = Path(__file__).parent / "data.json"
MAX_DEPOSIT = 10_000
HISTORY_LIMIT = 50

st.set_page_config(page_title="Pocket Bank", page_icon="🏦", layout="centered")

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;700;800&display=swap');
    html, body, [class*="css"], .stApp { font-family: 'Plus Jakarta Sans', sans-serif; }
    .block-container { max-width: 760px; padding-top: 2.2rem; }
    .brand { font-size: 1.9rem; font-weight: 800; color: #0F5C4D; margin-bottom: 0; }
    .tagline { color: #5b6b66; margin-top: 0; margin-bottom: 1.4rem; }
    .balance-card {
        background: #0F5C4D; color: #F3F7F5; border-radius: 18px;
        padding: 1.4rem 1.6rem; margin: 0.4rem 0 1.2rem 0;
    }
    .balance-card .label { opacity: .75; font-size: .9rem; }
    .balance-card .amount { font-size: 2.6rem; font-weight: 800; line-height: 1.15; }
    .balance-card .meta { opacity: .85; font-size: .9rem; margin-top: .3rem; }
    .acct-box {
        border: 2px dashed #B8892B; border-radius: 14px; padding: 1rem 1.2rem;
        background: #FBF6EA; color: #14231F;
    }
    .acct-box code { font-size: 1.5rem; font-weight: 700; color: #14231F; background: transparent; }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Data layer (same JSON-file approach as the original script)
# ---------------------------------------------------------------------------
def load_data() -> list:
    if not DB_FILE.exists():
        return []
    try:
        return json.loads(DB_FILE.read_text())
    except json.JSONDecodeError:
        return []


def save_data(data: list) -> None:
    DB_FILE.write_text(json.dumps(data, indent=2))


def generate_account(existing: set) -> str:
    """3 digits + 2 letters + 1 special character, shuffled. Guaranteed unique."""
    while True:
        chars = (
            random.choices(string.digits, k=3)
            + random.choices(string.ascii_letters, k=2)
            + random.choices("!@#$%^&*", k=1)
        )
        random.shuffle(chars)
        acct = "".join(chars)
        if acct not in existing:
            return acct


def hash_pin(pin: str, salt: str) -> str:
    return hashlib.sha256((salt + pin).encode()).hexdigest()


def set_pin(record: dict, pin: str) -> None:
    salt = secrets.token_hex(8)
    record["pin_salt"] = salt
    record["pin_hash"] = hash_pin(pin, salt)
    record.pop("pin", None)  # remove legacy plain-text pin if present


def check_pin(record: dict, pin: str) -> bool:
    if "pin_hash" in record:
        return secrets.compare_digest(record["pin_hash"], hash_pin(pin, record["pin_salt"]))
    # legacy records from the original script stored the pin as a number
    return str(record.get("pin")) == pin


def find_account(data: list, account_no: str):
    for rec in data:
        if rec.get("accountNo.") == account_no:
            return rec
    return None


def log_transaction(record: dict, kind: str, amount: int) -> None:
    history = record.setdefault("transactions", [])
    history.append(
        {
            "time": datetime.now().strftime("%d %b %Y, %I:%M %p"),
            "type": kind,
            "amount": amount,
            "balance": record["balance"],
        }
    )
    record["transactions"] = history[-HISTORY_LIMIT:]


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def valid_pin(pin: str) -> bool:
    return pin.isdigit() and len(pin) == 4


def valid_phone(phone: str) -> bool:
    return phone.isdigit() and 10 <= len(phone) <= 15


def flash(kind: str, message: str) -> None:
    st.session_state["flash"] = (kind, message)


def show_flash() -> None:
    if "flash" in st.session_state:
        kind, message = st.session_state.pop("flash")
        getattr(st, kind)(message)


def money(value) -> str:
    return f"₹{value:,}"


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------
def page_create_account():
    st.subheader("Open a new account")
    st.caption("You must be 18 or older. Your PIN must be exactly 4 digits.")

    with st.form("create_form"):
        name = st.text_input("Full name")
        col1, col2 = st.columns(2)
        age = col1.number_input("Age", min_value=1, max_value=120, value=18, step=1)
        phone = col2.text_input("Contact number", max_chars=15)
        email = st.text_input("Email address")
        pin = st.text_input("Choose a 4-digit PIN", type="password", max_chars=4)
        submitted = st.form_submit_button("Create account", type="primary", use_container_width=True)

    if not submitted:
        return

    errors = []
    if not name.strip():
        errors.append("Enter your name.")
    if age < 18:
        errors.append("You must be at least 18 to open an account.")
    if not valid_phone(phone):
        errors.append("Enter a contact number with 10–15 digits.")
    if not EMAIL_RE.match(email.strip()):
        errors.append("Enter a valid email address.")
    if not valid_pin(pin):
        errors.append("PIN must be exactly 4 digits.")

    if errors:
        for e in errors:
            st.error(e)
        return

    data = load_data()
    account_no = generate_account({r.get("accountNo.") for r in data})
    record = {
        "name": name.strip(),
        "age": int(age),
        "Phone": phone,
        "email": email.strip(),
        "accountNo.": account_no,
        "balance": 0,
        "transactions": [],
    }
    set_pin(record, pin)
    data.append(record)
    save_data(data)

    st.success("Your account has been created.")
    st.markdown(
        f"""<div class="acct-box">Your account number<br><code>{account_no}</code><br>
        <small>Save this. You need it, with your PIN, to sign in.</small></div>""",
        unsafe_allow_html=True,
    )
    st.balloons()


def page_sign_in():
    st.subheader("Sign in")
    with st.form("login_form"):
        account_no = st.text_input("Account number")
        pin = st.text_input("PIN", type="password", max_chars=4)
        submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)

    if submitted:
        record = find_account(load_data(), account_no.strip())
        if record and check_pin(record, pin):
            st.session_state["account_no"] = record["accountNo."]
            st.rerun()
        else:
            st.error("Account number or PIN is incorrect.")


def dashboard(account_no: str):
    data = load_data()
    record = find_account(data, account_no)
    if record is None:
        st.session_state.pop("account_no", None)
        st.rerun()

    show_flash()

    st.markdown(
        f"""<div class="balance-card">
        <div class="label">Available balance</div>
        <div class="amount">{money(record['balance'])}</div>
        <div class="meta">{record['name']} · {record['accountNo.']}</div></div>""",
        unsafe_allow_html=True,
    )

    tab_dep, tab_wd, tab_hist, tab_details, tab_edit, tab_del = st.tabs(
        ["Deposit", "Withdraw", "History", "My details", "Edit profile", "Close account"]
    )

    # ---- Deposit ----
    with tab_dep:
        with st.form("deposit_form", clear_on_submit=True):
            amount = st.number_input(
                f"Amount (max {money(MAX_DEPOSIT)} per deposit)", min_value=0, step=100, value=0
            )
            if st.form_submit_button("Deposit", type="primary"):
                if amount <= 0:
                    st.error("Enter an amount greater than 0.")
                elif amount > MAX_DEPOSIT:
                    st.error(f"You can deposit up to {money(MAX_DEPOSIT)} at a time.")
                else:
                    record["balance"] += int(amount)
                    log_transaction(record, "Deposit", int(amount))
                    save_data(data)
                    flash("success", f"{money(int(amount))} deposited.")
                    st.rerun()

    # ---- Withdraw ----
    with tab_wd:
        with st.form("withdraw_form", clear_on_submit=True):
            amount = st.number_input("Amount", min_value=0, step=100, value=0, key="wd_amount")
            if st.form_submit_button("Withdraw", type="primary"):
                if amount <= 0:
                    st.error("Enter an amount greater than 0.")
                elif amount > record["balance"]:
                    st.error(f"Insufficient balance. You have {money(record['balance'])}.")
                else:
                    record["balance"] -= int(amount)
                    log_transaction(record, "Withdrawal", int(amount))
                    save_data(data)
                    flash("success", f"{money(int(amount))} withdrawn.")
                    st.rerun()

    # ---- History ----
    with tab_hist:
        history = record.get("transactions", [])
        if history:
            st.dataframe(
                [
                    {
                        "Time": t["time"],
                        "Type": t["type"],
                        "Amount": money(t["amount"]),
                        "Balance after": money(t["balance"]),
                    }
                    for t in reversed(history)
                ],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("No transactions yet. Make a deposit to get started.")

    # ---- Details ----
    with tab_details:
        st.write(f"**Name:** {record['name']}")
        st.write(f"**Age:** {record['age']}")
        st.write(f"**Contact:** {record['Phone']}")
        st.write(f"**Email:** {record['email']}")
        st.write(f"**Account number:** `{record['accountNo.']}`")
        st.write(f"**Balance:** {money(record['balance'])}")

    # ---- Edit profile ----
    with tab_edit:
        st.caption("Your account number and balance can't be changed. Leave the PIN blank to keep it.")
        with st.form("edit_form"):
            new_name = st.text_input("Name", value=record["name"])
            col1, col2 = st.columns(2)
            new_age = col1.number_input("Age", min_value=1, max_value=120, value=int(record["age"]))
            new_phone = col2.text_input("Contact number", value=str(record["Phone"]), max_chars=15)
            new_email = st.text_input("Email", value=record["email"])
            new_pin = st.text_input("New PIN (optional)", type="password", max_chars=4)
            if st.form_submit_button("Save changes", type="primary"):
                errors = []
                if not new_name.strip():
                    errors.append("Name can't be empty.")
                if new_age < 18:
                    errors.append("Age must be 18 or older.")
                if not valid_phone(new_phone):
                    errors.append("Enter a contact number with 10–15 digits.")
                if not EMAIL_RE.match(new_email.strip()):
                    errors.append("Enter a valid email address.")
                if new_pin and not valid_pin(new_pin):
                    errors.append("PIN must be exactly 4 digits.")

                if errors:
                    for e in errors:
                        st.error(e)
                else:
                    record["name"] = new_name.strip()
                    record["age"] = int(new_age)
                    record["Phone"] = new_phone
                    record["email"] = new_email.strip()
                    if new_pin:
                        set_pin(record, new_pin)
                    save_data(data)
                    flash("success", "Your details have been updated.")
                    st.rerun()

    # ---- Close account ----
    with tab_del:
        st.warning("Closing your account permanently deletes it and your balance.")
        with st.form("delete_form"):
            confirm_pin = st.text_input("Enter your PIN to confirm", type="password", max_chars=4)
            sure = st.checkbox("I understand this can't be undone")
            if st.form_submit_button("Close my account"):
                if not sure:
                    st.error("Tick the box to confirm.")
                elif not check_pin(record, confirm_pin):
                    st.error("PIN is incorrect.")
                else:
                    data.remove(record)
                    save_data(data)
                    st.session_state.pop("account_no", None)
                    flash("success", "Your account has been closed.")
                    st.rerun()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
st.markdown('<p class="brand">🏦 Pocket Bank</p>', unsafe_allow_html=True)
st.markdown('<p class="tagline">A demo banking app built with Python and Streamlit.</p>', unsafe_allow_html=True)

st.info("Demo app: please don't enter real personal details or real PINs.", icon="ℹ️")

if "account_no" in st.session_state:
    with st.sidebar:
        st.write("Signed in")
        if st.button("Sign out", use_container_width=True):
            st.session_state.pop("account_no", None)
            st.rerun()
    dashboard(st.session_state["account_no"])
else:
    show_flash()
    tab_in, tab_new = st.tabs(["Sign in", "Open an account"])
    with tab_in:
        page_sign_in()
    with tab_new:
        page_create_account()