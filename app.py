import sqlite3
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import streamlit as st

DEFAULT_ROOMS = {"Room 101": 60, "Room 102": 60, "Room 204": 40, "Seminar hall": 150, "Computer lab": 45}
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
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name='rooms'").fetchone():
                con.execute("CREATE TABLE rooms (name TEXT PRIMARY KEY, seats INTEGER)")
                con.executemany("INSERT OR IGNORE INTO rooms VALUES (?,?)", DEFAULT_ROOMS.items())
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
ROOMS = dict(run("SELECT name, seats FROM rooms ORDER BY rowid"))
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

book_tab, cancel_tab, all_tab, room_tab = st.tabs(["Book", "Cancel", "All bookings", "Rooms"])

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
            elif room is None:
                st.error("No room matches. Lower the minimum seats.")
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

with room_tab:
    with st.form("add_room"):
        name = st.text_input("New room name", max_chars=40).strip()
        size = st.number_input("Seats", min_value=1, max_value=1000, value=60)
        code = st.text_input("Access code", type="password", key="add_code")
        if st.form_submit_button("Add room"):
            if code != CODE:
                st.error("Wrong access code.")
            elif not name:
                st.error("Enter a room name.")
            elif name.lower() in (r.lower() for r in ROOMS):
                st.error("That room already exists.")
            else:
                run("INSERT INTO rooms VALUES (?,?)", (name, int(size)))
                st.session_state.msg = f"Added {name}."
                st.rerun()
    with st.form("remove_room"):
        old = st.selectbox("Room to remove", list(ROOMS))
        code = st.text_input("Access code", type="password", key="remove_code")
        if st.form_submit_button("Remove room"):
            if code != CODE:
                st.error("Wrong access code.")
            elif len(ROOMS) == 1:
                st.error("Keep at least one room.")
            elif ((data["Room"] == old) & (data["Date"] >= str(TODAY))).any():
                st.error("Cancel this room's upcoming bookings first.")
            else:
                run("DELETE FROM rooms WHERE name=?", (old,))
                st.session_state.msg = f"Removed {old}."
                st.rerun()
