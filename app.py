"""The demo screen. Run it with:  streamlit run app.py

It only shows things and collects clicks; what it does is in src/checked_extraction/demo.py.
"""

import datetime
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "src"))          # so the app also runs where the package is not installed

import streamlit as st

from checked_extraction import demo
from checked_extraction.reader import FALLBACK_MODEL, MODEL, GeminiReader, ReadingFailed, load_key

EXAMPLES = HERE / "examples"

st.set_page_config(page_title="Checked document extraction", layout="wide")
st.title("Checked document extraction")
st.write(
    "Reads invoices and receipts with an AI model, then checks every number in plain code. "
    "A document whose numbers add up is marked **OK**. One that does not is marked **Check**, with the reason. "
    "A scan or photo is read by two different models, and its sharpness is measured in code. Where the readers "
    "disagree the field is flagged; on a soft picture the invoice or receipt number is marked for a look; a picture "
    "that is too soft, or that the readers cannot agree on, is listed under **Better picture needed** and gets no values."
)


@st.cache_resource
def allowance() -> demo.Allowance:
    return demo.Allowance()


@st.cache_resource
def work_folder() -> Path:
    return Path(tempfile.mkdtemp(prefix="checked_examples_"))


def the_key():
    try:
        if "GEMINI_API_KEY" in st.secrets:
            return st.secrets["GEMINI_API_KEY"]
    except Exception:                    # no secrets file on this computer
        pass
    try:
        return load_key(HERE)
    except ReadingFailed:
        return None


def show(results, out: Path, name: str) -> None:
    st.subheader(demo.summary(results))
    st.dataframe(demo.screen_table(results), hide_index=True)
    st.caption(demo.TABLE_NOTE)
    turned_away = demo.away_table(results)
    if turned_away:
        st.write("**Better picture needed.** These pictures were turned away, so no values are given for them:")
        st.dataframe(turned_away, hide_index=True)
    left, right = st.columns(2)
    left.download_button("Download the Excel file (flagged cells are coloured)", (out / "result.xlsx").read_bytes(),
                         file_name="checked_documents.xlsx", key=name + "_excel")
    right.download_button("Download the CSV file", (out / "result.csv").read_bytes(),
                          file_name="checked_documents.csv", key=name + "_csv")


examples_tab, own_tab = st.tabs(["Examples", "Your own documents"])

with examples_tab:
    st.write(
        "Six documents of invented businesses: a correct invoice, an invoice with a wrong total, a scanned credit "
        "note, two poor phone photos and one photo nobody can read. The table shows what the tool made of them. "
        "The three photos are turned away and listed under the table, because the program measures them as too soft "
        "to tell similar digits apart. "
        "These readings were made earlier by the real models, so looking at them sends nothing."
    )
    results, out = demo.example_results(EXAMPLES, work_folder())
    show(results, out, "examples")
    with st.expander("Look at the example pictures"):
        for picture in sorted(EXAMPLES.glob("*.jpg")):
            st.image(str(picture), caption=picture.name, width=420)

with own_tab:
    st.warning(
        "Demo only. Do not upload real or confidential documents. This demo uses Google's free service, "
        "where Google may review what is sent. Use invented or public documents."
    )
    today = datetime.date.today()
    left_today = allowance().left(today)
    st.caption(f"Up to {demo.MAX_FILES} files, {demo.MAX_MEGABYTES} MB each (PDF, JPG, PNG). "
               f"Requests left for all visitors today: {left_today}. A scan or photo takes three.")
    uploads = st.file_uploader("Invoices or receipts", type=["pdf", "jpg", "jpeg", "png"], accept_multiple_files=True)
    if st.button("Read and check", disabled=not uploads):
        key = the_key()
        problem = demo.refusal([(u.name, u.size) for u in uploads], left_today)
        if key is None:
            st.error("No key is set up for this demo, so it cannot read new documents. The examples still work.")
        elif problem:
            st.error(problem)
        else:
            reader, second = GeminiReader(api_key=key, model=MODEL), GeminiReader(api_key=key, model=FALLBACK_MODEL)
            progress = st.empty()
            with st.spinner("Reading. A document takes about five seconds, a picture about fifteen."):
                folder = Path(tempfile.mkdtemp(prefix="checked_upload_"))
                results, out, waiting = demo.read_uploads([(u.name, u.getvalue()) for u in uploads], folder,
                                                          reader, second, say=progress.write)
            progress.empty()
            allowance().spend(reader.requests_made + second.requests_made, today)
            st.session_state["own"] = (results, out, waiting)
            st.rerun()                   # draw the page again so the allowance shown is the new one
    if "own" in st.session_state:
        results, out, waiting = st.session_state["own"]
        if waiting:
            st.info(f"{waiting} document(s) could not be read now because Google's free limit was reached.")
        show(results, out, "own")
