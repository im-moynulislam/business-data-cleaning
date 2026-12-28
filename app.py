"""The click form for clean_csv.py.   Start it with:  streamlit run app.py"""

import io
import json
import sys
import tempfile
import zipfile
from pathlib import Path

import pandas as pd
import streamlit as st

try:
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
except NameError:  # started by the test harness, which sets the path itself
    pass

import cleaner.api as cc  # noqa: E402


ACTION_LABELS = {"ignore": "Do nothing", "flag": "Keep it, but flag it", "review": "Send to review file", "reject": "Reject the row"}
CASE_LABELS = {"keep": "Leave as it is", "title": "Rahim Ahmed", "lower": "rahim ahmed", "upper": "RAHIM AHMED",
               "name": "Ana de la Cruz, O'Neil (people's names)", "job_title": "Head of IT (job titles)"}
TYPE_LABELS = {"text": "Text", "number": "Number", "whole_number": "Whole number",
               "email": "Email", "date": "Date"}
COMPARE_LABELS = {"ignore_case": "Ignore capital letters", "exact": "Exactly the same",
                  "digits_only": "Same digits (for phones)"}
DATE_STYLES = {
    "none": "Don't convert",
    "day_first": "Convert to YYYY-MM-DD. Day always comes first (03-04 = 3 April)",
    "mixed": "Convert to YYYY-MM-DD. 03/04 = 3 April, but 03-04 = March 4",
}
MIXED_FORMATS = ["%d/%m/%Y", "%m-%d-%Y", "%d-%b-%Y"]
NEW = "+ New client"


def guess_type(name):
    name = name.lower()
    if "email" in name or "e-mail" in name:
        return "email"
    return "text"


def pick(label, labels, value, key):
    options = list(labels)
    return st.selectbox(label, options, index=options.index(value),
                        format_func=labels.get, key=key)


st.set_page_config(page_title="Data Cleaner", layout="wide")
st.title("Data Cleaner")

st.header("1. Client's file")
upload = st.file_uploader("Choose a CSV, Excel, JSON or text file",
                          type=["csv", "tsv", "txt", "xlsx", "xlsm", "json", "jsonl"])
if upload is None:
    st.info("Upload a file to start. You can try the files in the samples folder.")
    st.stop()

with st.expander("How should this file be read? (only if something looks wrong below)"):
    read_options = {}
    if st.checkbox("There are title lines above the column names", key="ro_header"):
        read_options["header_row"] = "auto"
    if st.checkbox("Remove rows such as 'Total'", key="ro_total"):
        read_options["drop_total_rows"] = True
    if st.checkbox("Repair garbled text (Ã© instead of é, à¦¬ instead of ব)", key="ro_moji"):
        read_options["fix_mojibake"] = True

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / Path(upload.name).name
    path.write_bytes(upload.getvalue())
    sheet = None
    try:
        if path.suffix.lower() in (".xlsx", ".xlsm"):
            sheets = pd.ExcelFile(path).sheet_names
            if len(sheets) > 1:
                sheet = st.selectbox("Which sheet?", ["all"] + sheets,
                                     format_func=lambda n: "All sheets, stacked" if n == "all" else n, index=1)
        df = cc.read_table(path, sheet, read_options)
    except cc.CleanerError as error:
        st.error(str(error))
        st.stop()

for note in df.attrs.get("notes", []):
    st.info(note)
st.caption(f"{len(df):,} rows, {len(df.columns)} columns")
st.dataframe(df.head(10), hide_index=True)

with st.expander("Study this file: problems found and suggested settings"):
    if st.button("Study the file", key="study"):
        profile = cc.profile_table(df)
        suggested = cc.suggest_settings(profile)
        st.dataframe(pd.DataFrame([{"column": c["column"], "looks like": c["kind"], "empty": c["empty"],
                                    "problems": "; ".join(c["issues"])} for c in profile["columns"]]),
                     hide_index=True)
        st.download_button("Download the suggested settings (.json)",
                           json.dumps(suggested, indent=2, ensure_ascii=False), file_name="suggested_settings.json")
        st.caption("A first draft made from this file only. Save it as clients/<name>.json and check it with the client.")

st.header("2. Client")
clients = cc.list_clients()
choice = st.selectbox("Who is this for?", [NEW] + clients)
if choice == NEW:
    client_name = st.text_input("New client's name", placeholder="for example: rahim")
    saved = {"columns": {}}
else:
    client_name = choice
    try:
        saved = cc.load_client(choice)
        cc.check_settings(saved)
    except cc.CleanerError as error:
        st.error(str(error))
        st.stop()
    st.success(f"Loaded the saved settings for {choice}. Change anything below if you need to.")

st.header("3. What does the client want?")
st.write("Open a column and choose what should happen. Columns you don't touch are kept as they are.")

mapping, missing = cc.match_columns(df.columns, saved) if saved["columns"] else ({}, [])
if missing:
    st.warning(f"This client's settings expect these columns, but this file doesn't have them: {missing}. "
               "If you continue, they won't be checked.")

# Settings for columns that are not in this file are kept, so saving never loses them.
columns = {name: dict(spec) for name, spec in saved["columns"].items()}
names_in_data = []
prefix = f"{choice}|{upload.name}|{sheet}"

for header in df.columns:
    name = mapping.get(header, header)
    names_in_data.append(name)
    spec = dict(saved["columns"].get(name, {"type": guess_type(header)}))
    active = [p for p in ("missing", "invalid", "duplicate", "negative") if spec.get(p, "ignore") != "ignore"]
    title = f"{header}   ({', '.join(active)})" if active else header
    key = f"{prefix}|{header}"
    with st.expander(title):
        spec["type"] = pick("What kind of data is this?", TYPE_LABELS, spec.get("type", "text"), key + "type")
        if spec["type"] == "date":
            styles = dict(DATE_STYLES)
            current = "none"
            if spec.get("standardise"):
                current = {None: "day_first"}.get(spec.get("date_formats"), "custom") if not spec.get("date_formats") \
                    else "mixed" if spec["date_formats"] == MIXED_FORMATS else "custom"
            if current == "custom":
                styles["custom"] = "Convert using this client's saved formats: " + ", ".join(spec["date_formats"])
            style = pick("How should dates be read?", styles, current, key + "std")
            spec["standardise"] = style != "none"
            if style == "mixed":
                spec["date_formats"] = MIXED_FORMATS
            elif style != "custom":
                spec["date_formats"] = None
        if spec["type"] == "date" and not spec["standardise"]:
            spec["format"] = st.text_input(
                "Date format (leave empty to accept any normal date). Example: %d/%m/%Y",
                value=spec.get("format") or "", key=key + "format") or None
        if spec["type"] in cc.NUMBER_TYPES:
            spec["positive"] = st.checkbox("Must be more than 0", value=spec.get("positive", False),
                                           key=key + "positive")
            left, right = st.columns(2)
            spec["min"] = left.number_input("Smallest allowed (optional)", value=spec.get("min"), key=key + "min")
            spec["max"] = right.number_input("Largest allowed (optional)", value=spec.get("max"), key=key + "max")
            left, right = st.columns(2)
            with left:
                spec["negative"] = pick("If it is negative", ACTION_LABELS, spec.get("negative", "ignore"), key + "negative")
            spec["negative_note"] = right.text_input("Reason to write for a negative value (optional)",
                                                     value=spec.get("negative_note", ""), key=key + "note") or None
        if spec.get("phone") == "intl":
            st.caption("International phone numbers (set in the client's JSON file): kept as saved.")
        elif spec["type"] == "text":
            bd_phone = st.checkbox("Bangladeshi mobile number: +88 / 88 / missing 0 / .0 / Bangla digits become 01XXXXXXXXX",
                                   value=spec.get("phone") == "bd", key=key + "phonebd")
            if bd_phone:
                spec["phone"] = "bd"
            else:
                spec["phone"] = st.checkbox("This is a phone number: remove spaces, dashes, dots and brackets",
                                            value=spec.get("phone") is True, key=key + "phone")
        if spec["type"] in ("text", "email"):
            spec["case"] = pick("Capital letters", CASE_LABELS, spec.get("case", "keep"), key + "case")
        if spec["type"] == "text":
            rules = st.text_area("Replace values (one per line, like:  Chittagong = Chattogram)",
                                 value="\n".join(f"{k} = {v}" for k, v in spec.get("replace", {}).items()),
                                 key=key + "replace")
            pairs = [line.split("=", 1) for line in rules.splitlines() if "=" in line]
            spec["replace"] = {k.strip(): v.strip() for k, v in pairs if k.strip() and v.strip()}
            known = st.text_area("Allowed values, separated by commas (optional). Anything else counts as invalid.",
                                 value=", ".join(spec.get("allowed", [])), key=key + "allowed")
            spec["allowed"] = [w.strip() for w in known.split(",") if w.strip()]
        a, b, c = st.columns(3)
        with a:
            spec["missing"] = pick("If it is empty", ACTION_LABELS, spec.get("missing", "ignore"), key + "missing")
        with b:
            if spec["type"] == "text" and not spec["allowed"]:
                st.caption("To check for invalid text, fill in 'Allowed values'.")
                spec["invalid"] = "ignore"
            else:
                spec["invalid"] = pick("If it is invalid", ACTION_LABELS, spec.get("invalid", "ignore"), key + "invalid")
        with c:
            spec["duplicate"] = pick("If it is a duplicate", ACTION_LABELS, spec.get("duplicate", "ignore"), key + "dup")
        spec["compare"] = pick("Two values are the same when", COMPARE_LABELS,
                               spec.get("compare", "ignore_case"), key + "compare")
    columns[name] = {k: v for k, v in spec.items() if v is not None}

with st.expander("More options"):
    st.write("**Duplicate only when several columns match together** (for example email + phone)")
    all_groups = saved.get("duplicate_groups", [])
    # Groups with "similar" (fuzzy matching) or "merge" have no controls here and are kept as saved.
    groups = [g for g in all_groups if not g.get("similar") and g.get("action") != "merge"]
    similar_groups = [g for g in all_groups if g.get("similar") or g.get("action") == "merge"]
    first = groups[0] if groups else {"columns": [], "action": "flag"}
    group_columns = st.multiselect("Columns that must all match", names_in_data,
                                   default=[c for c in first["columns"] if c in names_in_data],
                                   key=prefix + "group")
    group_action = pick("Then", ACTION_LABELS, first.get("action", "flag"), prefix + "groupaction")
    file_prefix = st.text_input("Start the report file names with (empty = the client's name)",
                                value=saved.get("file_prefix", ""), key=prefix + "fileprefix")
    null_text = st.text_input("Words that mean 'empty' for this client (separate with commas)",
                              value=", ".join(saved.get("null_words", cc.DEFAULT_NULL_WORDS)),
                              key=prefix + "null")
    can_summarise = {"product", "quantity", "price"} <= set(names_in_data)
    sales = st.checkbox("Add a sales summary (needs columns: product, quantity, price)",
                        value=can_summarise and saved.get("summary") == "sales",
                        disabled=not can_summarise, key=prefix + "sales")

st.subheader("Inventory report")
saved_inv = saved.get("inventory") or {}
inventory = None
ikey = prefix + "inv"
if st.checkbox("This client needs an inventory report (stock per product)",
               value=bool(saved_inv), key=ikey + "on"):
    NONE = "(not in this file)"

    def column_pick(label, field, hints):
        options = [NONE] + names_in_data
        current = saved_inv.get(field)
        if not saved_inv:
            current = next((n for h in hints for n in names_in_data if h in n.lower()), None)
        if current and current not in options:
            st.warning(f"The saved column '{current}' is not in this file. Choose the right one.")
            current = None
        value = st.selectbox(label, options, index=options.index(current) if current else 0, key=ikey + field)
        return None if value == NONE else value

    def rule_pick(label, field, labels):
        return pick(label, labels, saved_inv.get(field, next(iter(labels))), ikey + field)

    inventory = {}
    st.write("**A. Which column is which?**")
    left, right = st.columns(2)
    with left:
        inventory["sku"] = column_pick("Product ID / SKU (needed)", "sku", ["sku", "product_id", "code"])
        inventory["name"] = column_pick("Product name", "name", ["product_name", "name", "item"])
        inventory["category"] = column_pick("Category", "category", ["category"])
        inventory["date"] = column_pick("Date", "date", ["date"])
    with right:
        inventory["quantity"] = column_pick("Quantity (needed)", "quantity", ["quantity", "qty", "stock"])
        inventory["price"] = column_pick("Price per unit", "price", ["price", "cost"])
        inventory["reorder"] = column_pick("Reorder level", "reorder", ["reorder", "min"])
    inventory["group_by"] = st.multiselect(
        "Show stock separately for each... (optional, for example warehouse or branch)", names_in_data,
        default=[c for c in saved_inv.get("group_by", []) if c in names_in_data], key=ikey + "group")

    st.write("**B. What does the client want?**")
    inventory["rows_are"] = rule_pick("What is one row in his file?", "rows_are", {
        "entries": "A stock entry or batch: add the quantities together",
        "counts": "A stock count on a date: use only the latest count",
        "movements": "Stock coming in or going out: in minus out"})
    if inventory["rows_are"] == "entries":
        inventory["negative"] = rule_pick("If a quantity is negative", "negative", {
            "exclude": "Don't count it (he will check it)", "subtract": "Subtract it from stock"})
    if inventory["rows_are"] == "movements":
        inventory["direction"] = column_pick("Which column says in or out? (leave empty if out is written as -5)",
                                             "direction", ["type", "movement", "direction"])
        if inventory["direction"]:
            left, right = st.columns(2)
            ins = left.text_input("Words that mean stock IN", key=ikey + "in",
                                  value=", ".join(saved_inv.get("in_words", cc.IN_WORDS)))
            outs = right.text_input("Words that mean stock OUT", key=ikey + "out",
                                    value=", ".join(saved_inv.get("out_words", cc.OUT_WORDS)))
            inventory["in_words"] = [w.strip() for w in ins.split(",") if w.strip()]
            inventory["out_words"] = [w.strip() for w in outs.split(",") if w.strip()]
    inventory["valuation"] = rule_pick("Which price should the stock value use?", "valuation", {
        "weighted": "Weighted average price", "latest": "Latest price", "none": "Don't calculate stock value"})
    if inventory["valuation"] != "none" and inventory["rows_are"] != "counts":
        inventory["missing_price"] = rule_pick("If a record has a quantity but no price", "missing_price", {
            "not_valued": "Count the units, but don't value them",
            "average": "Count the units and value them at the product's price",
            "exclude": "Don't count the record"})
    inventory["reorder_rule"] = rule_pick("Which reorder level?", "reorder_rule", {
        "latest": "The latest one for each product", "highest": "The highest one for each product",
        "fixed": "The same number for every product"})
    if inventory["reorder_rule"] == "fixed":
        inventory["fixed_level"] = st.number_input("Reorder level for every product", min_value=0, step=1,
                                                   value=int(saved_inv.get("fixed_level", 10)), key=ikey + "fixed")
    inventory["low_when"] = rule_pick("A product needs restocking when its stock is", "low_when", {
        "below": "Below the reorder level", "at_or_below": "Equal to or below the reorder level"})
    inventory["fill_sku"] = st.checkbox(
        "If the SKU is empty, fill it in when the product name matches exactly one SKU",
        value=saved_inv.get("fill_sku", False), key=ikey + "fill")
    inventory["fill_sku_majority"] = st.checkbox(
        "Also fill an empty SKU when most records with that product name use one SKU (needs the box above)",
        value=saved_inv.get("fill_sku_majority", False), key=ikey + "fillmajority")
    inventory["standardise_names"] = st.checkbox(
        "Change a product name to the usual name of its SKU (capitals, spaces, small spelling mistakes)",
        value=saved_inv.get("standardise_names", False), key=ikey + "names")
    inventory["sku_name_check"] = rule_pick("If the SKU does not belong to the product name", "sku_name_check", {
        "ignore": "Do nothing", "review": "Send to review and don't count it in stock",
        "flag": "Flag it, but keep it in the cleaned file"})
    use_outliers = st.checkbox(
        "Report a quantity or price that is much bigger than usual for the product (for example an extra zero)",
        value=bool(saved_inv.get("outlier_ratio")), key=ikey + "outliers")
    if use_outliers:
        inventory["outlier_ratio"] = st.number_input(
            "How many times bigger than the usual value?", min_value=1.5, step=0.5,
            value=float(saved_inv.get("outlier_ratio") or 4), key=ikey + "ratio")
        inventory["outlier_action"] = rule_pick("A strange quantity or price is", "outlier_action", {
            "review": "Sent to review (not counted in stock / not used in the value)",
            "flag": "Flagged only"})
    inventory["duplicate_entries"] = rule_pick("A record that repeats an earlier one (same product, date, quantity, price)",
                                               "duplicate_entries", {
        "count_all": "Count every record", "count_once": "Count it only once"})
    inventory["count_review"] = st.checkbox(
        "Records in the review file still count in stock, if their quantity is usable",
        value=saved_inv.get("count_review", True), key=ikey + "review")
    inventory["note"] = st.text_area("Note for the client, shown in the report (optional)",
                                     value=saved_inv.get("note", ""), key=ikey + "note").strip()
    inventory = {k: v for k, v in inventory.items() if v not in (None, "", [])}

settings = {"columns": columns,
            "null_words": [w.strip() for w in null_text.split(",") if w.strip()]}
# Settings the screen has no controls for are kept exactly as saved (edit them in the client's JSON file).
for extra_key in ("reference", "checks", "orders", "derive", "unicode_cleanup", "excel_report"):
    if saved.get(extra_key) is not None and saved.get(extra_key) != [] and saved.get(extra_key) != {}:
        settings[extra_key] = saved[extra_key]
if saved.get("read") or read_options:
    settings["read"] = {**saved.get("read", {}), **read_options}
if inventory is not None:
    settings["inventory"] = inventory
if file_prefix.strip():
    settings["file_prefix"] = file_prefix.strip()
new_groups = [{"columns": group_columns, "action": group_action}] if group_columns else []
new_groups += groups[1:] + similar_groups
if new_groups:
    settings["duplicate_groups"] = new_groups
if saved.get("summary") == "orders" and not sales:
    settings["summary"] = "orders"
elif sales:
    settings["summary"] = "sales"
    for needed in ("quantity", "price"):
        if columns[needed].get("type") not in cc.NUMBER_TYPES:
            st.info(f"Tip: open '{needed}' above and set its type to a number.")

st.header("4. Clean")
left, right = st.columns([1, 5])
save_only = left.button("Save settings only")
run = right.button("Save settings and clean the file", type="primary")

if save_only or run:
    st.session_state.pop("result", None)
    try:
        label = cc.safe_client_name(client_name)
        if choice == NEW and label in clients:
            raise cc.CleanerError(f"A client called '{label}' already exists. "
                                  "Choose him in the list, or use another name.")
        # For this run, leave out columns this file doesn't have.
        made = set(cc.derived_names(settings.get("derive")))
        for_run = {**settings, "columns": {n: s for n, s in columns.items() if n in names_in_data or n in made}}
        if inventory and inventory.get("date"):
            date_spec = for_run["columns"].get(inventory["date"], {})
            if not (date_spec.get("type") == "date" and date_spec.get("standardise")):
                raise cc.CleanerError(f"Open '{inventory['date']}' above, set it to Date and choose how the dates "
                                      "should be read. The inventory report needs that to know which record is latest.")
        for_run["duplicate_groups"] = [g for g in new_groups if set(g["columns"] + g.get("same", []) + g.get("same_any", [])) <= set(names_in_data)]
        cc.check_settings(for_run)
        if run:
            result = cc.clean_file(upload.name, for_run, label,
                                   output_folder=cc.paths.BASE_DIR / "output", df=df)
            bundle = io.BytesIO()
            with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as z:
                for file in sorted(result["folder"].iterdir()):
                    z.write(file, file.name)
            result.update(zip=bundle.getvalue(), label=label, source=prefix)
            st.session_state["result"] = result
        cc.save_client(label, settings)
        if save_only:
            st.success(f"Settings saved for {label}.")
    except cc.CleanerError as error:
        st.error(str(error))
    except PermissionError as error:
        st.error(f"Could not save ({error}). Is one of the files open in Excel?")

result = st.session_state.get("result")
if result and (result["source"] == prefix or choice == NEW):
    summary = result["summary"].iloc[0]
    st.header("5. Result")
    for note in result.get("notes", []):
        st.info(note)
    a, b, e, c, d = st.columns(5)
    e.metric("Needs review", int(summary["Needs Review"]))
    a.metric("Rows read", int(summary["Rows Read"]))
    b.metric("Cleaned", int(summary["Cleaned Records"]))
    c.metric("Rejected", int(summary["Rejected Records"]))
    d.metric("Flagged", int(summary["Flagged Records"]))
    titles = ["Cleaned", "Review", "Rejected", "Changes", "Summary"]
    names = ["cleaned", "review", "errors", "changes", "summary"]
    if "inventory" in result:
        titles, names = ["Inventory report"] + titles, ["inventory"] + names
        x, y, z = st.columns(3)
        x.metric("Total quantity", f"{summary['Total Quantity']:,.0f}")
        if "Estimated Stock Value" in summary:
            y.metric("Estimated stock value", f"{summary['Estimated Stock Value']:,.2f}")
        if "Products To Restock" in summary:
            z.metric("Products to restock", int(summary["Products To Restock"]))
        else:
            z.metric("Below reorder level (not verified)", int(summary["Products Below Reorder Level (Recorded Entries)"]))
    if result.get("sales_report"):
        for table_name, table in result["sales_report"].items():
            titles.append(table_name)
            names.append(("sales_report", table_name))
        order_metrics = [("Net sales", "Net Sales", "{:,.0f}"), ("Average order value", "Average Order Value", "{:,.2f}"),
                         ("Return rate", "Return Rate", "{:.1%}"), ("Cancellation rate", "Cancellation Rate", "{:.1%}")]
        shown = [m for m in order_metrics if m[1] in summary]
        for column, (label, key, pattern) in zip(st.columns(len(shown)) if shown else [], shown):
            column.metric(label, pattern.format(summary[key]))
    tabs = st.tabs(titles)
    for tab, name in zip(tabs, names):
        with tab:
            table = result["sales_report"][name[1]] if isinstance(name, tuple) else result[name]
            st.dataframe(table.astype(str), hide_index=True)
    st.download_button("Download all reports (.zip)", result["zip"],
                       file_name=f"{result['label']}_reports.zip", type="primary")
    st.caption(f"A copy is also saved on your computer in: {result['folder']}")