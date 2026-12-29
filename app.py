import sqlite3
from datetime import date, datetime, timedelta, timezone

import altair as alt
import pandas as pd
import streamlit as st

DEFAULT_ROOMS = {"Room 101": 60, "Room 102": 60, "Room 204": 40, "Seminar hall": 150, "Computer lab": 45}
SLOTS = ["09:00-10:00", "10:00-11:00", "11:00-12:00", "12:00-13:00", "14:00-15:00", "15:00-16:00"]
TODAY = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()

st.set_page_config(page_title="Classroom booking", page_icon=":material/school:", layout="wide")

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


data = load()
ROOMS = dict(run("SELECT name, seats FROM rooms ORDER BY rowid"))

with st.sidebar:
    day = st.date_input("Date", TODAY)
    seats = st.selectbox("Minimum seats", [0, 45, 60, 100])
    if st.button("Refresh"):
        st.rerun()

today_rows = data[data["Date"] == str(day)]
rooms = [r for r, n in ROOMS.items() if n >= seats]
taken = {(x["Room"], x["Time"]): x["Programme"] for _, x in today_rows.iterrows()}


def dashboard_page():
    st.title(":material/dashboard: Dashboard")
    st.caption(f"{day:%A, %d %b %Y}")
    total = len(ROOMS) * len(SLOTS)
    used = len(today_rows)
    upcoming = data[data["Date"] >= str(TODAY)]
    cols = st.columns(4)
    for col, label, value in zip(cols, [":material/meeting_room: Rooms", ":material/event_busy: Booked slots",
                                        ":material/event_available: Free slots", ":material/percent: Utilisation"],
                                 [len(ROOMS), used, total - used, f"{used / total:.0%}"]):
        col.metric(label, value, border=True)
    if upcoming.empty:
        st.info("No upcoming bookings yet. Use Book a slot to add one.", icon=":material/info:")
        return
    left, right = st.columns(2)
    with left.container(border=True):
        st.subheader("Upcoming bookings by room")
        st.bar_chart(upcoming["Room"].value_counts())
    with right.container(border=True):
        st.subheader("Busiest time slots")
        st.bar_chart(upcoming["Time"].value_counts().reindex(SLOTS, fill_value=0))
    st.subheader("Next bookings")
    st.dataframe(upcoming.head(8), width="stretch", hide_index=True)


def utilisation_page():
    st.title(":material/monitoring: Classroom utilisation")
    monday = TODAY - timedelta(days=TODAY.weekday())
    period = st.date_input("Period", (monday, monday + timedelta(days=27)))
    if len(period) != 2:
        st.info("Pick an end date.", icon=":material/date_range:")
        return
    days = [d for d in pd.date_range(*period) if d.weekday() < 6]
    if not days:
        st.info("Pick a period with at least one day from Monday to Saturday.")
        return
    used = data[data["Date"].isin([str(d.date()) for d in days]) & data["Room"].isin(ROOMS)]
    capacity = len(days) * len(SLOTS)

    table = pd.DataFrame({"Room": list(ROOMS), "Seats": list(ROOMS.values())})
    table["Booked slots"] = table["Room"].map(used["Room"].value_counts()).fillna(0).astype(int)
    table["Utilisation"] = table["Booked slots"] / capacity * 100
    table = table.sort_values("Utilisation", ascending=False)

    c1, c2, c3 = st.columns(3)
    c1.metric(":material/percent: Overall", f"{len(used) / (capacity * len(ROOMS)):.1%}", border=True)
    c2.metric(":material/trending_up: Most used", table.iloc[0]["Room"] if len(used) else "None", border=True)
    c3.metric(":material/trending_down: Least used", table.iloc[-1]["Room"] if len(used) else "None", border=True)

    st.subheader("By room")
    st.dataframe(table, width="stretch", hide_index=True, column_config={
        "Utilisation": st.column_config.ProgressColumn(format="%.1f%%", min_value=0, max_value=100)})
    st.download_button("Download report", table.to_csv(index=False), "utilisation.csv", "text/csv",
                       icon=":material/download:")

    st.subheader("By weekday and time")
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    counts = pd.Series([names[d.weekday()] for d in days]).value_counts()
    booked = used.assign(Day=pd.to_datetime(used["Date"]).dt.weekday.map(dict(enumerate(names))))
    heat = pd.DataFrame([
        {"Day": n, "Time": t,
         "Utilisation": ((booked["Day"] == n) & (booked["Time"] == t)).sum() / (counts[n] * len(ROOMS))}
        for n in names if n in counts for t in SLOTS])
    st.altair_chart(alt.Chart(heat).mark_rect().encode(
        x=alt.X("Time:O", sort=SLOTS), y=alt.Y("Day:O", sort=names),
        color=alt.Color("Utilisation:Q", scale=alt.Scale(domain=[0, 1], scheme="blues"),
                        legend=alt.Legend(format="%")),
        tooltip=["Day", "Time", alt.Tooltip("Utilisation:Q", format=".0%")]), width="stretch")
    st.caption("Counts Monday to Saturday, including holidays, for the rooms that exist now.")


def availability_page():
    st.title(":material/calendar_month: Room availability")
    if not rooms:
        st.info("No room matches. Lower the minimum seats.")
        return
    free = sum((r, s) not in taken for r in rooms for s in SLOTS)
    total = len(rooms) * len(SLOTS)
    c1, c2, c3 = st.columns(3)
    c1.metric("Free slots", free)
    c2.metric("Booked slots", total - free)
    c3.metric("Rooms shown", len(rooms))
    st.caption(f"{day:%A, %d %b %Y}")
    grid = pd.DataFrame(
        [["🟨 " + taken[r, s] if (r, s) in taken else "Free" for r in rooms] for s in SLOTS],
        index=SLOTS, columns=rooms)
    st.dataframe(grid, width="stretch")


def book_page():
    st.title(":material/add_circle: Book a slot")
    st.caption(f"Booking for {day:%A, %d %b %Y}. Change the date in the sidebar.")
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


def cancel_page():
    st.title(":material/event_busy: Cancel a booking")
    st.caption(f"Bookings on {day:%A, %d %b %Y}. Change the date in the sidebar.")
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


def all_bookings_page():
    st.title(":material/list_alt: All bookings")
    find = st.text_input("Find a programme").strip().lower()
    shown = data[data["Programme"].str.lower().str.contains(find, regex=False)]
    st.dataframe(shown, width="stretch", hide_index=True)
    safe = shown.replace(r"^([=+\-@])", r"'\1", regex=True)
    st.download_button("Download CSV", safe.to_csv(index=False), "bookings.csv", "text/csv")


def rooms_page():
    st.title(":material/meeting_room: Manage rooms")
    st.dataframe(pd.DataFrame(ROOMS.items(), columns=["Room", "Seats"]),
                 width="stretch", hide_index=True)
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


def nav(fn, title, icon, **kw):
    return st.Page(fn, title=title, icon=f":material/{icon}:", **kw)


page = st.navigation({
    "Overview": [nav(dashboard_page, "Dashboard", "dashboard", default=True),
                 nav(utilisation_page, "Utilisation", "monitoring"),
                 nav(availability_page, "Availability", "calendar_month")],
    "Bookings": [nav(book_page, "Book a slot", "add_circle"),
                 nav(cancel_page, "Cancel a booking", "event_busy"),
                 nav(all_bookings_page, "All bookings", "list_alt")],
    "Settings": [nav(rooms_page, "Rooms", "meeting_room")],
})
if "msg" in st.session_state:
    st.success(st.session_state.pop("msg"))
page.run()
