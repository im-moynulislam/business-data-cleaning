"""Revenue summary and the orders report."""


import pandas as pd

from cleaner.checks.validate import find_invalid


def add_sales_summary(processed, settings):
    """Add a total_price column and return the revenue figures."""
    specs = settings["columns"]
    quantity = pd.to_numeric(processed["quantity"], errors="coerce").astype(float)
    price = pd.to_numeric(processed["price"], errors="coerce").astype(float)
    usable = ~(find_invalid(processed["quantity"].astype(str), specs["quantity"])
               | find_invalid(processed["price"].astype(str), specs["price"])
               | quantity.isna() | price.isna())
    total = (pd.to_numeric(processed["quantity"], errors="coerce")
             * pd.to_numeric(processed["price"], errors="coerce")).where(usable)
    # Never overwrite a total_price column that the client sent.
    name = "calculated_total_price" if "total_price" in processed.columns else "total_price"
    processed.insert(len(processed.columns), name, total)

    good = pd.DataFrame({"product": processed["product"], "quantity": quantity, "total": total})[usable]
    good = good[good["product"] != ""]
    revenue = float(good["total"].astype(float).sum())
    top_revenue = top_units = "N/A"
    if not good.empty:
        top_revenue = good.groupby("product")["total"].sum().astype(float).idxmax()
        top_units = good.groupby("product")["quantity"].sum().idxmax()
    result = {
        "Total Revenue": round(revenue, 2),
        "Average Sale Value": round(revenue / len(good), 2) if len(good) else 0,
        "Highest Revenue Product": top_revenue,
        "Most Units Sold Product": top_units,
    }
    if (~usable).any():
        result["Rows Left Out Of Revenue"] = int((~usable).sum())
    return result


def build_orders_report(processed, review, errors, settings):
    """Sales tables from the CLEANED file only. Returns ({sheet name: table}, values for the summary)."""
    cfg = settings["orders"]
    top = int(cfg.get("top", 10))
    sold_words = [w.casefold() for w in cfg.get("sold_when", ["Delivered"])]
    returned_words = [w.casefold() for w in cfg.get("returned", ["Returned"])]
    cancelled_words = [w.casefold() for w in cfg.get("cancelled", ["Cancelled"])]
    present = lambda key: cfg.get(key) if cfg.get(key) in processed.columns else None
    number = lambda column: pd.to_numeric(processed[column], errors="coerce").astype(float)
    quantity, price = number(cfg["quantity"]), number(cfg["price"])
    discount = number(present("discount")).fillna(0) if present("discount") else 0
    net = quantity * price - discount
    status = processed[cfg["status"]].str.strip().str.casefold()
    sold = status.isin(sold_words) & net.notna()
    order_id = processed[present("order_id")] if present("order_id") else None
    orders_in = lambda mask: int(order_id[mask & (order_id != "")].nunique()) if order_id is not None else int(mask.sum())

    def breakdown(column, label, rows=None, month=False):
        if not column:
            return None
        group = processed[column].str[:7] if month else processed[column]
        usable = sold & (group != "")
        if month:
            usable &= group.str.fullmatch(r"\d{4}-\d{2}")
        frame = pd.DataFrame({label: group[usable], "net": net[usable], "units": quantity[usable]})
        if order_id is not None:
            frame["order"] = order_id[usable]
        out = frame.groupby(label).agg(**{"Net sales": ("net", "sum"), "Units": ("units", "sum"),
                                          **({"Orders": ("order", "nunique")} if order_id is not None else {})})
        out = out.sort_index() if month else out.sort_values("Net sales", ascending=False, kind="stable")
        return out.head(rows).round(2).reset_index() if len(out) else out.reset_index()

    sold_orders, returned_orders = orders_in(sold), orders_in(status.isin(returned_words))
    cancelled_orders, all_orders = orders_in(status.isin(cancelled_words)), orders_in(pd.Series(True, index=processed.index))
    net_total = float(net[sold].sum())
    kpis = [("Net sales", round(net_total, 2), "quantity x unit price - discount, for lines whose status counts as sold "
                                                 "(" + ", ".join(cfg.get("sold_when", ["Delivered"])) + "); shipping is not included"),
            ("Units sold", round(float(quantity[sold].sum()), 2), "")]
    values = {"Net Sales": round(net_total, 2)}
    if order_id is not None:
        kpis += [("Orders sold", sold_orders, ""), ("Orders returned", returned_orders, ""),
                 ("Orders cancelled", cancelled_orders, ""), ("All orders in the cleaned file", all_orders, "")]
        if sold_orders + returned_orders:
            rate = returned_orders / (sold_orders + returned_orders)
            kpis.append(("Return rate", round(rate, 4), "returned orders / (sold + returned orders)"))
            values["Return Rate"] = round(rate, 4)
        if all_orders:
            rate = cancelled_orders / all_orders
            kpis.append(("Cancellation rate", round(rate, 4), "cancelled orders / all orders"))
            values["Cancellation Rate"] = round(rate, 4)
        if sold_orders:
            if present("line_total"):
                per_order = number(present("line_total"))[sold].groupby(order_id[sold]).sum()
                note = "average of the line totals of each sold order (shipping included)"
            else:
                per_order = net[sold].groupby(order_id[sold]).sum()
                note = "average net sales of each sold order"
            kpis.append(("Average order value", round(float(per_order.mean()), 2), note))
            values["Average Order Value"] = round(float(per_order.mean()), 2)
        if present("coupon") and all_orders:
            used = order_id[(processed[present("coupon")] != "") & (order_id != "")].nunique()
            kpis.append(("Coupon usage rate", round(used / all_orders, 4), "orders with a coupon / all orders"))
        if present("customer"):
            per_customer = order_id[(processed[present("customer")] != "") & (order_id != "")].groupby(
                processed[present("customer")]).nunique()
            if len(per_customer):
                kpis.append(("Repeat customer rate", round(float((per_customer >= 2).mean()), 4),
                             "customers with 2 or more orders / all customers"))
    kpis += [("Lines in the review file (not in this report)", len(review), "they are counted once they are checked"),
             ("Lines rejected (not in this report)", len(errors), "")]
    tables = {"Sales KPIs": pd.DataFrame(kpis, columns=["Measure", "Value", "How it is worked out"])}
    for column, label, title, month in ((present("date"), "Month", "Sales by month", True),
                                        (present("channel"), "Channel", "Sales by channel", False),
                                        (present("category"), "Category", "Sales by category", False),
                                        (present("city"), "City", "Top cities", False),
                                        (present("product"), "Product", "Top products", False)):
        table = breakdown(column, label, top if title.startswith("Top") else None, month)
        if table is not None:
            tables[title] = table
    if order_id is not None:
        counts = pd.DataFrame({"Status": processed[cfg["status"]], "order": order_id})
        counts = counts[(counts["Status"] != "") & (counts["order"] != "")]
        tables["Orders by status"] = (counts.groupby("Status")["order"].nunique().rename("Orders")
                                      .sort_values(ascending=False).reset_index())
    return tables, values
