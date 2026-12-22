import sqlite3
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import streamlit as st

ROOMS = {"Room 101": 60, "Room 102": 60, "Room 204": 40, "Seminar hall": 150, "Computer lab": 45}
SLOTS = ["09:00-10:00", "10:00-11:00", "11:00-12:00", "12:00-13:00", "14:00-15:00", "15:00-16:00"]
TODAY = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()

st.set_page_config(page_title="Classroom booking", page_icon="🏫", layout="wide")

try:
    CODE = st.secrets["ACCESS_CODE"]
except Exception:
    CODE = "change-me"  # change this, or set ACCESS_CODE in Streamlit secrets


def run(sql, args=()):
    con = sqlite3.connect("bookings.db", timeout=10)
    try:
        with con:
            con.execute("CREATE TABLE IF NOT EXISTS bookings (day TEXT, room TEXT, slot TEXT, "
                        "programme TEXT, who TEXT, UNIQUE(day, room, slot))")
            return con.execute(sql, args).fetchall()
    finally:
        con.close()


def load():
    rows = run("SELECT day, slot, room, programme, who FROM bookings ORDER BY day, slot, room")
    return pd.DataFrame(rows, columns=["Date", "Time", "Room", "Programme", "Booked by"])


st.title("🏫 Classroom booking")
if "msg" in st.session_state:
    st.success(st.session_state.pop("msg"))

c1, c2, c3 = st.columns(3)
day = c1.date_input("Date", TODAY)
seats = c2.selectbox("Minimum seats", [0, 45, 60, 100])
find = c3.text_input("Find a programme").strip().lower()

data = load()
today_rows = data[data["Date"] == str(day)]
rooms = [r for r, n in ROOMS.items() if n >= seats]
taken = {(x["Room"], x["Time"]): x["Programme"] for _, x in today_rows.iterrows()}

grid = pd.DataFrame(
    [["🟨 " + taken[r, s] if (r, s) in taken else "Free" for r in rooms] for s in SLOTS],
    index=SLOTS, columns=rooms)
free = sum((r, s) not in taken for r in rooms for s in SLOTS)
st.caption(f"{free} of {len(rooms) * len(SLOTS)} slots are free on {day:%d %b %Y}")
st.dataframe(grid, width="stretch")
if st.button("Refresh"):
    st.rerun()

book_tab, cancel_tab, all_tab = st.tabs(["Book", "Cancel", "All bookings"])

with book_tab:
    with st.form("book"):
        room = st.selectbox("Room", rooms)
        slot = st.selectbox("Time", SLOTS)
        programme = st.text_input("Programme", max_chars=60).strip()
        who = st.text_input("Booked by", max_chars=40).strip()
        weekly = st.checkbox("Repeat weekly for 4 weeks")
        code = st.text_input("Access code", type="password")
        if st.form_submit_button("Book slot"):
            if code != CODE:
                st.error("Wrong access code.")
            elif not programme or not who:
                st.error("Enter the programme and your name.")
            elif day < TODAY:
                st.error("That date has passed.")
            else:
                weeks, done = 4 if weekly else 1, 0
                for w in range(weeks):
                    try:
                        run("INSERT INTO bookings VALUES (?,?,?,?,?)",
                            (str(day + timedelta(weeks=w)), room, slot, programme, who))
                        done += 1
                    except sqlite3.IntegrityError:
                        pass
                if done:
                    st.session_state.msg = f"Booked {done} of {weeks}." + (
                        "" if done == weeks else " The rest were already taken.")
                    st.rerun()
                st.error("Already booked. Choose another slot.")

with cancel_tab:
    if today_rows.empty:
        st.info("No bookings on this date.")
    else:
        with st.form("cancel"):
            options = {f"{x['Time']}, {x['Room']}: {x['Programme']}": (x["Time"], x["Room"])
                       for _, x in today_rows.iterrows()}
            pick = st.selectbox("Booking", list(options))
            code = st.text_input("Access code", type="password", key="cancel_code")
            if st.form_submit_button("Cancel booking"):
                if code != CODE:
                    st.error("Wrong access code.")
                else:
                    t, r = options[pick]
                    run("DELETE FROM bookings WHERE day=? AND slot=? AND room=?", (str(day), t, r))
                    st.session_state.msg = "Booking cancelled."
                    st.rerun()

with all_tab:
    shown = data[data["Programme"].str.lower().str.contains(find, regex=False)]
    st.dataframe(shown, width="stretch", hide_index=True)
    safe = shown.replace(r"^([=+\-@])", r"'\1", regex=True)
    st.download_button("Download CSV", safe.to_csv(index=False), "bookings.csv", "text/csv")
